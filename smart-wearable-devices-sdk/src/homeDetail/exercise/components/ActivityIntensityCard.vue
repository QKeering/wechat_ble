<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import { computed, nextTick, ref, watch } from 'vue';
const { t } = useI18n();
import echarts from '@/utils/echarts';
import { activityTrend, applyTrendAxis } from '../activityTrend';
import { actIntensityOption, activePieOption } from '@/homeDetail/exercise/echartOptions';
import type { motionIntensity, Point } from '@/types/api/homeDetail';
import { cloneDeep } from 'lodash-es';
const props = defineProps({
  currentDate:{type:String,default:''},
  motionIntensityObj: {
    type: Object as () => motionIntensity,
    default: () => ({})
  }
});
watch(
  () => props.motionIntensityObj,
  async (newVal, oldVal) => {
    if (newVal !== oldVal) {
      await nextTick();
      await initActIntensity();
      await initActivePie();
    }
  },
  { deep: true }
);
const actIntensityRef = ref<any>(null);
const activePieRef = ref<any>(null);

const activityIntensityColors = {
  resting: '#A7B0C0',
  low: '#63B995',
  moderate: '#F2B84B',
  high: '#E85D4A'
} as const;

const resolveActivityIntensityColor = (name?: string) => {
  const normalizedName = String(name || '').trim();
  if (['静息', '不活跃', '休息'].includes(normalizedName)) return activityIntensityColors.resting;
  if (normalizedName === '低强度') return activityIntensityColors.low;
  if (['中强度', '中等强度'].includes(normalizedName)) return activityIntensityColors.moderate;
  if (normalizedName === '高强度') return activityIntensityColors.high;
  return activityIntensityColors.resting;
};

