<script setup lang="ts">
import { ref } from 'vue';
import { onShow, onResize } from '@dcloudio/uni-app';
import { readHeaderGeometry } from './headerGeometry';
import { useI18n } from '@/i18n';
const { t } = useI18n();
const props = defineProps<{ title: string; inverse?: boolean; back?: boolean; backAction?: () => void }>();
const goBack = () => props.backAction ? props.backAction() : uni.navigateBack();
const geometry = ref(readHeaderGeometry(uni));
const refreshGeometry = () => { geometry.value = readHeaderGeometry(uni); };
onShow(refreshGeometry);
onResize(refreshGeometry);
</script>

<template>
  <view class="v13-header" :class="{ 'v13-header--inverse': inverse }" :style="{ paddingTop: `${geometry.statusHeight}px`, paddingRight: `${geometry.capsuleInset}px` }">
    <view class="v13-header__line" :style="{ minHeight: `${geometry.lineHeight}px` }">
      <view v-if="back" class="v13-header__back" role="button" :aria-label="t('返回')" @tap="goBack"><uv-icon name="arrow-left" :color="inverse ? '#ffffff' : '#102640'" size="22" /></view>
      <text class="v13-header__title">{{ title }}</text>
    </view>
  </view>
</template>

<style scoped>
.v13-header { box-sizing: border-box; padding-left: 46rpx; color: #102640; }
.v13-header--inverse { color: #fff; }
.v13-header__line { display: flex; align-items: center; gap: 12rpx; font-size: var(--v2-header-size, 42rpx); font-weight: 600; line-height: 1.3; }
.v13-header__title { flex: 1; min-width: 0; overflow-wrap: anywhere; word-break: break-word; }
.v13-header__back { flex-shrink: 0; min-width: 44px; min-height: 44px; display: flex; align-items: center; }
</style>
