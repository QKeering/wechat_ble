<script setup lang="ts">
import { useDisplayPreferences } from './displayPreferences';
const { displayStyle,motionClass}=useDisplayPreferences();
const { t, tt } = useI18n();
import { computed, ref, watch } from 'vue';
import { durationText, durationParts, optionalNumber, dailySleepMinutes, invalidDailySleepMinutes } from './preferences';
import { buildSleepFactors } from '@/homeDetail/sleepPage/sleepFactors';
import { sleepBand } from './sleepBand';
import { clock } from './sleepReview';
import { useI18n } from '@/i18n';
const props = defineProps<{ date: string; detail?: any; overview?: any; segment?: any; heartRate?: any; hrv?: any; temperature?: any; temperatureUnsupported?: boolean; expanded: boolean; returnLabel?: string }>();
const emit = defineEmits<{ (event: 'calendar'): void; (event: 'expand'): void; (event: 'review'): void; (event: 'back'): void }>();
const sourceOpen = ref(false),awakeOpen=ref(false);
watch(()=>props.date,()=>{sourceOpen.value=false;awakeOpen.value=false;});
const definitions=()=>uni.navigateTo({url:`/pagesA/mines/metricDefinitions?date=${encodeURIComponent(props.date)}&metric=sleep`});
const feelings=()=>uni.navigateTo({url:`/pagesA/mines/v2Center?section=feelings&date=${encodeURIComponent(props.date)}`});
const recordNeedsReview=computed(()=>invalidDailySleepMinutes(props.detail?.sleepDuration));
const minutes = computed(() => dailySleepMinutes(props.detail?.sleepDuration));
const sleepParts=computed(()=>durationParts(minutes.value));
const goal = computed(() => optionalNumber(props.overview?.targetSleepMinutes));
const difference = computed(() => {
  if (!minutes.value || !goal.value) return t('尚无可比较的睡眠目标');
  const delta = Math.round(minutes.value - goal.value);
  return delta === 0 ? t('与设置的睡眠目标一致') : delta < 0 ? t('比设置目标少{minutes}分钟', { minutes: Math.abs(delta) }) : t('比设置目标多{minutes}分钟', { minutes: Math.abs(delta) });
});
const factors = computed(() => buildSleepFactors(props.overview, props.segment, props.heartRate, props.hrv, props.temperature, props.temperatureUnsupported));
const signals = computed(() => [factors.value[0], factors.value[3], factors.value[4]]);
const band = computed(() => sleepBand(props.detail?.chartData, props.segment?.startTime, props.segment?.endTime));
const awakeMinutes=computed(()=>band.value.filter(item=>item.stage==='awake').reduce((sum,item)=>sum+item.minutes,0));
</script>

<template>
  <view :style="displayStyle" :class="motionClass" class="v13-page v13-sleep-record">
    <view class="v13-sleep-record__date" role="button" @tap="emit('calendar')"><text>{{ date }}</text><uv-icon name="calendar" size="18" color="#526b7c" /></view>
    <text v-if="minutes" class="v13-copy">{{ t('本晚事实可用 · 个人参考未确认') }}</text>
    <text class="v13-copy">{{ t('本晚睡眠时长') }}</text>
    <view v-if="sleepParts" class="v13-sleep-record__total"><text>{{sleepParts.hours}}</text><text class="duration-unit">{{ t('小时') }}</text><text>{{sleepParts.minutes}}</text><text class="duration-unit">{{ t('分') }}</text></view><text v-else class="v13-copy">{{recordNeedsReview?t('睡眠时长待核对'):t('暂无睡眠记录')}}</text>
    <text v-if="minutes" class="v13-copy">{{ t('目前尚未提供可核验的个人参考，先不显示“比你平时高或低”。') }}</text>

    <text class="v13-copy">{{ difference }}</text>
    <text v-if="goal" class="v13-copy">{{ t('睡眠目标 {duration}', { duration: durationText(goal) }) }}</text>
    <view v-if="minutes" class="v2-comparison"><text class="v13-copy">{{ t('本晚 · 戒指估计') }}</text><view class="v2-track"><view :style="{width: `${Math.min(100, minutes / Math.max(minutes,goal || 0,480) * 100)}%`}"/></view><template v-if="goal"><text class="v13-copy">{{ t('自定目标 {duration}', { duration: durationText(goal) }) }}</text><view class="v2-track goal"><view :style="{width:`${Math.min(100,goal / Math.max(minutes,goal,480) * 100)}%`}"/></view></template><text class="v13-copy">{{ t('自定目标不等于个人历史参考。') }}</text></view>
    <view class="v13-sleep-record__timeline">
      <text class="v13-sleep-record__band-title">{{ t('记录区间不全是睡着') }}</text>
      <template v-if="band.length"><view class="v13-sleep-record__band"><view v-for="(item, index) in band" :key="index" :class="`v13-sleep-record__band--${item.stage}`" :style="item.style" /></view><view class="v13-sleep-record__clocks"><text>{{ clock(segment?.startTime) }}</text><text>{{ clock(segment?.endTime) }}</text></view></template>
      <text v-else class="v13-copy">{{ t('暂无可绘制的分段起止记录') }}</text>
      <view class="v13-sleep-record__legend"><text>{{ t('蓝色 · 睡眠') }}</text><text>{{ t('灰蓝 · 清醒') }}<template v-if="awakeMinutes"> {{durationText(awakeMinutes)}}</template></text></view><button v-if="band.length" class="v13-sleep-record__more quiet" :aria-expanded="awakeOpen" @tap="awakeOpen=!awakeOpen">{{awakeOpen?t('收起清醒片段说明'):t('清醒片段包含什么？')}} {{awakeOpen?"⌃":"⌄"}}</button><text v-if="awakeOpen&&band.length" class="v13-copy">{{awakeMinutes?t('仅合计已提供起止或时长、明确标为清醒的片段。'):t('当前分段中未提供明确的清醒片段，不代表整晚没有清醒。')}} {{ t('缺失时段不计入清醒；戒指估计与本人感受可能不同。') }}</text>
      <text class="v13-copy">{{ t('按记录时长绘制，缺失时段留空；没有分段时不推测清醒。') }}</text>
    </view>
    <text class="v13-heading v13-sleep-record__signals-title">{{ t('夜间信号') }}</text>
    <view v-for="item in signals" :key="item.label" class="v13-sleep-record__signal"><text>{{ tt(item.label) }}</text><text>{{ tt(item.value) }}</text></view>
    <text class="v13-copy">{{ t('指标来源随数据标识；缺失或估算不作为睡眠期实测值。') }}</text>
    <button class="v13-sleep-record__more" @tap="emit('back')">{{returnLabel||t('返回刚才的记录')}} →</button>
    <view class="v13-sleep-record__review" role="button" @tap="emit('review')"><text>{{ t('回顾最近7晚') }}</text><uv-icon name="arrow-right" size="16" color="#225b83" /></view>
    <button v-if="minutes" class="v13-sleep-record__more" @tap="definitions">{{ t('了解指标含义 →') }}</button>
    <button v-if="minutes" class="v13-sleep-record__more quiet" @tap="feelings">{{ t('记录所选日期的感受') }} ›</button>
    <view class="v13-row" @tap="sourceOpen = !sourceOpen"><text>{{ t('来源与个人参考') }}</text><text>{{ sourceOpen ? t('收起') : t('展开') }}</text></view><text v-if="sourceOpen" class="v13-copy">{{ t('睡眠来自戒指估计。区间内缺失不推算为清醒，夜间信号不直接视为扣分因素；未提供有效个人历史参考时不补造比较值。') }}</text>
    <view class="v13-row" role="button" @tap="definitions"><text>{{ t('指标定义与口径') }}</text><text>{{ t('查看') }} ›</text></view><button class="v13-sleep-record__more" @tap="emit('expand')">{{ expanded ? t('收起更多指标') : t('查看评分因素与更多指标') }}</button>
  </view>
