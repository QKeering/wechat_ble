<script setup lang="ts">
import { onMounted } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { useMetabolicObservation } from '@/composables/useMetabolicObservation';
import { METABOLIC_TARGETS } from '@/utils/metabolicDisplay';
const { accessible, load } = useMetabolicObservation(false);
onMounted(load);
onShow(load);
const open = () => uni.navigateTo({ url: '/pagesA/healths/metabolic/index' });
</script>
<template>
  <view v-if="accessible" class="metabolic-entry" role="button" @tap="open">
    <view class="metabolic-entry__heading"><text>代谢观察</text><text>查看 ›</text></view>
    <text class="metabolic-entry__copy">实测记录与模型状态，分别查看</text>
    <view class="metabolic-entry__items"><text v-for="item in METABOLIC_TARGETS" :key="item.key">{{ item.label }}</text></view>
    <text class="metabolic-entry__note">独立观察记录，不属于戒指即时测量</text>
  </view>
</template>
<style scoped>
.metabolic-entry{margin:28rpx 0;padding:32rpx;background:#fff;border:1rpx solid #dce5ee;border-radius:28rpx;color:#102640}.metabolic-entry__heading{display:flex;justify-content:space-between;font-size:32rpx;font-weight:600}.metabolic-entry__heading text:last-child{font-size:25rpx;color:#2459b8}.metabolic-entry__copy,.metabolic-entry__note{display:block;margin-top:16rpx;font-size:24rpx;color:#586a7d;line-height:1.6}.metabolic-entry__items{display:flex;flex-wrap:wrap;gap:14rpx;margin-top:24rpx}.metabolic-entry__items text{padding:12rpx 18rpx;border-radius:14rpx;background:#edf3fa;font-size:24rpx}.metabolic-entry__note{font-size:22rpx}
</style>
