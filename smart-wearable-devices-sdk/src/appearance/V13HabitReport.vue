<script setup lang="ts">
import { useDisplayPreferences } from "./displayPreferences";
const {displayStyle,motionClass}=useDisplayPreferences();
const { t } = useI18n();
import { computed } from 'vue';
import V13Header from './V13Header.vue';
import { useI18n } from '@/i18n';
import { optionalNumber } from './preferences';
const props = defineProps<{ summary?: any; sleepIndicators: any[]; activityIndicators: any[]; loading?: boolean; error?: string; updatedAt?: number }>();
const emit = defineEmits<{ (event: 'back'): void; (event: 'select', item: any): void; (event: 'refresh'): void }>();
const back = () => emit('back');
const score = computed(() => { const value = optionalNumber(props.summary?.habitScore?.score); return value != null && value <= 100 ? value : null; });
const sections = computed(() => [{ title: t('睡眠习惯'), items: props.sleepIndicators }, { title: t('活动习惯'), items: props.activityIndicators }]);
const updatedText = computed(() => {
  if (!props.updatedAt) return '';
  const date = new Date(props.updatedAt);
  return t('报告读取于 {month}月{day}日 {time}', { month: date.getMonth() + 1, day: date.getDate(), time: `${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}` });
});
</script>

<template>
  <view :style="displayStyle" :class="motionClass" class="v13-page">
    <V13Header :title="t('生活习惯')" back :back-action="back" />
    <view class="v13-content">
      <text class="v13-copy">{{ summary?.dateRange || t('等待本周记录') }}</text>
      <text v-if="loading" class="v13-copy">{{ t('正在更新报告…') }}</text>
      <text v-if="updatedText" class="v13-copy">{{ updatedText }}</text>
      <text v-if="error" class="v13-habit__retry" role="button" @tap="emit('refresh')">{{ error }}</text>
      <text class="v13-heading">{{ t('了解近期的生活节奏') }}</text>
      <view class="v13-habit__score">{{ score ?? '—' }}<text v-if="score != null">{{ t('分') }}</text></view>
      <text class="v13-copy">{{ score == null ? t('暂无可用的生活习惯评分') : t('生活习惯评分 · 来自近期记录') }}</text>
      <text v-if="summary?.habitScore?.trend" class="v13-copy">{{ summary.habitScore.trend }}</text>
      <view v-for="section in sections" :key="section.title" class="v13-habit__section">
        <text class="v13-habit__heading">{{ section.title }}</text>
        <view v-for="item in section.items" :key="item.name" class="v13-row" role="button" @tap="emit('select', item)"><view class="v13-habit__item"><view class="v13-habit__line"><text>{{ item.name }}</text><text>{{ item.current == null ? t('暂无记录') : item.level }}</text></view><view v-if="item.current != null" class="v13-habit__track"><view :style="{ width: `${Math.max(0, Math.min(100, item.current))}%` }" /></view><text class="v13-row__caption">{{ item.avg == null ? t('暂无前四周参考') : t('前四周平均 {avg}', { avg: item.avg }) }}</text></view><uv-icon name="arrow-right" color="#2459B8" size="15" /></view>
      </view>
      <text class="v13-copy">{{ t('缺少的指标不补零。习惯评分帮助回顾生活，不作为医疗诊断。') }}</text>
      <text class="v13-copy">{{ t('评分依据当前可用记录；数据补齐或更新后可能调整。') }}</text>
    </view>
  </view>
</template>

<style scoped>
.v13-habit__score { font-family: inherit; font-size: 116rpx; line-height: 1.3; margin-top: 46rpx; }
.v13-habit__score text { font-family: 'PingFang SC', sans-serif; font-size: 32rpx; margin-left: 8rpx; }
.v13-habit__section { margin: 60rpx 0 40rpx; }
.v13-habit__heading { font-size: 38rpx; font-weight: 600; }
.v13-habit__item { flex: 1; padding: 14rpx 0; min-width: 0; }
.v13-habit__line { display: flex; justify-content: space-between; gap: 18rpx; font-size: 28rpx; }
.v13-habit__line text:last-child { color: #586a7d; }
.v13-habit__track { height: 8rpx; margin-top: 22rpx; background: #dce3ea; border-radius: 6rpx; overflow: hidden; }
.v13-habit__track view { height: 100%; background: #2459b8; }
.v13-habit__retry { display: flex; align-items: center; min-height: 44px; color: #2459b8; font-size: 26rpx; line-height: 1.7; }
</style>

<style scoped>.v13-page{background:#f5f9fb;color:#24485c}.v13-activity__button{background:#dcebf2;color:#24485c}.v13-habit__line{flex-wrap:wrap}.v13-habit__score,.v13-activity__steps{color:#315f78}</style>
