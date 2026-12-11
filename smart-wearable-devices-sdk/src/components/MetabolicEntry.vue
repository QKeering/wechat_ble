<script setup lang="ts">
defineProps<{classic?:boolean}>();
import { onMounted } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { useI18n } from '@/i18n';
import { useMetabolicObservation } from '@/composables/useMetabolicObservation';
import { METABOLIC_OBSERVATION_ENABLED } from '@/features/health';

const { t } = useI18n();
const { accessible, load } = useMetabolicObservation(false);
const loadIfEnabled = () => {
  if (METABOLIC_OBSERVATION_ENABLED) void load();
};
onMounted(loadIfEnabled);
onShow(loadIfEnabled);
const open = () => uni.navigateTo({ url: '/pagesA/healths/metabolic/index' });
</script>
<template>
  <view v-if="METABOLIC_OBSERVATION_ENABLED && accessible" class="metabolic-entry" :class="{classic}" role="button" @tap="open">
    <view class="entry-line"><text class="entry-title">{{ t('代谢观察') }}</text><uv-icon name="arrow-right" color="#586A7D" size="16" /></view>
    <text class="entry-copy">{{ t('血脂、血糖、尿酸与血压参考') }}</text>
    <text class="entry-note">{{ t('5项独立查看 · 含PPG血管年龄') }}</text>
  </view>
</template>
<style scoped>
.metabolic-entry{margin:0;padding:32rpx 0;border-bottom:1rpx solid #dfe5e9;color:#102640}.entry-line{display:flex;align-items:center;justify-content:space-between;min-height:44px}.entry-title{font-size:30rpx;font-weight:500}.entry-copy,.entry-note{display:block;font-size:25rpx;line-height:1.7;color:#586a7d}.entry-note{font-size:23rpx;margin-top:8rpx}
.classic{background:#fff;border:0;border-radius:50rpx;margin-top:30rpx;padding:30rpx 40rpx}.classic .entry-title{font-size:36rpx;font-weight:400}
</style>