</template>

<style scoped>
.v13-sleep-record { min-height: 0; padding: 28rpx 46rpx 50rpx; }
.v13-sleep-record__date { display: flex; justify-content: space-between; align-items: center; min-height: 44px; color: #526b7c; font-size: 26rpx; margin-bottom: 36rpx; }
.v13-sleep-record__total { font-family: inherit; margin-top: 28rpx; }
.v13-sleep-record__review { display: flex; justify-content: space-between; align-items: center; min-height: 52px; color: #225b83; font-size: 28rpx; margin: 20rpx 0; }
.v13-sleep-record__timeline { margin: 20rpx 0 48rpx; padding: 32rpx 0; border-top: 1rpx solid #dce3ea; border-bottom: 1rpx solid #dce3ea; }
.v13-sleep-record__band-title { display: block; font-size: 32rpx; font-weight: 600; margin-bottom: 32rpx; }
.v13-sleep-record__band { height: 60rpx; position: relative; background: #edf0ef; border-radius: 12rpx; overflow: hidden; }
.v13-sleep-record__band view { position: absolute; top: 0; height: 100%; }
.v13-sleep-record__clocks,.v13-sleep-record__legend { display: flex; justify-content: space-between; color: #526b7c; font-size: 23rpx; margin-top: 18rpx; }
.v13-sleep-record__signal { display: flex; justify-content: space-between; align-items: center; gap: 24rpx; min-height: 104rpx; border-bottom: 1rpx solid #dce3ea; font-size: 26rpx; line-height: 1.7; }
.v13-sleep-record__signal text:last-child { text-align: right; color: #526b7c; }
.v13-sleep-record__more { min-height: 44px; margin: 42rpx 0 0; border-radius: 28rpx; background: #d5e7f3; color: #225b83; }
.v13-sleep-record__more::after { border: 0; }
</style>

<style scoped>.v13-sleep-record{background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}.v13-sleep-record__signals-title{font-size:32rpx}.v13-sleep-record__band--sleep{background:#5d849a}.v13-sleep-record__band--awake{background:#bdc9cd}.v2-comparison{padding:22rpx 0}.v2-track{height:16rpx;border-radius:8rpx;background:#e0e9ee;margin:14rpx 0 22rpx;overflow:hidden}.v2-track view{height:100%;background:#6e95aa;border-radius:8rpx}.v2-track.goal view{background:#b6cbd7}</style>

<style scoped>
.v13-sleep-record__total{display:flex;align-items:baseline;flex-wrap:wrap;gap:0 8rpx;color:#163348;font-size:var(--v2-data-size,104rpx);line-height:1.4;font-variant-numeric:tabular-nums}
.v13-sleep-record__total .duration-unit{font-size:var(--v2-caption-size,26rpx);color:#526b7c;margin-right:12rpx}
.v13-sleep-record__more{font-size:var(--v2-body-size,30rpx);line-height:1.8;padding:20rpx 24rpx;white-space:normal}
.v13-sleep-record__more.quiet{background:transparent;text-align:left;padding-left:0}
</style>
