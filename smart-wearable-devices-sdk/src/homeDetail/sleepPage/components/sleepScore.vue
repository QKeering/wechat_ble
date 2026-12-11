<script setup lang="ts">
// @ts-nocheck
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import { ref, computed, watch } from 'vue';
import type { sleepOverview, sleepSegment } from '@/types/api/homeDetail';
import { normalizeSleepScore } from '@/utils/sleepOverview';
import SleepConclusion from './SleepConclusion.vue';
import { buildSleepScoreFactors, sleepEfficiencyValue } from '../sleepFactors';
import { dailySleepMinutes, optionalNumber } from '@/appearance/preferences';
const { t, tt } = useI18n();

const props = defineProps({
  currentDate: {type:String,default:''},
  sleepHeartRate: { type: Object, default: () => ({}) },
  sleepHrv: { type: Object, default: () => ({}) },
  sleepTemperature: { type: Object, default: () => ({}) },
  temperatureUnsupported: { type: Boolean, default: false },
  sleepOverviewObj: {
    type: Object as () => sleepOverview,
    default: () => ({})
  },
  sleepSegmentObj: {
    type: Object as () => sleepSegment,
    default: () => ({})
  }
});

const popupRef = ref();
const expandedFactor=ref<string|null>(null);
const scoreExplanation=computed(()=>props.sleepOverviewObj?.algorithm?.scoreExplanation);
watch(()=>props.sleepOverviewObj,()=>{expandedFactor.value=null;});
const emit = defineEmits(['update:isPopupActive']);
const factorTotalScore = computed(()=>optionalNumber(props.sleepOverviewObj?.sleepScore));
const factors = computed(() => buildSleepScoreFactors(props.sleepOverviewObj));
const openFactors = () => popupRef.value?.open();
const closeFactors = () => popupRef.value?.close();
const onFactorsChange = (event: { show: boolean }) => emit('update:isPopupActive', event.show);

const sleepScoreValue = computed(() => dailySleepMinutes(props.sleepOverviewObj?.sleepDuration) == null ? null : normalizeSleepScore(props.sleepOverviewObj?.sleepScore));

// 睡眠质量文本
const sleepQualityText = computed(() => {
  const level=props.sleepOverviewObj?.algorithm?.level;
  if(['优秀','良好','一般','较差','数据不足'].includes(level))return tt(level);
  const value=factorTotalScore.value;
  return value==null?'--':value>=80?t('优秀'):value>=60?t('良好'):value>=40?t('一般'):t('较差');
});

// 从 chartDataSection 中获取各睡眠阶段的时长（分钟）
const getSleepStageMinutes = (stageName: string): number => {
  if (!props.sleepSegmentObj?.chartDataSection || !Array.isArray(props.sleepSegmentObj.chartDataSection)) return 0;
  const stage = props.sleepSegmentObj.chartDataSection.find((item) => item?.time === stageName);
  const value = optionalNumber(stage?.value);
  return value ?? 0;
};

// 睡眠效率计算：(深睡+浅睡+快速眼动)/ (深睡+浅睡+快速眼动+清醒时间）
const sleepEfficiency = computed(() => {
  return sleepEfficiencyValue(props.sleepOverviewObj,props.sleepSegmentObj);
});

// 睡眠时长（分钟）
const sleepDurationMinutes = computed(() => {
  const reported=optionalNumber(props.sleepOverviewObj?.sleepDuration);
  if(reported!==null&&reported>=0)return Math.round(reported);
  return getSleepStageMinutes('深睡') + getSleepStageMinutes('浅睡') + getSleepStageMinutes('快速眼动');
});

// 格式化睡眠时长为小时分钟
const formattedSleepDuration = computed(() => {
  const hours = Math.floor(sleepDurationMinutes.value / 60);
  const minutes = sleepDurationMinutes.value % 60;
  return { hours, minutes };
});

const deepSleepRatio = computed(() => {
  if (!sleepDurationMinutes.value) return 0;
  return Math.round((getSleepStageMinutes('深睡') / sleepDurationMinutes.value) * 100);
});

const awakeCountText = computed(() => {
  const awakeCount = optionalNumber(props.sleepOverviewObj?.awakeCount);
  if (awakeCount == null || !Number.isInteger(awakeCount)) return '--';
  return awakeCount.toString();
});

// 圆环进度条颜色
const progressColor = computed(() => {
  const score = sleepScoreValue.value || 0;
  if (score >= 81) return '#6366f1';
  if (score >= 61) return '#60a5fa';
  if (score >= 41) return '#34d399';
  if (score >= 21) return '#fbbf24';
  if (score <= 0) return '#c7cbd8';
  return '#f87171';
});

