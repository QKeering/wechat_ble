<script setup lang="ts">
import { computed } from 'vue';
import { durationText, optionalNumber } from './preferences';
import { buildSleepFactors } from '@/homeDetail/sleepPage/sleepFactors';
import { sleepBand } from './sleepBand';
import { clock } from './sleepReview';
const props = defineProps<{ date: string; detail?: any; overview?: any; segment?: any; heartRate?: any; hrv?: any; temperature?: any; temperatureUnsupported?: boolean; expanded: boolean }>();
const emit = defineEmits<{ (event: 'calendar'): void; (event: 'expand'): void; (event: 'review'): void }>();
const minutes = computed(() => optionalNumber(props.detail?.sleepDuration));
const goal = computed(() => optionalNumber(props.overview?.targetSleepMinutes));
const difference = computed(() => {
  if (!minutes.value || !goal.value) return '尚无可比较的睡眠目标';
  const delta = Math.round(minutes.value - goal.value);
  return delta === 0 ? '与设置的睡眠目标一致' : `比设置目标${delta < 0 ? '少' : '多'}${Math.abs(delta)}分钟`;
});
const factors = computed(() => buildSleepFactors(props.overview, props.segment, props.heartRate, props.hrv, props.temperature, props.temperatureUnsupported));
const signals = computed(() => [factors.value[0], factors.value[3], factors.value[4]]);
const band = computed(() => sleepBand(props.detail?.chartData, props.segment?.startTime, props.segment?.endTime));
</script>

<template>
  <view class="v13-page v13-sleep-record">
    <view class="v13-sleep-record__date" role="button" @tap="emit('calendar')"><text>{{ date }}</text><uv-icon name="calendar" size="18" color="#586A7D" /></view>
    <text class="v13-heading">这一晚，睡了多久</text>
    <view class="v13-sleep-record__total">{{ durationText(minutes) }}</view>
    <text class="v13-copy">{{ difference }}</text>
    <text v-if="goal" class="v13-copy">睡眠目标 {{ durationText(goal) }}</text>
    <view class="v13-sleep-record__review" role="button" @tap="emit('review')"><text>回顾最近7晚</text><uv-icon name="arrow-right" size="16" color="#2459B8" /></view>
    <view class="v13-sleep-record__timeline">
      <text class="v13-sleep-record__band-title">这一晚的记录</text>
      <template v-if="band.length"><view class="v13-sleep-record__band"><view v-for="(item, index) in band" :key="index" :class="`v13-sleep-record__band--${item.stage}`" :style="item.style" /></view><view class="v13-sleep-record__clocks"><text>{{ clock(segment?.startTime) }}</text><text>{{ clock(segment?.endTime) }}</text></view></template>
      <text v-else class="v13-copy">暂无可绘制的分段起止记录</text>
      <view class="v13-sleep-record__legend"><text>蓝色 · 睡眠</text><text>浅蓝 · 清醒</text></view>
      <text class="v13-copy">按记录时长绘制，缺失时段留空；没有分段时不推测清醒。</text>
    </view>
    <text class="v13-heading v13-sleep-record__signals-title">夜间信号</text>
    <view v-for="item in signals" :key="item.label" class="v13-sleep-record__signal"><text>{{ item.label }}</text><text>{{ item.value }}</text></view>
    <text class="v13-copy">指标来源随数据标识；缺失或估算不作为睡眠期实测值。</text>
    <button class="v13-sleep-record__more" @tap="emit('expand')">{{ expanded ? '收起更多指标' : '查看评分因素与更多指标' }}</button>
  </view>
</template>

<style scoped>
.v13-sleep-record { min-height: 0; padding: 28rpx 46rpx 50rpx; color: #102640; }
.v13-sleep-record__date { display: flex; justify-content: space-between; align-items: center; min-height: 44px; color: #586a7d; font-size: 26rpx; margin-bottom: 36rpx; }
.v13-sleep-record__total { font-family: Georgia, 'Songti SC', serif; font-size: 76rpx; line-height: 1.5; margin-top: 28rpx; }
.v13-sleep-record__review { display: flex; justify-content: space-between; align-items: center; min-height: 52px; color: #2459b8; font-size: 28rpx; margin: 20rpx 0; }
.v13-sleep-record__timeline { margin: 20rpx 0 48rpx; padding: 32rpx 0; border-top: 1rpx solid #dce3ea; border-bottom: 1rpx solid #dce3ea; }
.v13-sleep-record__band-title { display: block; font-size: 32rpx; font-weight: 600; margin-bottom: 32rpx; }
.v13-sleep-record__band { height: 60rpx; position: relative; background: #edf0ef; border-radius: 12rpx; overflow: hidden; }
.v13-sleep-record__band view { position: absolute; top: 0; height: 100%; }
.v13-sleep-record__band--sleep { background: #2459b8; }
.v13-sleep-record__band--awake { background: #afc8e6; }
.v13-sleep-record__clocks,.v13-sleep-record__legend { display: flex; justify-content: space-between; color: #586a7d; font-size: 23rpx; margin-top: 18rpx; }
.v13-sleep-record__signals-title { font-size: 40rpx; }
.v13-sleep-record__signal { display: flex; justify-content: space-between; align-items: center; gap: 24rpx; min-height: 104rpx; border-bottom: 1rpx solid #dce3ea; font-size: 26rpx; line-height: 1.7; }
.v13-sleep-record__signal text:last-child { text-align: right; color: #586a7d; }
.v13-sleep-record__more { min-height: 44px; margin: 42rpx 0 0; border-radius: 28rpx; background: #e6eef8; color: #2459b8; font-size: 27rpx; line-height: 44px; }
.v13-sleep-record__more::after { border: 0; }
</style>
