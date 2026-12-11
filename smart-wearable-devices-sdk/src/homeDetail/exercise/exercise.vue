<script setup lang="ts">
// @ts-nocheck
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import RecordDateCalendar from '@/components/RecordDateCalendar.vue';
import { useAppearance } from '@/appearance/useAppearance';
import V13Header from '@/appearance/V13Header.vue';
import V13Activity from '@/appearance/V13Activity.vue';
const { t } = useI18n();
const { isV13 } = useAppearance();
import { computed, onUnmounted, ref, watch } from 'vue';
import { onLoad, onPageScroll, onShow, onPullDownRefresh } from '@dcloudio/uni-app';
import { pressureOption, calorieOption, categoryOption, actIntensityOption, activePieOption, todayOption, lastDayOption } from '@/homeDetail/exercise/echartOptions';
import ActivityScoreCard from '@/homeDetail/exercise/components/ActivityScoreCard.vue';
import CalorieCard from '@/homeDetail/exercise/components/CalorieCard.vue';
import StandTimeCard from '@/homeDetail/exercise/components/StandTimeCard.vue';
import ActivityIntensityCard from '@/homeDetail/exercise/components/ActivityIntensityCard.vue';
import ActivitySummaryCard from '@/homeDetail/exercise/components/ActivitySummaryCard.vue';
import { getDateInfo, getYesterday, getBeforeYesterday, formatLocalDate } from '@/utils/utils.js';
import { getMotionOverview, getMotionCalorie, getMotionIntensity, getMotionSummary, getSleepDetail } from '@/common/api/homeDetail';
import { useUserStore } from '@/stores/user';
import { getGoalInfo } from '@/common/api/user';
import type { motionOverview, motionCalorie, motionIntensity, motionSummary } from '@/types/api/homeDetail';
import DetailInfo from '@/components/DetailInfo.vue';
import {usePopupFixer} from '@/hooks/usePopupFixer'
import { useRingBusinessHistoryPageSync } from '@/composables/useRingBusinessHistoryPageSync';
import { USER_GOAL_UPDATED_EVENT, type UserGoalUpdatedPayload } from '@/utils/goalSettings';

const scrollTop = ref<number>(0);

const { isPopupActive, fixedPageStyle } = usePopupFixer()
const ringBleBridge = useRingBusinessHistoryPageSync();

const listData = ref<string[]>(['valueFirst', 'valueSecound', 'valueThird', 'valueFourth', 'valueFifth']);
const visibleCards = ref<string[]>([]);
const cardForm = ref({});

const calendar = ref<any>(null);

const today = ref(new Date());
const yesterday = ref(getYesterday(today.value));
const beforeYesterday = ref(getBeforeYesterday(today.value));
const calendarEndDate = formatLocalDate(today.value);

// 修改选择的日期信息结构，添加monthDay字段
const selectedDateInfo = ref({
  year: today.value.getFullYear().toString(),
  monthDay: `${(today.value.getMonth() + 1).toString().padStart(2, '0')}-${today.value.getDate().toString().padStart(2, '0')}`
});

// 计算日期信息（星期+日）
const yesterdayInfo = ref(getDateInfo(yesterday.value));
const beforeYesterdayInfo = ref(getDateInfo(beforeYesterday.value));

// 添加是否已选择日期的状态
const hasSelectedDate = ref(false);

// 日期列表数据
const dateList = ref([
  { date: beforeYesterday.value, info: beforeYesterdayInfo.value, label: 'beforeYesterday' },
  { date: yesterday.value, info: yesterdayInfo.value, label: 'yesterday' },
  { date: today.value, info: { week: '今天', day: '' }, label: 'today' }
]);

// 当前选中的日期索引（0:前天，1:昨天，2:今天）
const selectedDayIndex = ref(2);
const userStore = useUserStore();
let activityRequest = 0, pageLive = true;
const activityLoading = ref(false), activityError = ref('');
const queryActivityPage = async <T>(endpoint: string, currentDate: Date, query: () => Promise<T>) => {
  const request = activityRequest, owner = userStore.token;
  const result = await ringBleBridge.queryHistoryPage({ page: 'exercise', date: formatLocalDate(currentDate), endpoint, query });
  return pageLive && request === activityRequest && owner === userStore.token ? result : undefined;
};

const motionOverviewObj = ref<motionOverview>();
const motionCalorieObj = ref<motionCalorie>();
const motionIntensityObj = ref<motionIntensity>();
const motionSummaryObj = ref<motionSummary>();
const sleepDurationMinutes = ref(0);
const goalInfo = ref<Record<string, any>>({});
const v13MoreActivity = ref(false);
const v13ActivityDate = computed(() => selectedDayIndex.value === 3 ? `${selectedDateInfo.value.year}-${selectedDateInfo.value.monthDay}` : formatLocalDate(dateList.value[selectedDayIndex.value]?.date || new Date()));
let useSavedGoalSnapshotOnNextShow = false, goalRequest = 0;