// 计算环形进度的 conic-gradient 样式
const progressStyle = computed(() => {
  const score = sleepScoreValue.value || 0;
  const percentage = Math.min(100, Math.max(0, score)); // 限制在 0-100 范围内
  // 使用 conic-gradient 创建环形进度
  // 从顶部（0度）开始，顺时针绘制进度
  const gradient = `conic-gradient(${progressColor.value} ${percentage}%, #eef0ff ${percentage}%, #eef0ff 100%)`;
  return {
    background: gradient,
    opacity: score > 0 ? 1 : 0
  };
});

</script>

<template>
  <view class="bg-white r-50 mb-30 p-30">
    <view class="score-title fs-36">
      {{ t('睡眠评分') }}
      <slot></slot>
    </view>

    <!-- 圆环评分区域 -->
    <view class="ring-section">
      <view class="ring-container">
        <!-- 圆环进度（使用 conic-gradient） -->
        <view class="ring-circle ring-progress" :style="progressStyle"></view>
        <!-- 圆环中心遮罩（创建环形效果） -->
        <view class="ring-circle ring-mask"></view>
        <!-- 圆环中心内容 -->
        <view class="ring-content">
          <view class="score-number" :style="{ color: progressColor }">
            {{ sleepScoreValue ?? '--' }}
          </view>
          <view class="score-label" :style="{ color: progressColor }">
            {{ sleepQualityText }}
          </view>
        </view>
      </view>
    </view>

    <!-- 睡眠评分因素 -->
    <view class="factor-row" @tap="openFactors">
      <text class="factor-text">{{ t('睡眠评分因素') }}</text>
      <text class="factor-arrow">›</text>
    </view>

    <!-- 评分因素详情（展开时显示） -->
    <uv-popup ref="popupRef" mode="bottom" :round="28" @change="onFactorsChange">
      <view class="sleep-factors-panel">
        <view class="factors-header">
          <text>{{ t('睡眠评分') }} ⓘ</text>
          <view class="factors-close" role="button" :aria-label="t('关闭睡眠评分因素')" @tap="closeFactors">×</view>
        </view>
        <scroll-view scroll-y class="factors-scroll">
          <view class="factors-body">
            <view class="factors-heading">{{ t('综合得分') }} <text>{{factorTotalScore==null?t('待生成'):t('{score}分',{score:factorTotalScore})}}</text></view>
            <view v-if="!factors.length" class="factors-note">{{ t('暂无有效评分分项。') }}</view>
            <view v-for="factor in factors" :key="factor.key" class="sleep-factor" @tap="expandedFactor=expandedFactor===(factor.key||factor.label)?null:(factor.key||factor.label)">
              <view class="sleep-factor-row"><text class="sleep-factor-label">{{ factor.label }}</text><text class="sleep-factor-value">{{ factor.value }}</text></view><text v-if="factor.summary" class="factor-summary">{{factor.summary}}</text><view v-if="expandedFactor===(factor.key||factor.label) && ((factor.explanation||[]).length || (factor.components||[]).length || factor.dataStatus==='default' || factor.dataStatus==='partial')" class="factor-details"><text v-if="factor.dataStatus==='default'" class="factor-state">{{ t('默认计分，非实测结果') }}</text><text v-else-if="factor.dataStatus==='partial'" class="factor-state">{{ t('部分记录') }}</text><text v-for="(line,index) in factor.explanation||[]" :key="index">{{line}}</text><view v-for="component in factor.components||[]" :key="component.key" class="factor-component"><text>{{component.title}} {{component.score}} / {{ t('{score}分', { score: component.maxScore }) }}</text><text v-if="component.description">{{component.description}}</text></view></view>
              
            </view>
            <view class="factors-note">{{ t('注：本产品非医疗器械，如遇不适，请咨询有资质的医疗机构。') }}</view>
          </view>
        </scroll-view>
      </view>
    </uv-popup>

    <!-- 数据网格 -->
    <view class="stats-grid">
      <view class="stat-box">
        <view class="stat-label">{{ t('睡眠时长') }}</view>
        <view class="stat-value">
          <text>{{ formattedSleepDuration.hours || '00' }}</text>
          <text class="stat-unit">{{ t('小时') }}</text>
          <text>{{ formattedSleepDuration.minutes.toString().padStart(2, '0') || '00' }}</text>
          <text class="stat-unit">{{ t('分钟') }}</text>
        </view>
      </view>
      <view class="stat-box">
        <view class="stat-label">{{ t('睡眠效率') }}</view>
        <view class="stat-value">
          <text>{{ sleepEfficiency === null ? '--' : sleepEfficiency }}</text>
          <text class="stat-unit">%</text>
        </view>
      </view>
    </view>
    <SleepConclusion v-if="currentDate && Number(sleepOverviewObj?.sleepDuration)>0" :day="currentDate" :revision="String(sleepOverviewObj?.sleepScore)+'|'+String(sleepOverviewObj?.sleepDuration)" />
  </view>
