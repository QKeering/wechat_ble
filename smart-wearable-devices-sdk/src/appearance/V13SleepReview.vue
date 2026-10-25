<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { getSleepOverview, getSleepSegment } from '@/common/api/homeDetail';
import { useUserStore } from '@/stores/user';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { isSuspiciousRwSleepRecord } from '@/utils/sleepDataQuality';
import { durationText } from './preferences';
import { clock, intervalStyle, reviewDates, validReviewMinutes, type SleepReviewRow } from './sleepReview';

const props = defineProps<{ date: string }>();
const emit = defineEmits<{ (event: 'select', date: string): void }>();
const user = useUserStore();
const rows = ref<SleepReviewRow[]>([]);
const loading = ref(false);
const error = ref('');
let version = 0;
const average = computed(() => {
  const values = rows.value.filter(row => !row.failed && row.minutes != null).map(row => row.minutes!);
  return values.length ? { minutes: Math.round(values.reduce((a, b) => a + b, 0) / values.length), count: values.length } : null;
});
const unwrap = (response: any) => response?.data ?? response?.result ?? response ?? {};
const load = async () => {
  const id = ++version;
  const account = String(user.userInfo?.id || user.token || '');
  rows.value = []; error.value = '';
  if (!user.token) { loading.value = false; error.value = '登录后查看睡眠趋势'; return; }
  loading.value = true;
  const dates = reviewDates(props.date);
  const result: SleepReviewRow[] = [];
  // Two nights at a time; no unbounded history scan or eager all-history preload.
  for (let offset = 0; offset < dates.length; offset += 2) {
    const chunk = await Promise.all(dates.slice(offset, offset + 2).map(async date => {
      try {
        const config = { custom: { toast: false, catch: true } };
        const [overview, segment] = await Promise.all([getSleepOverview({ date }, config), getSleepSegment({ date }, config)]);
        const data = unwrap(segment), record = unwrap(overview);
        const suspect = isSuspiciousRwSleepRecord({ protocol: resolveRingProtocol(user.deviceInfo || {}), durationMinutes: record.sleepDuration, awakeCount: record.awakeCount });
        return { date, minutes: suspect ? null : validReviewMinutes(record.sleepDuration), start: String(data.startTime || ''), end: String(data.endTime || '') };
      } catch { return { date, minutes: null, start: '', end: '', failed: true }; }
    }));
    if (id !== version) return;
    if (String(user.userInfo?.id || user.token || '') !== account) { rows.value = []; loading.value = false; return; }
    result.push(...chunk);
  }
  if (id !== version) return;
  rows.value = result;
  if (result.some(row => row.failed)) error.value = '部分日期加载失败，点击重试';
  loading.value = false;
};
watch(() => props.date, load);
onMounted(load);
onUnmounted(() => { version += 1; });
defineExpose({ refresh: load });
</script>

<template>
  <view class="v13-page v13-review">
    <text class="v13-heading">看看最近几晚</text>
    <text class="v13-copy">{{ reviewDates(date)[0] }} 至 {{ date }}</text>
    <view v-if="average" class="v13-review__average"><text>近7晚平均睡眠</text><text class="v13-review__number">{{ durationText(average.minutes) }}</text><text class="v13-copy">依据 {{ average.count }} 晚有效记录；缺失日期不补零</text></view>
    <text v-if="error" class="v13-review__retry" role="button" @tap="load">{{ error }}</text>
    <view v-if="loading" class="v13-review__loading">正在读取最近7晚的记录…</view>
    <template v-else>
      <text class="v13-review__title">夜间记录时段</text>
      <view class="v13-review__axis"><text>20:00</text><text>00:00</text><text>04:00</text><text>08:00</text><text>12:00</text></view>
      <view v-for="row in rows" :key="row.date" class="v13-review__row" role="button" :aria-label="`${row.date} ${durationText(row.minutes)}`" @tap="emit('select', row.date)">
        <text class="v13-review__day">{{ row.date.slice(5).replace('-', '/') }}</text>
        <view class="v13-review__track"><view v-if="intervalStyle(row)" class="v13-review__interval" :style="intervalStyle(row)!" /><text v-else class="v13-review__missing">{{ row.failed ? '加载失败' : '暂无完整时段' }}</text></view>
        <text class="v13-review__duration">{{ row.minutes ? durationText(row.minutes) : '—' }}</text>
      </view>
      <text class="v13-copy">横条是已记录的起止时段，右侧单列实际睡眠量，两者并不等同。点击一晚查看详情。</text>
      <view v-for="row in rows.filter(item => intervalStyle(item))" :key="`time-${row.date}`" class="v13-review__time"><text>{{ row.date.slice(5) }}</text><text>{{ clock(row.start) }} — {{ clock(row.end) }}</text></view>
      <text class="v13-copy">这段范围用于回顾，不作为个人基线或风险评分。</text>
    </template>
  </view>
</template>

<style scoped>
.v13-review { min-height: 0; padding: 28rpx 0; }
.v13-review__average { padding: 38rpx 0; font-size: 28rpx; }
.v13-review__number { display: block; font-size: 52rpx; line-height: 1.6; color: #102640; margin-top: 12rpx; }
.v13-review__title { display: block; font-size: 30rpx; font-weight: 600; margin: 22rpx 0; }
.v13-review__axis { display: flex; justify-content: space-between; padding: 0 0 14rpx 72rpx; margin-right: 132rpx; font-size: 11px; color: #586a7d; }
.v13-review__row { display: flex; align-items: center; gap: 12rpx; min-height: 52px; border-bottom: 1rpx solid #dce3ea; }
.v13-review__day { width: 60rpx; font-size: 22rpx; flex-shrink: 0; }
.v13-review__track { position: relative; height: 40rpx; flex: 1; background: repeating-linear-gradient(90deg,#dce3ea 0,#dce3ea 1rpx,transparent 1rpx,transparent 25%); }
.v13-review__interval { position: absolute; height: 24rpx; top: 8rpx; background: #afc8e6; border-radius: 5rpx; }
.v13-review__duration { width: 120rpx; text-align: right; font-size: 22rpx; flex-shrink: 0; }
.v13-review__missing { font-size: 21rpx; color: #586a7d; }
.v13-review__time { display: flex; justify-content: space-between; font-size: 23rpx; color: #586a7d; margin-top: 20rpx; }
.v13-review__loading { background: #eaf0f5; padding: 64rpx 28rpx; border-radius: 24rpx; margin-top: 32rpx; font-size: 26rpx; }
.v13-review__retry { display: flex; align-items: center; min-height: 44px; color: #2459b8; font-size: 26rpx; }
</style>
