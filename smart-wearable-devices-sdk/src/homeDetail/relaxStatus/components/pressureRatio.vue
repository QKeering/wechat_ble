<script setup lang="ts">
// @ts-nocheck
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import { computed, ref, watch } from 'vue';
import echarts from '@/utils/echarts';
import { pressureOption } from '@/homeDetail/relaxStatus/echartOptions';
import type { Point, stressProportion } from '@/types/api/homeDetail';
import { cloneDeep } from 'lodash-es';
import { resolveStressSourceMode } from '@/utils/stressSource';

const { t } = useI18n();

const props = defineProps({
  stressProportion: {
    type: Object as () => stressProportion,
    default: () => ({})
  }
});

watch(
  () => props.stressProportion,
  async (newVal, oldVal) => {
    if (newVal !== oldVal) {
      await initChart();
    }
  },
  { deep: true }
);

const chartRef = ref<any>(null);

const formatMinutesToTime = (minutes: number): string => {
  if (isNaN(minutes) || minutes < 0) {
    return t('{hours}小时{minutes}分钟', { hours: 0, minutes: '00' });
  }
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  return t('{hours}小时{minutes}分钟', { hours, minutes: remainingMinutes.toString().padStart(2, '0') });
};

const hasTrustedProportion = computed(() => {
  const source = props.stressProportion || {};
  const durations = Array.isArray(source.stressDuration) ? source.stressDuration : [];
  const percents = Array.isArray(source.stressProportionChart) ? source.stressProportionChart : [];
  const hasValue = [...durations, ...percents].some((item: Point) => Number(item?.value) > 0);
  return resolveStressSourceMode([source as any], hasValue) === 'real';
});

const getSecoundOption = () => {
  const newOption = cloneDeep(pressureOption);
  if (!hasTrustedProportion.value || !props.stressProportion?.stressDuration) {
    if (newOption.series && newOption.series[0]) newOption.series[0].data = [];
    if (newOption.legend) newOption.legend.data = [];
    return newOption;
  }

  const { stressDuration, stressProportionChart } = props.stressProportion;

  const updateLegendConfig = (dataArray: Point[] = []) => {
    if (!dataArray || dataArray.length === 0) return;

    const timeMap: Record<string, string> = {};
    dataArray.forEach((item) => {
      if (item.time && item.value !== undefined) {
        timeMap[item.time] = formatMinutesToTime(Number(item.value));
      }
    });

    const percentMap: Record<string, string> = {};
    (stressProportionChart || []).forEach((item) => {
      if (item.time && item.value !== undefined) {
        percentMap[item.time] = `${item.value}%`;
      }
    });

    if (newOption.legend) {
      newOption.legend.data = dataArray.map((item) => ({
        name: item.time || '',
        icon: 'circle'
      }));
      newOption.legend.top = dataArray.length === 5 ? '10%' : dataArray.length > 5 ? '0%' : '20%';
      newOption.legend.formatter = function (name: string) {
        const time = timeMap[name] || t('{hours}小时{minutes}分钟', { hours: 0, minutes: '00' });
        const percent = percentMap[name] || '0%';
        return `{nameStyle|${t(name)}}{space|    }{percentStyle|${percent}}{space|    }{timeStyle|${time}}`;
      };
    }
  };

  if (stressDuration && stressDuration.length > 0) {
    const pieData = stressDuration.map((item) => ({
      name: item.time || '',
      value: item.value || 0,
      itemStyle: {
        color: colorMap[item.time as keyof typeof colorMap] || '#e6e5fc',
        borderWidth: 1,
        borderColor: '#ffffff'
      }
    }));

    if (newOption.series && newOption.series[0]) {
      newOption.series[0].data = pieData;
    }

    updateLegendConfig(stressProportionChart);
  }

  return newOption;
};

const initChart = async () => {
  if (!chartRef.value) return;
  try {
    const pie = await chartRef.value.init(echarts);
    pie.setOption(getSecoundOption());
  } catch (error) {
    console.error('压力比例图表初始化失败', error);
  }
};
</script>

<template>
  <view class="bg-white r-50 mb-30 p-30">
    <view>
      <view class="score-title fs-36">{{ t('压力比例') }}</view>
    </view>
    <view v-if="hasTrustedProportion" class="flex ai-center jc-center">
      <l-echart ref="chartRef" @finished="initChart" style="width: 100%; height: 320rpx; margin: 0"></l-echart>
    </view>
    <view v-else class="ta-c p-30 fs-28 t-979797">{{ t('暂无压力比例记录') }}</view>
  </view>
</template>

<style></style>