const unwrapGoalInfo = (source: any) => {
  const first = source?.data ?? source?.result ?? source;
  return first?.goalInfo ?? first?.userGoal ?? first?.data ?? first?.result ?? first ?? {};
};

const handleGoalUpdated = (payload: Partial<UserGoalUpdatedPayload>) => {
  ++goalRequest;
  goalInfo.value = { ...goalInfo.value, ...payload };
  useSavedGoalSnapshotOnNextShow = true;
};

const loadGoalTargets = async () => {
  const request = ++goalRequest;
  try {
    const owner = userStore.token;
    const result = await getGoalInfo({}, { custom: { toast: false, catch: true } });
    if (pageLive && request === goalRequest && owner === userStore.token) goalInfo.value = { ...goalInfo.value, ...unwrapGoalInfo(result) };
  } catch {
    // 目标读取失败时保留接口概览值或刚保存的本地快照，不影响活动数据展示。
  }
};

uni.$off(USER_GOAL_UPDATED_EVENT, handleGoalUpdated);
uni.$on(USER_GOAL_UPDATED_EVENT, handleGoalUpdated);

// 点击日期处理函数
const handleDateClick = async (index: number) => {
  hasSelectedDate.value = false;
  selectedDayIndex.value = index;
  const currentDate = dateList.value[index].date;
  await refreshActivity(currentDate);
};

const receiveCardConfig = (config: { listDatal: string[]; visibleCards: string[]; form: any }) => {
  listData.value = config.listDatal;
  visibleCards.value = config.visibleCards;
  cardForm.value = config.form;
};
// 获取活动概览数据
const getMotionOverviewData = async (currentDate = new Date()) => {
  const isoDate = formatLocalDate(currentDate);
  const res = await queryActivityPage('motion-overview', currentDate, (requestConfig) => getMotionOverview({ date: isoDate }, requestConfig));
  if (res) {
    motionOverviewObj.value = res;
  }
};
// 获取活动卡数据
const getMotionCalorieData = async (currentDate = new Date()) => {
  const isoDate = formatLocalDate(currentDate);
  const res = await queryActivityPage('motion-calorie', currentDate, (requestConfig) => getMotionCalorie({ date: isoDate }, requestConfig));
  if (res) {
    motionCalorieObj.value = res;
  }
};
// 获取活动强度数据
const getMotionIntensityData = async (currentDate = new Date()) => {
  const isoDate = formatLocalDate(currentDate);
  const res = await queryActivityPage('motion-intensity', currentDate, (requestConfig) => getMotionIntensity({ date: isoDate }, requestConfig));
  if (res) {
    motionIntensityObj.value = res;
  }
};
// 获取活动强度数据
const getMotionSummaryData = async (currentDate = new Date()) => {
  const isoDate = formatLocalDate(currentDate);
  const res = await queryActivityPage('motion-summary', currentDate, (requestConfig) => getMotionSummary({ date: isoDate }, requestConfig));
  if (res) {
    motionSummaryObj.value = res;
  }
};
const getSleepDurationForBasalCalorie = async (currentDate = new Date()) => {
  const isoDate = formatLocalDate(currentDate);
  const request = activityRequest, owner = userStore.token;
  try {
    const res = await queryActivityPage('sleep-detail-for-basal-calorie', currentDate, (requestConfig) =>
      getSleepDetail({ date: isoDate, type: 'day' }, requestConfig)
    );
    if (!pageLive || request !== activityRequest || owner !== userStore.token) return;
    const duration = Number(res?.sleepDuration);
    sleepDurationMinutes.value = Number.isFinite(duration) && duration > 0 ? Math.min(duration, 1440) : 0;
  } catch {
    if (pageLive && request === activityRequest && owner === userStore.token) sleepDurationMinutes.value = 0;
  }
};
const clearActivity = () => {
  motionOverviewObj.value = undefined; motionCalorieObj.value = undefined;
  motionIntensityObj.value = undefined; motionSummaryObj.value = undefined;
  sleepDurationMinutes.value = 0;
};
const refreshActivity = async (currentDate: Date) => {
  const request = ++activityRequest, owner = userStore.token;
  clearActivity(); activityLoading.value = true; activityError.value = '';
  const results = await Promise.allSettled([
    getMotionOverviewData(currentDate), getMotionCalorieData(currentDate),
    getMotionIntensityData(currentDate), getMotionSummaryData(currentDate),
    getSleepDurationForBasalCalorie(currentDate)
  ]);
  if (!pageLive || request !== activityRequest || owner !== userStore.token) return;
  activityLoading.value = false;
  if (results.some(result => result.status === 'rejected')) activityError.value = '部分活动记录读取失败';
};
const retryActivity = () => refreshActivity(new Date(`${v13ActivityDate.value}T12:00:00`));
watch(() => userStore.token, () => {
  ++activityRequest; ++goalRequest; clearActivity(); goalInfo.value = {};
  activityLoading.value = false; activityError.value = '账号已变化，请重新读取';
});