// 分钟数转换为小时分钟格式的函数
const formatMinutesToTime = (minutes: number): string => {
  if (isNaN(minutes) || minutes < 0) {
    return t('0小时00分钟');
  }
  // 计算小时和分钟
  const hours = Math.floor(minutes / 60);
  const remainingMinutes = minutes % 60;
  // 格式化输出，确保分钟数为两位数
  return t('{hours}小时{minutes}分钟', { hours, minutes: remainingMinutes.toString().padStart(2, '0') });
};
// 判断数组对象的所有value属性是否等于'0'
const areAllValuesZero = (dataArray: any[] = []): boolean => {
  if (!dataArray || dataArray.length === 0) {
    return false;
  }

  // 检查数组中每个对象的value属性是否都等于'0'
  return dataArray.every((item) => {
    return item.value === '0' || item.value === 0;
  });
};
const getSecoundOption = () => {
  // 测试数据
  const testData = {
    motionRatioChart: [
      { time: '不活跃', value: '60' },
      { time: '低强度', value: '10' },
      { time: '中强度', value: '5' },
      { time: '高强度', value: '20' }
    ],
    motionRatioChart2: [
      { time: '不活跃', value: '0' },
      { time: '低强度', value: '0' },
      { time: '中强度', value: '0' },
      { time: '高强度', value: '0' }
    ]
  };

  // 深拷贝原option
  const newOption = cloneDeep(activePieOption);
  // 根据sleepSegmentObj动态修改配置
  if (props.motionIntensityObj?.motionRatioChart) {
    // 使用props数据或测试数据
    const { motionRatioChart } = props.motionIntensityObj;
    // const { motionRatioChart } = testData; // 测试时使用这行
    // 统一处理图例配置的函数
    const updateLegendConfig = (dataArray: Point[]) => {
      const inactiveDuration = props.motionIntensityObj?.inactiveDuration || 0; //不活跃时间
      const lowIntensity = props.motionIntensityObj?.lowIntensityDuration || 0; //低强度时间
      const mediumIntensity = props.motionIntensityObj?.moderateIntensityDuration || 0; //中强度时间
      const highIntensity = props.motionIntensityObj?.highIntensityDuration || 0; //高强度时间
      // 创建时间映射对象，直接从props获取时间值
      const timeMap: Record<string, string> = {
        不活跃: formatMinutesToTime(inactiveDuration),
        静息: formatMinutesToTime(inactiveDuration),
        休息: formatMinutesToTime(inactiveDuration),
        低强度: formatMinutesToTime(lowIntensity),
        中强度: formatMinutesToTime(mediumIntensity),
        中等强度: formatMinutesToTime(mediumIntensity),
        高强度: formatMinutesToTime(highIntensity)
      };
      // 创建比例映射对象，从图表数据dataArray获取value值并添加百分号
      const percentMap: Record<string, string> = {};
      dataArray.forEach((item) => {
        if (item.time && item.value) {
          percentMap[item.time] = `${item.value}%`; // 添加百分号
        }
      });
      const legendData = dataArray.map((item) => ({
        name: item.time || '',
        icon: 'circle'
      }));

      // 根据数据长度动态调整legend的top值
      let legendTop = '20%';
      if (dataArray.length === 5) {
        legendTop = '10%';
      } else if (dataArray.length > 5) {
        legendTop = '0%';
      }
      // 更新legend配置
      if (newOption.legend) {
        newOption.legend.data = legendData;
        newOption.legend.top = legendTop;
        newOption.legend.formatter = function (name: string) {
          const time = timeMap[name] || t('0小时00分钟');
          const percent = percentMap[name] || '0%'; // 获取比例值，默认为0%
          return `{nameStyle|${t(name)}}{space|    }{percentStyle|${percent}}{space|    }{timeStyle|${time}}`;
        };
      }
    };

    // 如果motionRatioChart为空数组，显示单一颜色的饼图
    if ((motionRatioChart && motionRatioChart.length === 0) || areAllValuesZero(motionRatioChart)) {
      // 使用chartDataSectionList生成单一颜色饼图
      if (newOption.series && newOption.series[0]) {
        newOption.series[0].data = testData.motionRatioChart2.map((item) => ({
          value: item.value || 0,
          itemStyle: {
            color: '#fff4ec',
            borderWidth: 1,
            borderColor: '#fff4ec'
          },
          name: item.time || ''
        }));
      }
      updateLegendConfig(testData.motionRatioChart2);
      return newOption;
    }

    // motionRatioChart有数据时，显示多颜色饼图
    if (motionRatioChart && motionRatioChart.length > 0) {
      // 生成饼图数据
      const pieData = motionRatioChart.map((item) => ({
        name: item.time || '',
        value: item.value || 0,
        itemStyle: {
          color: resolveActivityIntensityColor(item.time),
          borderWidth: 1,
          borderColor: '#ffffff'
        }
      }));

      if (newOption.series && newOption.series[0]) {
        newOption.series[0].data = pieData;
      }

      // 使用chartDataSection更新图例
      updateLegendConfig(motionRatioChart);
    }
  }

  return newOption;
};
const rawMode=computed(()=>(props.motionIntensityObj as any)?.motionValueMode==='device_raw');
const classificationAvailable=computed(()=>(props.motionIntensityObj as any)?.motionClassificationAvailable!==false);
const intensityPoints=computed(()=>activityTrend(props.motionIntensityObj?.motionChart||[],'intensity',rawMode.value?255:100));
const getFirstOption = () => {
  const option=cloneDeep(actIntensityOption);
  option.series[0].data=intensityPoints.value;
  option.series[0].symbol=intensityPoints.value.length===1?'circle':'none';
  option.series[0].symbolSize=6;
  applyTrendAxis(option);
  // Connect existing samples across missing bins; do not invent gap values.
  option.series[0].connectNulls=true;
  option.grid={...option.grid,left:'10%',right:'7%',bottom:'5%',containLabel:false};
  // Native labels remain legible even when the mini-program canvas suppresses text.
  option.xAxis.axisLabel.show=false;
  if(rawMode.value){
    const maximum=Math.max(10,Math.ceil(Math.max(0,...intensityPoints.value.map(p=>p[1]||0))/10)*10);
    option.yAxis={...option.yAxis,min:0,max:maximum,interval:maximum/5,axisLabel:{show:true,fontSize:10,color:'#999'}};
  }else{
    option.yAxis={...option.yAxis,min:0,max:100,interval:100/3,
      axisLabel:{show:true,fontSize:10,color:'#999',formatter:(value:number)=>[t('静息'),t('低'),t('中'),t('高')][Math.round(value*3/100)]||''}};
  }
  return option;
};
let intensityChart: any = null;
const initActIntensity = async () => {
  await nextTick();
  if (!actIntensityRef.value || !intensityPoints.value.length) return;
  try {
    intensityChart = intensityChart || await actIntensityRef.value.init(echarts);
    intensityChart.resize?.();
    intensityChart.setOption(getFirstOption(), false);
  } catch (error) {
    console.error('图表初始化失败:', error);
  }
};
const initActivePie = async () => {
  if (!activePieRef.value || !classificationAvailable.value) return;
  try {
    const pie = await activePieRef.value.init(echarts);
    pie.setOption(getSecoundOption());
  } catch (error) {
    console.error('图表初始化失败:', error);
  }
};
</script>
<template>
  <view class="p-30 bg-white r-50 mb-30">
    <view class="">
      <text class="fs-36">
        {{ t('全天活动趋势') }}
      </text>
      <slot></slot>
    </view>
    <view v-if="currentDate" class="activity-date">{{currentDate}} · {{ t('全天 00:00—24:00') }}</view>
    <view style="font-size:22rpx;color:#8a96a3;margin-top:16rpx">{{intensityPoints.length?(rawMode?t('活动计数，按30分钟采样均值展示'):t('按30分钟内已记录采样的平均强度展示')):t('暂无分时活动记录')}}</view>
    <view v-show="intensityPoints.length" class="flex ai-center jc-center mt-20">
      <l-echart ref="actIntensityRef" @finished="initActIntensity" style="width: 100%; height: 310rpx; margin: 0"></l-echart>
    </view>
    <view v-if="intensityPoints.length" class="activity-time-axis"><text v-for="clock in ['00:00','06:00','12:00','18:00','24:00']" :key="clock">{{clock}}</text></view>
    <view v-if="classificationAvailable" class="flex ai-center jc-center">
      <l-echart ref="activePieRef" @finished="initActivePie" style="width: 100%; height: 320rpx; margin: 0"></l-echart>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.dot {
  width: 16rpx;
  height: 16rpx;
  border-radius: 50%;
  margin-right: 8rpx;
}
.active-dot {
  background-color: #ff6b8b; /* 粉红色 */
}
</style>

<style scoped>
.activity-date{margin-top:16rpx;font-size:23rpx;color:#647487}
.activity-time-axis{position:relative;height:36rpx;margin-left:10%;margin-right:7%;font-size:21rpx;color:#73818e;line-height:36rpx}
.activity-time-axis text{position:absolute;transform:translateX(-50%);white-space:nowrap}
.activity-time-axis text:nth-child(1){left:0}.activity-time-axis text:nth-child(2){left:25%}.activity-time-axis text:nth-child(3){left:50%}.activity-time-axis text:nth-child(4){left:75%}.activity-time-axis text:nth-child(5){left:100%}
</style>
