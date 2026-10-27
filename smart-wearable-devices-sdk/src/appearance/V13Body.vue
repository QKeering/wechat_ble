<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { onHide, onShow } from '@dcloudio/uni-app';
import V13Header from './V13Header.vue';
import V13SleepReview from './V13SleepReview.vue';
import MetabolicEntry from '@/components/MetabolicEntry.vue';
import { localDate, useBodyRecords } from './useBodyRecords';
import { durationText, optionalNumber } from './preferences';
import { isSuspiciousRwSleepRecord } from '@/utils/sleepDataQuality';
import { useRingStore } from '@/stores';
import { resolveRingProtocol } from '@/sdk/ring-ble';

const emit = defineEmits<{ (event: 'report'): void; (event: 'measure'): void }>();
const { date, sleep, vital, activity, goal, loading, error, failed, load } = useBodyRecords();
const mode = ref<'records' | 'trends'>('records');
const trendsVisited = ref(false);
const review = ref<any>(null);
const showTrends = () => { trendsVisited.value = true; mode.value = 'trends'; };
const consumeReviewRequest = () => {
  const requested = String(uni.getStorageSync('qkeer:v13-review-date') || '');
  if (!/^\d{4}-\d{2}-\d{2}$/.test(requested)) return;
  uni.removeStorageSync('qkeer:v13-review-date');
  date.value = requested;
  showTrends();
};
onMounted(consumeReviewRequest);
onShow(consumeReviewRequest);
const ring = useRingStore();
onMounted(load);
const pickerOpen = ref(false);
const calendar = ref<any>(null);
const dayLabel = computed(() => `${Number(date.value.slice(5, 7))}月${Number(date.value.slice(8, 10))}日`);
const sleepMinutes = computed(() => {
  const minutes = optionalNumber(sleep.value.sleepDuration);
  const device = ring.boundDevice || ring.deviceInfo;
  const protocol = device ? resolveRingProtocol(device as any) : '';
  return minutes && !isSuspiciousRwSleepRecord({ protocol, durationMinutes: minutes, awakeCount: sleep.value.awakeCount }) ? minutes : null;
});
const measurements = computed(() => [
  { label: '当日心率', value: positive(vital.value.heartRateAvg ?? vital.value.heartRate), unit: '次/分' },
  { label: '当日HRV', value: vital.value.hrvDisplay?.displayMode === 'proxy' ? null : positive(vital.value.hrvAvg ?? vital.value.hrv), unit: '毫秒' },
  { label: '血氧', value: positive(vital.value.spo2Avg ?? vital.value.spo2), unit: '%' },
  { label: '皮肤温度', value: positive(vital.value.temperatureAvg), unit: '°C' }
]);
function positive(value: unknown) { const n = optionalNumber(value); return n && n > 0 ? n : null; }
const detail = (path: string, selectedDate = date.value) => uni.navigateTo({ url: `${path}?selectedDate=${selectedDate}&selectedDayIndex=3` });
const closeCalendar = () => { pickerOpen.value = false; uni.showTabBar({ animation: false, fail: () => {} }); };
const changeDate = (event: any) => { date.value = event.fulldate; closeCalendar(); load(); };
const openCalendar = () => { pickerOpen.value = true; uni.hideTabBar({ animation: false, fail: () => {} }); calendar.value?.open(); };
onHide(() => { if (pickerOpen.value) { calendar.value?.close(); closeCalendar(); } });
onUnmounted(() => { if (pickerOpen.value) closeCalendar(); });
defineExpose({ refresh: () => mode.value === 'trends' ? review.value?.refresh() : load(), openCalendar, closeCalendar });
</script>