const openTimePicker = () => {
  calendar.value.open();
};
const confirm = async (date: any) => {
  // 处理选择的日期，date可能是数组或单个日期对象
  let selectedDate;
  selectedDate = new Date(`${date.fulldate}T12:00:00`);
  // 更新选择的日期信息，使用月-日格式
  const month = (selectedDate.getMonth() + 1).toString().padStart(2, '0');
  const day = selectedDate.getDate().toString().padStart(2, '0');

  selectedDateInfo.value = {
    year: selectedDate.getFullYear().toString(),
    monthDay: `${month}-${day}`
  };

  // 标记为已选择日期
  hasSelectedDate.value = true;
  selectedDayIndex.value = 3;
  const currentDate = selectedDate;
  await refreshActivity(currentDate);
};
const jumpEdit = () => {
  (uni as any).$uv.route('/homeDetail/exerciseEdit/exerciseEdit', { cardForm: JSON.stringify(cardForm.value), visibleCards: JSON.stringify(visibleCards.value) });
};
const leftClick = (): void => {
  uni.navigateBack();
};
const loadInitialExerciseData = (dayIndex: number, selectedDate?: string) => {
  const task = dayIndex !== 3
    ? handleDateClick(dayIndex)
    : (() => {
        if (selectedDate) {
          const formattedDate = uni.$uv.timeFormat(selectedDate, 'yyyy-mm-dd');
          if (formattedDate && formattedDate !== 'NaN-NaN-NaN') {
            return confirm({ fulldate: formattedDate });
          }
        }
        selectedDayIndex.value = 2;
        return handleDateClick(2);
      })();
  void task.catch(() => {
    // 首屏和返回操作不等待网络；请求失败时保留页面骨架及已有数据。
  });
};

onLoad((options) => {
  const rawDayIndex = options?.selectedDayIndex;
  const parsedDayIndex = rawDayIndex !== undefined && rawDayIndex !== '' ? Number(rawDayIndex) : 2;
  const dayIndex = [0, 1, 2, 3].includes(parsedDayIndex) ? parsedDayIndex : 2;
  selectedDayIndex.value = dayIndex;
  loadInitialExerciseData(dayIndex, options?.selectedDate);
});
onShow(() => {
  if (useSavedGoalSnapshotOnNextShow) {
    // 刚保存的快照就是本次用户确认值，避免立即读取到尚未失效的接口缓存。
    useSavedGoalSnapshotOnNextShow = false;
    return;
  }
  void loadGoalTargets();
});

onUnmounted(() => {
  pageLive = false; ++activityRequest;
  uni.$off(USER_GOAL_UPDATED_EVENT, handleGoalUpdated);
});

onPullDownRefresh(async () => {
  try { await retryActivity(); } finally { uni.stopPullDownRefresh(); }
});

