<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import { ref, computed, type PropType } from 'vue';
import { onLoad, onPageScroll, onShow } from '@dcloudio/uni-app';
import type { sleepNapType } from '@/types/api/homeDetail';
import { addSleepNap, deleteSleepNap } from '@/common/api/homeDetail';
import { formatLocalDate } from '@/utils/utils.js';

const { t } = useI18n();
const popup = ref<any>(null);
const datetimePicker = ref<any>(null);
const datetimePickerS = ref<any>(null);

// 时间绑定值（格式：HH:mm）
const startTime = ref('');
const endTime = ref('');

type selectDate = {
  mode: string;
  value: string;
};
const emit = defineEmits(['refresh']);
// 小睡列表
const props = defineProps({
  sleepNapList: {
    type: Array as () => sleepNapType[],
    default: () => []
  },
  currentDate: {
    type: [String, Number, Date] as PropType<string | number | Date>,
    default: () => new Date()
  }
});
const visibleNapRecords = computed(() => props.sleepNapList.filter(item => Number(item.sleepTime) > 20));
const formatTime = (isoTime: string = '') => {
  if (!isoTime) return '';
  const date = new Date(isoTime);
  const hours = String(date.getHours()).padStart(2, '0');
  const minutes = String(date.getMinutes()).padStart(2, '0');
  return `${hours}:${minutes}`;
};

const getPickerTimeValue = (payload: selectDate | string | any) => String(payload?.value ?? payload ?? '').trim();

const NAP_MIN_HOUR = 11;
const NAP_MAX_HOUR = 20;
const NAP_WINDOW_START_MINUTE = NAP_MIN_HOUR * 60;
const NAP_WINDOW_END_MINUTE = NAP_MAX_HOUR * 60;
const NAP_TIME_RANGE_TEXT = '11:00-20:00';

const getTimeMinutes = (timeValue: string) => {
  const [hours, minutes] = timeValue.split(':').map((item) => Number(item));
  if (!Number.isFinite(hours) || !Number.isFinite(minutes)) return Number.NaN;
  return hours * 60 + minutes;
};

const isChronologicalNapRange = (startValue = startTime.value, endValue = endTime.value) => {
  const start = getTimeMinutes(startValue);
  const end = getTimeMinutes(endValue);
  return Number.isFinite(start) && Number.isFinite(end) && start < end;
};

const isNapRangeInWindow = (startValue = startTime.value, endValue = endTime.value) => {
  const start = getTimeMinutes(startValue);
  const end = getTimeMinutes(endValue);
  return Number.isFinite(start) && Number.isFinite(end) && start >= NAP_WINDOW_START_MINUTE && end <= NAP_WINDOW_END_MINUTE;
};

const isValidNapRange = (startValue = startTime.value, endValue = endTime.value) => {
  return isChronologicalNapRange(startValue, endValue) && isNapRangeInWindow(startValue, endValue);
};

const showNapWindowToast = () => {
  (uni as any).$uv.toast(t('小睡时间需在 {range} 之间', { range: NAP_TIME_RANGE_TEXT }));
};

const getNapDateValue = () => {
  if (props.currentDate instanceof Date && !Number.isNaN(props.currentDate.getTime())) {
    return props.currentDate;
  }
  const date = new Date(props.currentDate);
  return Number.isNaN(date.getTime()) ? new Date() : date;
};

