<script setup lang="ts">
const props = defineProps<{ title: string; inverse?: boolean; back?: boolean; backAction?: () => void }>();
const goBack = () => props.backAction ? props.backAction() : uni.navigateBack();
let statusHeight = 24;
let capsuleInset = 105;
try {
  const system = uni.getSystemInfoSync();
  statusHeight = system.statusBarHeight || 24;
  // #ifdef MP-WEIXIN
  const capsule = uni.getMenuButtonBoundingClientRect();
  capsuleInset = system.windowWidth - capsule.left + 12;
  // #endif
} catch { /* System defaults also allow an H5 preview. */ }
</script>

<template>
  <view class="v13-header" :class="{ 'v13-header--inverse': inverse }" :style="{ paddingTop: `${statusHeight}px`, paddingRight: `${capsuleInset}px` }">
    <view class="v13-header__line">
      <view v-if="back" class="v13-header__back" role="button" aria-label="返回" @tap="goBack"><uv-icon name="arrow-left" :color="inverse ? '#ffffff' : '#102640'" size="22" /></view>
      <text>{{ title }}</text>
    </view>
  </view>
</template>

<style scoped>
.v13-header { box-sizing: border-box; padding-left: 46rpx; color: #102640; }
.v13-header--inverse { color: #fff; }
.v13-header__line { height: 52px; display: flex; align-items: center; gap: 12rpx; font-size: 42rpx; font-weight: 600; }
.v13-header__back { min-width: 44px; min-height: 44px; display: flex; align-items: center; }
</style>