</template>

<style lang="scss" scoped>
.factor-summary,.factor-state{display:block;font-size:25rpx;line-height:1.8;color:#7e8b96;margin-top:10rpx}.factor-state{color:#a17d48}.factor-details{background:#f7f9fc;border-radius:16rpx;padding:22rpx;margin-top:18rpx}.factor-details text{display:block;font-size:25rpx;line-height:1.9;color:#647487}.factor-component{padding-top:16rpx;margin-top:14rpx;border-top:1rpx solid #e4eaf0}
.sleep-factors-panel { background: #fff; border-radius: 36rpx 36rpx 0 0; overflow: hidden; }
.factors-header { position: relative; display: flex; align-items: center; justify-content: center; height: 116rpx; font-size: 38rpx; font-weight: 700; color: #15171c; }
.factors-close { position: absolute; right: 28rpx; width: 64rpx; height: 64rpx; border-radius: 50%; background: #f5f5f5; text-align: center; line-height: 60rpx; font-size: 50rpx; font-weight: 400; }
.factors-scroll { height: 72vh; }
.factors-body { padding: 20rpx 36rpx 40rpx; padding: 20rpx 36rpx calc(40rpx + env(safe-area-inset-bottom)); }
.factors-heading text{float:right;font-size:30rpx;color:#2e70fc}.sleep-factor{padding-bottom:22rpx;border-bottom:1rpx solid #edf1f5}
.factors-heading { font-size: 36rpx; font-weight: 700; margin: 4rpx 0 48rpx; }
.sleep-factor { margin-bottom: 48rpx; }
.sleep-factor-row { display: flex; align-items: baseline; justify-content: space-between; gap: 20rpx; margin-bottom: 22rpx; }
.sleep-factor-label { font-size: 30rpx; font-weight: 600; color: #17191d; flex-shrink: 0; }
.sleep-factor-value { font-size: 28rpx; color: #45484f; text-align: right; line-height: 1.5; overflow-wrap: anywhere; }
.factor-track { height: 7rpx; border-radius: 8rpx; overflow: hidden; background: #efefef; }
.factor-fill { height: 100%; border-radius: inherit; background: #48bfb4; }
.factors-note { color: #92959b; font-size: 25rpx; line-height: 1.7; margin-top: 24rpx; }
.ring-section {
  display: flex;
  flex-direction: column;
  align-items: center;
  margin-bottom: 8px;
}

.ring-container {
  position: relative;
  width: 140px;
  height: 140px;
}

.ring-circle {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 100%;
  border-radius: 50%;
  box-sizing: border-box;
}

.ring-bg {
  display: none; /* 不再需要单独的背景 */
}

.ring-progress {
  border: none;
  border-radius: 50%;
  transition: opacity 0.3s ease;
}

.ring-mask {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 100px;
  height: 100px;
  border-radius: 50%;
  background-color: #ffffff; /* 与页面背景色相同 */
}

.ring-content {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  text-align: center;
}

.score-number {
  font-size: 40px;
  font-weight: 700;
  line-height: 1;
  letter-spacing: -2px;
}

.score-label {
  font-size: 18px;
  margin-top: 8px;
  font-weight: 500;
}

.factor-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 8px;
  border-radius: 12px;
}

.factor-text {
  font-size: 16px;
  color: #1f2937;
  font-weight: 500;
}

.factor-arrow {
  color: #9ca3af;
  font-size: 14px;
  transition: transform 0.2s;
}

.factor-arrow-expanded {
  transform: rotate(90deg);
  color: #6366f1;
}

.factors-detail {
  margin-bottom: 24px;
  padding: 16px;
  background-color: #f9fafb;
  border-radius: 12px;
}

.factor-item {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 0;

  &:not(:last-child) {
    border-bottom: 1px solid #e5e7eb;
  }
}

.factor-item-label {
  font-size: 14px;
  color: #6b7280;
}

.factor-item-value {
  font-size: 14px;
  color: #111827;
  font-weight: 500;
}

.stats-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.stat-box {
  text-align: center;
  padding: 16px 12px;
}

.stat-label {
  font-size: 14px;
  color: #374151;
  font-weight: 500;
  margin-bottom: 8px;
}

.stat-value {
  font-size: 22px;
  font-weight: 700;
  color: #111827;
  line-height: 1.2;
}

.stat-unit {
  font-size: 14px;
  color: #6b7280;
  font-weight: 400;
  margin-left: 2px;
}
</style>
