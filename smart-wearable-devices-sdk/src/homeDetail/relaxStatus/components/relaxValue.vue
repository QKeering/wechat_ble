<script setup lang="ts">
// @ts-nocheck
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import { computed, ref, watch } from 'vue';
import echarts from '@/utils/echarts';
import { baseOption } from '@/homeDetail/relaxStatus/echartOptions';
import type { Point, stressDetail, stressSummaryType } from '@/types/api/homeDetail';
import { cloneDeep } from 'lodash-es';

import { hasTrustedStressHrv, resolveStressSourceMode } from '@/utils/stressSource';

const { t } = useI18n();

const props = defineProps({
  stressDetail: {
    type: Object as () => stressDetail,
    default: () => ({})
  },
  stressSummaryObj: {
    type: Object as () => stressSummaryType,
    default: () => ({})
  }
});

watch(
  () => props.stressDetail,
  async (newVal, oldVal) => {
    if (newVal !== oldVal) {
      await initChart();
    }
  },
  { deep: true }
);
watch(
  () => props.stressSummaryObj,
  async (newVal, oldVal) => {
    if (newVal !== oldVal) {
      await initChart();
    }
  },
  { deep: true }
);

const chartRef = ref<any>(null);

const stressSourceMode = computed(() => {
  const detail = props.stressDetail || {};
  const summary = props.stressSummaryObj || {};
  const raw = detail.stressValue ?? detail.avgStressValue ?? detail.stress ?? detail.value;
  const numeric = Number(String(raw ?? '').replace(/[^\d.-]/g, ''));
  const chart = Array.isArray(detail.stressChart) ? detail.stressChart : [];
  const hasValue = (Number.isFinite(numeric) && numeric > 0) || chart.some((item: Point) => Number(item?.value) > 0);
  return resolveStressSourceMode([detail, summary], hasValue);
});
const hasTrustedStress = computed(() => stressSourceMode.value === 'real');
const stressValue = computed(() => {
  if (!hasTrustedStress.value) return '--';
  const detail = props.stressDetail || {};
  const value = detail.stressValue ?? detail.avgStressValue ?? detail.stress ?? detail.value;
  if (value === null || value === undefined || value === '') return '--';
  const numeric = Number(String(value).replace(/[^\d.-]/g, ''));
  return Number.isFinite(numeric) && numeric > 0 ? String(value) : '--';
});
const formatIntegerMetric = (value: unknown, fallback = '--') => {
  if (value == null || value === '') return fallback;
  const numeric = Number(String(value).replace(/[^\d.-]/g, ''));
  return Number.isFinite(numeric) && numeric > 0 ? String(Math.round(numeric)) : fallback;
};
const hasTrustedHrv = computed(() => hasTrustedStressHrv((props.stressDetail?.hrvDisplay as any) || null));
const latestHrvValue = computed(() =>
  hasTrustedHrv.value ? formatIntegerMetric(props.stressDetail?.latestHrvValue ?? props.stressDetail?.hrv) : '--'
);
const dailyAvgHrvValue = computed(() =>
  hasTrustedHrv.value ? formatIntegerMetric(props.stressDetail?.dailyAvgHrvValue ?? props.stressDetail?.avgHrvValue) : '--'
);

const getProcessedOption = () => {
  const newOption = cloneDeep(baseOption);
  const chart = hasTrustedStress.value && Array.isArray(props.stressDetail?.stressChart) ? props.stressDetail.stressChart : [];
  const xData = chart.map((item: Point) => item.time?.toString() || '00:00');
  const seriesData = chart.map((item: Point) => Number(item.value) || 0);

  newOption.xAxis.data = xData;
  newOption.series[0].data = seriesData;

  newOption.yAxis = {
    ...newOption.yAxis,
    min: 0,
    max: 150,
    interval: 30
  };

  newOption.xAxis.axisLabel = {
    ...newOption.xAxis.axisLabel,
    interval: 0,
    formatter: (value: string, index: number) => {
      const dataLength = newOption.xAxis.data.length;
      if (dataLength === 24) {
        return [0, 6, 12, 18, 23].includes(index) ? value : '';
      }

      const firstIndex = 0;
      const lastIndex = dataLength - 1;
      if (index === firstIndex || index === lastIndex) return value;
      if (dataLength <= 5) return value;
      if (dataLength <= 10) return index === Math.floor(dataLength / 2) ? value : '';

      const midIndex = Math.floor(dataLength / 2);
      const quarter1 = Math.floor(dataLength / 4);
      const quarter3 = Math.floor((dataLength * 3) / 4);
      return index === quarter1 || index === quarter3 || index === midIndex ? value : '';
    }
  };

  return newOption;
};

const initChart = async () => {
  if (!chartRef.value) return;
  try {
    const pie = await chartRef.value.init(echarts);
    pie.setOption(getProcessedOption());
  } catch (error) {
    console.error('压力图表初始化失败', error);
  }
};
</script>

<template>
  <view class="mt-30 mb-30 r-50 bg-white p-10">
    <view class="p-20 r-50" style="background-color: #f5fdfb">
      <view class="ta-c">
        <text class="fs-72">{{ stressValue }}</text>
        <text v-if="!hasTrustedStress" class="fs-28">{{ t('暂无有效压力记录') }}</text>
      </view>
      <view class="ta-c fs-28">{{ t('压力值') }}<slot></slot></view>
      <view class="flex ai-center jc-center">
        <l-echart ref="chartRef" @finished="initChart" style="width: 100%; height: 424rpx; margin: 0"></l-echart>
      </view>
      <view class="pl-65 pr-65 mt-50">
        <view class="flex jc-between">
          <text class="t-979797 fs-28">{{ t('最新 HRV') }}</text>
          <text class="t-979797 fs-28">{{ t('当日平均 HRV') }}</text>
        </view>
        <view class="flex jc-between mt-20">
          <view>
            <text class="fs-48">{{ latestHrvValue }}</text>
            <text class="t-979797 fs-24">{{ t('毫秒') }}</text>
          </view>
          <view>
            <text class="fs-48">{{ dailyAvgHrvValue }}</text>
            <text class="t-979797 fs-24">{{ t('毫秒') }}</text>
          </view>
        </view>
      </view>
    </view>
  </view>
</template>

<style></style>