onPageScroll((e) => {
  scrollTop.value = e.scrollTop;
});
defineExpose({
  receiveCardConfig
});
</script>
<template>
  <page-meta :page-style="fixedPageStyle"></page-meta>

  <view :class="{ 'v13-detail': isV13, 'v13-activity-page': isV13 }" class="relative p-30" style="box-sizing: border-box">
    <V13Header v-if="isV13" :title="t('活动')" back />
    <uv-navbar v-else @leftClick="leftClick" placeholder leftIcon="arrow-left" :title="t('活动')" :bgColor="scrollTop > 0 ? '#ffffff' : 'rgba(255, 255, 255, 0)'"></uv-navbar>
    <view class="bgcWrapper"></view>
    <view v-if="!isV13" class="pt-30 pr-30 pl-30 relative mb-30" style="z-index: 1; box-sizing: border-box">
      <view class="calendar-week flex">
        <view
          class="calendar-day flex fd-c jc-center ai-center mr-20"
          :class="{
            'calendar-day--selected': selectedDayIndex === 3
          }"
          @tap="openTimePicker()"
        >
          <view class="calendar-day__label" :class="selectedDayIndex === 3 ? 't-white' : 't-979797'">
            <template v-if="hasSelectedDate">
              <view class="ta-c">{{ selectedDateInfo.year }}</view>
              <view class="ta-c">{{ selectedDateInfo.monthDay }}</view>
            </template>
            <template v-else>
              <view class="ta-c">{{ t('选择') }}</view>
              <view class="ta-c">{{ t('日期') }}</view>
            </template>
          </view>
        </view>
        <view
          v-for="(dateItem, index) in dateList"
          :key="index"
          class="calendar-day flex fd-c jc-center ai-center mr-20"
          :class="{
            'calendar-day--selected': index === selectedDayIndex
          }"
          @tap="handleDateClick(index)"
        >
          <view class="calendar-day__label" :class="index === selectedDayIndex ? 't-white' : 't-979797'">
            {{ dateItem.info.week }}
          </view>
          <view class="calendar-day__date" :class="index === selectedDayIndex ? 't-white' : ''">
            <template v-if="index === 2">
              <uv-icon name="arrow-down" color="#fff" size="14" v-if="index === selectedDayIndex"></uv-icon>
              <uv-icon name="arrow-down" color="#010101" size="14" v-else></uv-icon>
            </template>
            <template v-else>
              {{ dateItem.info.day }}
            </template>
          </view>
        </view>
      </view>
    </view>
    <RecordDateCalendar
      ref="calendar"
      :insert="false"
      :end-date="calendarEndDate"
      :adjacent-month-selectable="true"
      @confirm="confirm"
    />
    <V13Activity id="v13-activity" v-if="isV13" :date="v13ActivityDate" :overview="motionOverviewObj" :summary="motionSummaryObj" :goal="goalInfo" :expanded="v13MoreActivity" :loading="activityLoading" :error="activityError" @retry="retryActivity" @calendar="openTimePicker" @expand="v13MoreActivity = !v13MoreActivity" />
    <template v-if="!isV13 || v13MoreActivity">
    <view v-for="cardId in listData" :key="cardId">
      <ActivityScoreCard v-if="cardId === 'valueFirst'" :motionOverviewObj="motionOverviewObj" :motionSummaryObj="motionSummaryObj" :goalInfo="goalInfo" />
      <CalorieCard v-else-if="cardId === 'valueSecound'" :motionCalorieObj="motionCalorieObj" :currentDate="v13ActivityDate" :sleepDurationMinutes="sleepDurationMinutes" :goalInfo="goalInfo" >
        <DetailInfo id="daily_calories" v-model:isPopupActive="isPopupActive" style="margin-left: 4rpx;"></DetailInfo>
      </CalorieCard>
      <!-- <StandTimeCard v-else-if="cardId === 'valueThird'" /> -->
      <ActivityIntensityCard v-else-if="cardId === 'valueFourth'" :motionIntensityObj="motionIntensityObj" :currentDate="v13ActivityDate" >
        <DetailInfo id="daily_activity_intensity" v-model:isPopupActive="isPopupActive" style="margin-left: 2rpx;"></DetailInfo>
      </ActivityIntensityCard>
      <ActivitySummaryCard v-else-if="cardId === 'valueFifth'" :motionSummaryObj="motionSummaryObj" >
        <DetailInfo id="activity" v-model:isPopupActive="isPopupActive" style="margin-left: 2rpx;"></DetailInfo>
      </ActivitySummaryCard>
    </view>
    <view @tap="jumpEdit" class="bg-white r-50 flex ai-center jc-center p-30">
      <view class="flex ai-center jc-center">
        <uv-image src="/static/images/homeDetail/editCardIcon.png" width="40rpx" height="40rpx"></uv-image>
        <text class="ml-10 fs-36">{{ t('编辑卡片') }}</text>
      </view>
    </view>
    <uv-safe-bottom></uv-safe-bottom>
    </template>
  </view>
</template>
<style lang="scss" scoped>
.v13-activity-page { padding: 0 !important; }
.bgcWrapper {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 30vh;
  background: linear-gradient(to bottom, #ffe08a, #f1f3f6);
  z-index: -1;
}
.calendar-day {
  width: 128rpx;
  height: 128rpx;
  background-color: #ffffff;
  border-radius: 50%;
  transition: all 0.3s ease;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;

  &:last-child {
    margin-right: 0;
  }

  &:active {
    transform: scale(0.95);
  }
}
.calendar-day--selected {
  background: #2e70fc;
}
.itemBox {
  // width: 190rpx;
  box-sizing: border-box;
  border-radius: 50rpx;
  background: #f7f7f7;
}
.itemBottomBox {
  width: 100%;
  height: 160rpx;
  background: #f7f7f7;
}

.chartBox {
  flex: 1;
}

.dot {
  width: 16rpx;
  height: 16rpx;
  border-radius: 50%;
  margin-right: 8rpx;
}

.heat-dot {
  background-color: #ec4899; /* 粉色 - 活动热量 */
}

.steps-dot {
  background-color: #f97316; /* 橙色 - 活动步数 */
}

.time-dot {
  background-color: #3b82f6; /* 蓝色 - 活动时间 */
}

.base-dot {
  background-color: #ffc0cb; /* 浅粉色 */
}

.active-dot {
  background-color: #ff6b8b; /* 粉红色 */
}
</style>
