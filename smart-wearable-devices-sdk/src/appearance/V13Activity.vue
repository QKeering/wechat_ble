<script setup lang="ts">
import { computed } from 'vue';
import { optionalNumber } from './preferences';
const props = defineProps<{ date: string; overview?: any; summary?: any; goal?: any; expanded: boolean }>();
const emit = defineEmits<{ (event: 'calendar'): void; (event: 'expand'): void }>();
const steps = computed(() => optionalNumber(props.overview?.step ?? props.summary?.todayStep));
const target = computed(() => {
  for (const value of [props.goal?.step, props.goal?.stepTarget, props.goal?.targetStep, props.overview?.targetStep]) {
    const number = optionalNumber(value); if (number && number > 0) return number;
  }
  return null;
});
const percent = computed(() => target.value && steps.value != null ? Math.round(steps.value / target.value * 100) : null);
const activityMinutes = computed(() => optionalNumber(props.overview?.motionTime ?? props.summary?.motionTime));
const goalSettings = () => uni.navigateTo({ url: '/pagesA/mines/setting' });
</script>

<template>
  <view class="v13-page v13-activity">
    <view class="v13-activity__date" role="button" @tap="emit('calendar')"><text>{{ date }} · 当日记录</text><uv-icon name="calendar" size="18" color="#586A7D" /></view>
    <view class="v13-activity__steps">{{ steps ?? '—' }}<text v-if="steps != null">步</text></view>
    <text class="v13-copy">{{ target ? `自定目标${target}步` : '尚未设置步数目标' }}{{ percent != null ? ` · 完成约${percent}%` : '' }}</text>
    <view v-if="percent != null" class="v13-activity__track"><view :style="{ width: `${Math.min(percent, 100)}%` }" /></view>
    <view v-if="target" class="v13-activity__scale"><text>0</text><text>{{ target }}步</text></view>
    <view class="v13-activity__time"><text class="v13-copy">活动时长</text><view>{{ activityMinutes ?? '—' }}<text v-if="activityMinutes != null">分钟</text></view></view>
    <text class="v13-heading">以自己的节奏，走过今天</text>
    <text class="v13-copy">可以活动，也可以休息。目标由你设置，不需要用一天的数字评判自己。</text>
    <button class="v13-activity__button" @tap="goalSettings">调整我的目标</button>
    <view class="v13-row" role="button" @tap="emit('expand')"><text>{{ expanded ? '收起详细记录' : '查看消耗、强度与详细记录' }}</text><uv-icon :name="expanded ? 'arrow-up' : 'arrow-down'" size="16" color="#2459B8" /></view>
    <text class="v13-copy">设备记录，以最近同步为准。当日数据不一定是全天结果；缺测保留为空。</text>
  </view>
</template>

<style scoped>
.v13-activity { min-height: 0; padding: 28rpx 46rpx 54rpx; }
.v13-activity__date { display: flex; justify-content: space-between; align-items: center; min-height: 44px; color: #586a7d; font-size: 26rpx; }
.v13-activity__steps { font-family: Georgia, 'Times New Roman', serif; font-size: 112rpx; line-height: 1.3; margin-top: 76rpx; }
.v13-activity__steps text { font-family: 'PingFang SC', sans-serif; font-size: 32rpx; margin-left: 8rpx; }
.v13-activity__track { height: 12rpx; border-radius: 8rpx; background: #dce3ea; margin-top: 56rpx; overflow: hidden; }
.v13-activity__track view { height: 100%; background: #2459b8; border-radius: 8rpx; }
.v13-activity__scale { display: flex; justify-content: space-between; color: #586a7d; font-size: 24rpx; margin-top: 20rpx; }
.v13-activity__time { margin: 48rpx 0 70rpx; }
.v13-activity__time view { font-family: Georgia, serif; font-size: 52rpx; margin-top: 20rpx; }
.v13-activity__time text { font-family: 'PingFang SC', sans-serif; font-size: 25rpx; margin-left: 6rpx; }
.v13-activity__button { min-height: 44px; background: #e6eef8; color: #2459b8; font-size: 29rpx; line-height: 44px; border-radius: 28rpx; margin-top: 36rpx; }
.v13-activity__button::after { border: 0; }
</style>