<template>
  <view class="v13-page">
    <V13Header title="身体" />
    <view class="v13-content">
      <view class="v13-body__date" role="button" @tap="openCalendar"><text>{{ dayLabel }} · 身体记录</text><uv-icon name="calendar" size="18" color="#586A7D" /></view>
      <view class="v13-body__tabs"><button :class="{ selected: mode === 'records' }" @tap="mode = 'records'">记录</button><button :class="{ selected: mode === 'trends' }" @tap="showTrends">趋势</button></view>
      <V13SleepReview v-if="trendsVisited" v-show="mode === 'trends'" id="v13-review" ref="review" :date="date" @select="day => detail('/homeDetail/sleepPage/sleepPage', day)" />
      <view v-show="mode === 'records'">
      <text class="v13-heading">{{ date === localDate() ? '从昨晚，到今天' : '这一天的身体记录' }}</text>
      <text v-if="error" class="v13-body__error" role="button" @tap="load">{{ error }}</text>
      <view v-if="loading" class="v13-body__loading" aria-label="正在加载记录"><view /><view /></view>
      <template v-else>
        <view class="v13-body__sleep" role="button" @tap="detail('/homeDetail/sleepPage/sleepPage')">
          <view class="v13-body__section-line"><text>睡眠</text><uv-icon name="arrow-right" size="18" color="#102640" /></view>
          <view v-if="sleepMinutes" class="v13-body__sleep-value"><text>{{ Math.floor(sleepMinutes / 60) }}</text><text class="v13-body__sleep-unit">小时</text><text>{{ Math.round(sleepMinutes) % 60 }}</text><text class="v13-body__sleep-unit">分</text></view>
          <text v-else class="v13-body__sleep-value v13-body__sleep-value--empty">{{ failed.sleep ? '睡眠记录暂未加载' : '暂无睡眠记录' }}</text>
          <text v-if="failed.sleep && sleepMinutes" class="v13-copy">刷新失败，显示本次日期已加载的睡眠记录</text>
          <text class="v13-copy">{{ goal ? `睡眠目标 ${durationText(goal)}` : failed.goal ? '睡眠目标暂未加载，可重试' : '尚未设置睡眠目标' }}</text>
          <text v-if="failed.goal && goal" class="v13-copy">目标读取失败，保留已加载目标</text>
          <text class="v13-body__link">查看这晚的记录与睡眠分期</text>
        </view>
        <view class="v13-body__metrics">
          <view v-for="item in measurements" :key="item.label" class="v13-body__metric" role="button" @tap="detail('/homeDetail/vitalSigns/vitalSigns')">
            <text class="v13-copy">{{ item.label }}</text>
            <view class="v13-body__metric-value">{{ item.value ?? '—' }}<text v-if="item.value != null">{{ item.unit }}</text></view>
            <text class="v13-body__metric-caption">{{ failed.vital ? (item.value == null ? '暂未加载，请重试' : '已加载记录，刷新失败') : item.value == null ? '暂无有效记录' : '来自当日同步记录' }}</text>
          </view>
        </view>
        <view class="v13-row" role="button" @tap="detail('/homeDetail/exercise/exercise')"><view><text>{{ date === localDate() ? '今天的活动' : '当天的活动' }}</text><text class="v13-row__caption">{{ optionalNumber(activity.step) == null ? (failed.activity ? '活动记录暂未加载' : '暂无活动记录') : `${activity.step}步` }}{{ optionalNumber(activity.motionTime) == null ? '' : ` · 活动${activity.motionTime}分钟` }}</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
        <text v-if="failed.activity" class="v13-copy">{{ optionalNumber(activity.step) == null ? '活动记录暂未加载，请重试' : '活动刷新失败，显示本次日期已加载记录' }}</text>
        <view class="v13-row" role="button" @tap="detail('/homeDetail/relaxStatus/relaxStatus')"><view><text>压力与放松</text><text class="v13-row__caption">看看一天里的状态变化</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
        <view class="v13-row" role="button" @tap="emit('report')"><view><text>生活习惯报告</text><text class="v13-row__caption">了解近期的生活节奏</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
        <view class="v13-row" role="button" @tap="emit('measure')"><view><text>全面测量</text><text class="v13-row__caption">沿用戒指当前支持的测量项目</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
        <MetabolicEntry />
      </template>
      <text class="v13-copy v13-body__note">缺失的指标保留为空。记录帮助了解自身状态，不用于医疗诊断。</text>
      </view>
    </view>
    <uni-calendar ref="calendar" :insert="false" :end-date="localDate()" @confirm="changeDate" @close="closeCalendar" />
  </view>
</template>

<style scoped>
.v13-body__date { display: flex; justify-content: space-between; align-items: center; min-height: 44px; font-size: 25rpx; color: #586a7d; margin-bottom: 32rpx; }
.v13-body__tabs { display: flex; gap: 30rpx; margin-bottom: 30rpx; }
.v13-body__tabs button { min-height: 44px; margin: 0; padding: 0; background: transparent; font-size: 30rpx; color: #586a7d; border-radius: 0; }
.v13-body__tabs button::after { border: 0; }
.v13-body__tabs .selected { color: #2459b8; border-bottom: 3rpx solid #2459b8; }
.v13-body__sleep { padding: 34rpx; background: #eaf0f5; border-radius: 26rpx; margin-top: 60rpx; }
.v13-body__section-line { display: flex; justify-content: space-between; font-size: 30rpx; }
.v13-body__sleep-value { display: block; font-size: 80rpx; line-height: 1.25; margin-top: 48rpx; font-family: Georgia, 'Times New Roman', serif; }
.v13-body__sleep-unit { font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif; font-size: 30rpx; margin: 0 6rpx; }
.v13-body__sleep-value--empty { font-family: inherit; font-size: 42rpx; }
.v13-body__link { display: block; color: #2459b8; font-size: 26rpx; margin-top: 26rpx; }
.v13-body__metrics { display: grid; grid-template-columns: 1fr 1fr; gap: 36rpx 28rpx; padding: 36rpx 0; }
.v13-body__metric-value { font-family: Georgia, 'Times New Roman', serif; font-size: 64rpx; margin-top: 26rpx; }
.v13-body__metric-value text { font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif; font-size: 23rpx; margin-left: 6rpx; }
.v13-body__metric-caption { display: block; font-size: 23rpx; color: #586a7d; margin-top: 14rpx; }
.v13-body__note { margin-top: 40rpx; font-size: 23rpx; }
.v13-body__error { display: block; color: #2459b8; font-size: 26rpx; padding: 24rpx 0; }
.v13-body__loading { padding-top: 50rpx; }
.v13-body__loading view { height: 240rpx; border-radius: 24rpx; background: #eaf0f5; margin-bottom: 30rpx; }
</style>