const addNapConfirm = async () => {
  const napDate = getNapDateValue();
  const isoDate = formatLocalDate(napDate);
  const sleepTime = Math.max(1, getTimeMinutes(endTime.value) - getTimeMinutes(startTime.value));
  uni.showLoading({ title: t('添加中...') });
  try {
    const res = await addSleepNap({
      date: isoDate,
      dateRef: isoDate,
      type: 'NAP',
      startTime: startTime.value,
      endTime: endTime.value,
      sleepTime
    });
    if (res) {
      (uni as any).$uv.toast(t('添加成功'));
      emit('refresh', napDate);
      return true;
    }
  } catch (error) {
    const err = error as any;
    const message = err?.data?.msg || err?.msg || err?.message || t('新增小睡失败，请稍后重试');
    (uni as any).$uv.toast(message);
    return false;
  } finally {
    uni.hideLoading();
  }
  return false;
};
const deleteSleepNapConfirm = async (id?: number) => {
  if (!id) return;
  uni.showLoading({ title: t('删除中...') });
  const res = await deleteSleepNap({ id });
  if (res) {
    (uni as any).$uv.toast(t('删除成功'));
    emit('refresh');
  }
  uni.hideLoading();
};
// 计算小睡时长小时数（不足2位补0）
const getSleepDurationHours = (time: number = 0) => {
  if (!time || time <= 0) return '00';
  const hours = Math.floor(time / 60);
  return hours.toString().padStart(2, '0');
};
// 计算小睡时长分钟数（不足2位补0）
const getSleepDurationMinutes = (time: number = 0) => {
  if (!time || time <= 0) return '00';
  const minutes = time % 60;
  return minutes.toString().padStart(2, '0');
};
// 开始时间分钟上限；小时范围由 11:00-20:00 统一限制
const startMaxMinute = computed(() => {
  return 59;
});
// 获取当前日期格式化显示
const getCurrentDate = () => {
  const now = getNapDateValue();
  const month = now.getMonth() + 1; // 月份从0开始，需要+1
  const day = now.getDate();
  return t('{month}月{day}日', { month, day });
};

// 开始时间变更时，同步限制结束时间（避免结束时间早于开始时间）
const handleStartChange = (_newTime: unknown) => {};

const openDatetimePicker = (type: 'start' | 'end') => {
  const picker = type === 'start' ? datetimePicker.value : datetimePickerS.value;
  picker?.open?.();
};

// 确认开始时间
const handleStartConfirm = (time: selectDate) => {
  const nextStartTime = getPickerTimeValue(time);
  // 如果已经有结束时间，验证开始时间是否早于结束时间
  if (endTime.value && nextStartTime) {
    if (!isChronologicalNapRange(nextStartTime, endTime.value)) {
      (uni as any).$uv.toast(t('开始时间必须早于结束时间'));
      return false; // 阻止确认
    }
    if (!isNapRangeInWindow(nextStartTime, endTime.value)) {
      showNapWindowToast();
      return false;
    }
  }
  startTime.value = nextStartTime;
  return true;
};

// 确认结束时间
const handleEndConfirm = (time: selectDate) => {
  const nextEndTime = getPickerTimeValue(time);
  if (startTime.value && nextEndTime) {
    if (!isChronologicalNapRange(startTime.value, nextEndTime)) {
      (uni as any).$uv.toast(t('结束时间必须晚于开始时间'));
      return false; // 阻止确认
    }
    if (!isNapRangeInWindow(startTime.value, nextEndTime)) {
      showNapWindowToast();
      return false;
    }
  }

  endTime.value = nextEndTime;
  return true;
};

