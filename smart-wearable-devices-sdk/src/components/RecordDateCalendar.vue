<script setup lang="ts">
import { computed, onUnmounted, ref } from 'vue';
import { calendarIndex } from '@/pagesA/mines/components/calendarIndex';
import { calendarCells, moveCalendarMonth, validCalendarDate } from '@/pagesA/mines/components/historyCalendar';
import { useUserStore } from '@/stores/user';
import { useI18n } from '@/i18n';

defineOptions({ inheritAttrs: false });
const { t } = useI18n();
const props = withDefaults(defineProps<{ date?: string; startDate?: string; endDate?: string }>(), {
  date: '', startDate: '', endDate: '',
});
const emit = defineEmits(['confirm', 'change', 'close', 'monthSwitch']);
const user = useUserStore();
const visible = ref(false);
const month = ref('');
const selectedDate = ref('');
const recordDates = ref<string[]>([]);
const weekdays = computed(() => ['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map((key) => t(key)));
let requestVersion = 0;
let panelTop = 44;
try { panelTop = Number(uni.getSystemInfoSync().statusBarHeight || 0) + 44; } catch {}

function todayKey() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}
function isDisabled(date: string) {
  return !date || date > (props.endDate || todayKey()) || (!!props.startDate && date < props.startDate);
}
const monthTitle = computed(() => {
  const [year, value] = month.value.split('-');
  return t('{year}年{month}月', { year, month: Number(value) });
});
const days = computed(() => calendarCells(month.value).map(date => ({
  date, label: date ? Number(date.slice(-2)) : '', disabled: isDisabled(date),
  recorded: recordDates.value.includes(date), selected: date === selectedDate.value,
  today: date === todayKey(),
})));
const canPrevious = computed(() => !props.startDate || month.value > props.startDate.slice(0, 7));
const canNext = computed(() => month.value < (props.endDate || todayKey()).slice(0, 7));

async function loadDates() {
  const version = ++requestVersion;
  const token = user.token;
  const userId = user.userInfo?.id;
  recordDates.value = [];
  try {
    const result = await calendarIndex(month.value);
    if (version !== requestVersion || !visible.value || token !== user.token || userId !== user.userInfo?.id) return;
    recordDates.value = Object.entries(result).filter(([, state]) => state !== 'not_indexed').map(([date]) => date);
  } catch { /* Index availability must never block choosing a date. */ }
}
function open() {
  const initial = validCalendarDate(props.date) ? props.date : selectedDate.value || todayKey();
  selectedDate.value = initial;
  month.value = initial.slice(0, 7);
  visible.value = true;
  void loadDates();
}
function close() {
  ++requestVersion;
  visible.value = false;
  recordDates.value = [];
  emit('close');
}
function switchMonth(offset: number) {
  if ((offset < 0 && !canPrevious.value) || (offset > 0 && !canNext.value)) return;
  month.value = moveCalendarMonth(month.value, offset);
  const [year, value] = month.value.split('-').map(Number);
  emit('monthSwitch', { year, month: value });
  void loadDates();
}
function chooseDate(date: string) {
  if (!validCalendarDate(date) || isDisabled(date)) return;
  selectedDate.value = date;
  const [year, month, day] = date.split('-').map(Number);
  const value = { fulldate: date, year, month, date: day };
  emit('change', value);
  emit('confirm', value);
  close();
}
function backToday() { chooseDate(todayKey()); }
onUnmounted(() => { ++requestVersion; });
defineExpose({ open, close });
</script>

<template>
  <view v-if="visible" class="record-calendar">
    <view class="record-calendar__mask" @tap="close" @touchmove.stop.prevent />
    <view class="record-calendar__panel" :style="{ top: `${panelTop}px`, maxHeight: `calc(100vh - ${panelTop + 24}px)` }" role="dialog" :aria-label="t('选择日期')" @touchmove.stop.prevent>
      <view class="record-calendar__heading">
        <button class="record-calendar__arrow" :disabled="!canPrevious" :aria-label="t('上个月')" @tap="switchMonth(-1)">
          <uv-icon name="arrow-left" size="20" color="#17191d" />
        </button>
        <text class="record-calendar__title">{{ monthTitle }}</text>
        <button class="record-calendar__arrow" :disabled="!canNext" :aria-label="t('下个月')" @tap="switchMonth(1)">
          <uv-icon name="arrow-right" size="20" color="#17191d" />
        </button>
      </view>
      <view class="record-calendar__weekdays">
        <text v-for="day in weekdays" :key="day" class="record-calendar__weekday">{{ day }}</text>
      </view>
      <scroll-view scroll-y class="record-calendar__dates">
        <view class="record-calendar__grid">
          <view v-for="(day, index) in days" :key="day.date || `blank-${index}`"
            class="record-calendar__day" :class="{ 'is-disabled': day.disabled, 'is-selected': day.selected, 'is-today': day.today }"
            :role="day.date ? 'button' : undefined" :aria-label="day.date || undefined" :aria-disabled="day.disabled" @tap="chooseDate(day.date)">
            <text class="record-calendar__number">{{ day.label }}</text>
            <view v-if="day.recorded" class="record-calendar__dot" />
          </view>
        </view>
      </scroll-view>
      <view class="record-calendar__footer">
        <button class="record-calendar__today" @tap="backToday">{{ t('回到今天') }}</button>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.record-calendar__mask { position: fixed; inset: 0; z-index: 10000; background: rgba(0, 0, 0, .38); }
.record-calendar__panel { position: fixed; left: 0; right: 0; z-index: 10001; box-sizing: border-box; display: flex; flex-direction: column; padding: 24rpx 30rpx 28rpx; border-radius: 0 0 38rpx 38rpx; background: #fff; overflow: hidden; }
.record-calendar__heading { display: flex; align-items: center; justify-content: center; gap: 46rpx; padding: 8rpx 0 34rpx; flex-shrink: 0; }
.record-calendar__title { min-width: 250rpx; text-align: center; font-size: 36rpx; line-height: 1.5; font-weight: 600; color: #121418; }
.record-calendar__arrow { display: flex; align-items: center; justify-content: center; width: 56rpx; height: 56rpx; min-height: 0; margin: 0; padding: 0; border-radius: 50%; background: #f5f6f7; }
.record-calendar__arrow::after, .record-calendar__today::after { border: 0; }
.record-calendar__arrow[disabled] { opacity: .3; }
.record-calendar__weekdays, .record-calendar__grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); }
.record-calendar__weekdays { padding-bottom: 10rpx; flex-shrink: 0; }
.record-calendar__weekday { text-align: center; font-size: 26rpx; line-height: 48rpx; color: #979b9f; }
.record-calendar__dates { min-height: 0; max-height: 768rpx; flex-shrink: 1; }
.record-calendar__day { position: relative; display: flex; flex-direction: column; align-items: center; justify-content: center; height: 128rpx; }
.record-calendar__number { display: flex; align-items: center; justify-content: center; width: 58rpx; height: 58rpx; border-radius: 50%; font-size: 32rpx; font-weight: 600; line-height: 58rpx; color: #14171b; }
.record-calendar__day.is-today .record-calendar__number { color: #3777ee; }
.record-calendar__day.is-selected .record-calendar__number { background: #edf2ff; color: #2f70ff; }
.record-calendar__day.is-disabled .record-calendar__number { color: #d1d5da; }
.record-calendar__dot { position: absolute; bottom: 16rpx; width: 11rpx; height: 11rpx; border-radius: 50%; background: #3777ee; }
.record-calendar__footer { display: flex; justify-content: flex-end; flex-shrink: 0; padding: 26rpx 6rpx 2rpx; }
.record-calendar__today { margin: 0; padding: 0 32rpx; border-radius: 20rpx; background: #eef3ff; color: #4275d8; font-size: 28rpx; line-height: 76rpx; font-weight: 500; }
</style>