// 取消操作（根据实际需求实现关闭弹窗逻辑）
const cancel = () => {
  popup.value.close();
};
const addNap = async () => {
  if (!startTime.value || !endTime.value) {
    (uni as any).$uv.toast(t('请选择开始时间和结束时间'));
    return;
  }
  if (!isValidNapRange()) {
    if (!isChronologicalNapRange()) {
      (uni as any).$uv.toast(t('结束时间必须晚于开始时间'));
      return;
    }
    showNapWindowToast();
    return;
  }
  const added = await addNapConfirm();
  if (added) {
    popup.value.close();
    startTime.value = '';
    endTime.value = '';
  }
};
const openPopup = () => {
  popup.value.open();
};
onLoad(() => {});
</script>
<template>
  <view class="bg-white r-50 mb-30 p-30 wrapper">
    <view class="flex jc-between ai-center">
      <view class="">
        <text class="fs-36">{{ t('小睡') }}</text>
        <slot></slot>
      </view>
    </view>
    <view class="pl-40 pr-40 mt-30">
      <view v-if="visibleNapRecords.length > 0">
        <view v-for="item in visibleNapRecords" :key="item.id" class="p-40 r-50 flex jc-between ai-center mb-10" style="background-color: #f7f7f7">
          <view>
            <text v-if="getSleepDurationHours(item.sleepTime) !== '00'" class="fs-48">{{ getSleepDurationHours(item.sleepTime) }}</text>
            <text v-if="getSleepDurationHours(item.sleepTime) !== '00'" class="fs-24">{{ t('小时') }}</text>
            <text class="fs-48">{{ getSleepDurationMinutes(item.sleepTime) }}</text>
            <text class="fs-24">{{ t('分钟') }}</text>
            <text class="ml-20 fs-24">{{ formatTime(item.startTime) }}</text>
            <text class="fs-24" v-if="item.endTime">-</text>
            <text class="fs-24">{{ formatTime(item.endTime) }}</text>
          </view>
          <view @tap="deleteSleepNapConfirm(item.id)">
            <view class="nap-delete">×</view>
          </view>
        </view>
      </view>
      <view v-else class="flex jc-center">
        <image class="nap-empty-icon" src="/static/images/homeDetail/sleepNapEmpty.png" mode="aspectFit" lazy-load />
      </view>
    </view>
    <view class="flex jc-center mt-50" @tap="openPopup">
      <view class="boxStyle flex jc-between ai-center p-20">
        <view class="nap-add">+</view>
        <text class="fs-28" style="color: #5f57ec">{{ t('新增小睡') }}</text>
      </view>
    </view>
    <uv-popup ref="popup" round="50rpx" custom-style="padding: 30rpx;">
      <view class="popupCard">
        <view class="ta-c fs-36">{{ t('新增小睡') }}</view>
        <view class="ta-c fs-28 t-979797 mt-20">{{ t('可编辑时间区间') }}</view>
        <view class="ta-c fs-28 mt-10">
          <text>{{ getCurrentDate() }}</text>
          <text class="ml-10">{{ NAP_TIME_RANGE_TEXT }}</text>
        </view>
        <view class="flex jc-between mt-50">
          <view @tap="openDatetimePicker('start')" class="r-50 pt-40 pb-40 w-full mr-30 flex jc-center ai-center t-979797" style="background-color: #f7f7f7">
            {{ startTime ? startTime : t('开始时间') }}
            <uv-datetime-picker ref="datetimePicker" mode="time" v-model="startTime" :minHour="NAP_MIN_HOUR" :maxHour="NAP_MAX_HOUR" :maxMinute="startMaxMinute" @confirm="handleStartConfirm" @change="handleStartChange" />
          </view>
          <view @tap="openDatetimePicker('end')" class="r-50 pt-40 pb-40 w-full flex jc-center ai-center t-979797" style="background-color: #f7f7f7">
            {{ endTime ? endTime : t('结束时间') }}
            <uv-datetime-picker ref="datetimePickerS" mode="time" v-model="endTime" :minHour="NAP_MIN_HOUR" :maxHour="NAP_MAX_HOUR" @confirm="handleEndConfirm" />
          </view>
        </view>
        <view class="flex jc-between mt-100">
          <view @tap="cancel" class="r-50 pt-40 pb-40 w-full mr-30 flex jc-center ai-center" style="background-color: #efeefd; color: #5f57ec">{{ t('取消') }}</view>
          <view @tap="addNap" class="r-50 pt-40 pb-40 w-full flex jc-center ai-center t-white" style="background-color: #5f57ec">{{ t('新增小睡') }}</view>
        </view>
      </view>
    </uv-popup>
  </view>
</template>

<style lang="scss" scoped>
.wrapper {
  box-sizing: border-box !important;
}
.boxStyle {
  width: 206rpx;
  height: 74rpx;
  border-radius: 28rpx;
  background: #efeefd;
  box-sizing: border-box;
}

.nap-delete,
.nap-add {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44rpx;
  height: 44rpx;
  border-radius: 50%;
  font-size: 34rpx;
  line-height: 44rpx;
}

.nap-delete {
  background: #f1f1f5;
  color: #9ca3af;
}

.nap-add {
  background: #5f57ec;
  color: #ffffff;
}

.nap-empty-icon {
  width: 116rpx;
  height: 116rpx;
  display: block;
}

.popupCard {
  box-sizing: border-box;
  width: 75vw;
}
</style>
