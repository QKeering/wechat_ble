<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import { ref, computed } from 'vue';
import ProgressBar from '@/components/progressBar.vue';
import { todayOption, lastWeekOption } from '@/homeDetail/relaxStatus/echartOptions';
const { t } = useI18n();
// Round total minutes once so hour/minute fields cannot leak floating decimals.
const wholeMinutes=(value:any)=>Math.max(0,Math.round(Number(value)||0));
const getSleepDurationHours=(value:any)=>String(Math.floor(wholeMinutes(value)/60)).padStart(2,'0');
const getSleepDurationMinutes=(value:any)=>String(wholeMinutes(value)%60).padStart(2,'0');
import echarts from '@/utils/echarts';
const todayRef = ref(null);
const lastWeekRef = ref(null);
import type { sleepSummaryData } from '@/types/api/homeDetail';

const props = defineProps({
  currentDate: {type: [String,Number,Date],default:()=>new Date()},
  sleepSummaryObj: {
    type: Object as () => sleepSummaryData,
    default: () => ({})
  }
});
const currentWeekRange = computed(() => {
  const data=props.sleepSummaryObj as any;
  const end=new Date(data.rangeEndDate?data.rangeEndDate+'T12:00:00':props.currentDate);
  const start=new Date(end);start.setDate(end.getDate()-6);
  const label=(v:Date)=>`${v.getMonth()+1}月${v.getDate()}日`;
  return `${label(start)}-${label(end)}`;
});
const summaryParts=computed(()=>{
  const value=props.sleepSummaryObj as any;
  const duration=(v:any)=>`${getSleepDurationHours(v)}小时${getSleepDurationMinutes(v)}分钟`;
  const parts=[];
  if(value.mainSleepMinutes!=null)parts.push('主睡眠 '+duration(value.mainSleepMinutes));
  if(value.otherLongSleepMinutes>0)parts.push('其他长睡眠 '+duration(value.otherLongSleepMinutes));
  if(value.napMinutes!=null)parts.push('已确认小睡 '+duration(value.napMinutes));
  return parts.join(' · ');
});
const comparison=computed(()=>{
  const previous=props.sleepSummaryObj.lastNightSleepMinutes;
  if(previous==null||String(previous).trim()==='')return '前一日记录不足，暂不比较';
  const difference=wholeMinutes(props.sleepSummaryObj.sleepMinutes)-wholeMinutes(previous);
  if(!difference)return '与前一日当日总睡眠持平';
  return `较前一日当日总睡眠${difference>0?'增加':'减少'}${Math.abs(difference)}分钟`;
});
const sleepPercentage = computed(() => {
  const sleepMinutes = props.sleepSummaryObj.sleepMinutes || 0;
  const totalMinutesIn12Hours = 12 * 60; // 12小时的分钟数
  const totalMinutesIn24Hours = 24 * 60; // 24小时的分钟数

  // 如果睡眠时长超过12小时，则按24小时计算比例
  if (sleepMinutes > totalMinutesIn12Hours) {
    // 超过12小时的部分按24小时计算
    const percentage = (sleepMinutes / totalMinutesIn24Hours) * 100;
    return Math.min(Math.max(percentage, 0), 100);
  } else {
    // 不超过12小时的部分按12小时计算
    const percentage = (sleepMinutes / totalMinutesIn12Hours) * 100;
    return Math.min(Math.max(percentage, 0), 100);
  }
});
const sleepAvgPercentage = computed(() => {
  const sleepMinutes = props.sleepSummaryObj.avgSleepMinutes7d || 0;
  const totalMinutesIn12Hours = 12 * 60; // 12小时的分钟数
  const totalMinutesIn24Hours = 24 * 60; // 24小时的分钟数

  // 如果睡眠时长超过12小时，则按24小时计算比例
  if (sleepMinutes > totalMinutesIn12Hours) {
    // 超过12小时的部分按24小时计算
    const percentage = (sleepMinutes / totalMinutesIn24Hours) * 100;
    return Math.min(Math.max(percentage, 0), 100);
  } else {
    // 不超过12小时的部分按12小时计算
    const percentage = (sleepMinutes / totalMinutesIn12Hours) * 100;
    return Math.min(Math.max(percentage, 0), 100);
  }
});
</script>
<template>
  <view class="bg-white r-50 mb-30 p-30">
    <view class="flex jc-start">
      <view class="fs-36">{{ t('睡眠总结') }}</view>
    </view>
    <view class="fs-28 mt-30">
      {{ comparison }}
    </view>
    <view class="mt-50">
      <text class="fs-28">当日总睡眠</text>
      <text class="fs-48">{{ getSleepDurationHours(sleepSummaryObj.sleepMinutes) }}</text>
      <text class="fs-24">{{ t('小时') }}</text>
      <text class="fs-48">{{ getSleepDurationMinutes(sleepSummaryObj.sleepMinutes) }}</text>
      <text class="fs-24">{{ t('分钟') }}</text>
    </view>
    <view v-if="summaryParts" class="fs-24 mt-20" style="color:#73818e;line-height:1.8">{{summaryParts}}</view>
    <view class="mt-20" style="border-radius: 14rpx; overflow: hidden">
      <uv-line-progress
        :customStyle="{ borderRadius: '20rpx !important' }"
        height="40rpx"
        activeColor="#5f57ec"
        inactiveColor="#ffffff"
        :percentage="sleepPercentage"
        :showText="false"
      ></uv-line-progress>
    </view>
    <view class="mt-40">
      <text class="fs-28">{{ currentWeekRange }}</text>
      <text class="fs-24 ml-20">平均总睡眠</text>
      <text class="fs-48">{{ getSleepDurationHours(sleepSummaryObj.avgSleepMinutes7d) }}</text>
      <text class="fs-24">{{ t('小时') }}</text>
      <text class="fs-48">{{ getSleepDurationMinutes(sleepSummaryObj.avgSleepMinutes7d) }}</text>
      <text class="fs-24">{{ t('分钟') }}</text>
    </view>
    <view class="mt-20">
      <uv-line-progress
        :customStyle="{ borderRadius: '20rpx !important' }"
        height="40rpx"
        activeColor="#dfddfb"
        inactiveColor="#ffffff"
        :percentage="sleepAvgPercentage"
        :showText="false"
      ></uv-line-progress>
    </view>
    <view class="flex jc-between ai-center mt-50">
      <view class="itemBottomBox r-50 flex fd-c jc-center ai-start mr-30 pl-45">
        <view class="flex ai-center">
          <text class="fs-28">主睡眠卧床时长</text>
        </view>
        <view class="">
          <text class="fs-36">{{ getSleepDurationHours(sleepSummaryObj.bedTime) }}</text>
          <text class="fs-24">{{ t('小时') }}</text>
          <text class="fs-36">{{ getSleepDurationMinutes(sleepSummaryObj.bedTime) }}</text>
          <text class="fs-24">{{ t('分钟') }}</text>
        </view>
      </view>
      <view class="itemBottomBox r-50 flex fd-c jc-center ai-start pl-45">
        <view class="flex ai-center">
          <text class="fs-28">{{ t('睡眠效率') }}</text>
        </view>
        <view class="">
          <text class="fs-36">{{ sleepSummaryObj.sleepEfficiency || '00' }}</text>
          <text class="fs-24">%</text>
        </view>
      </view>
    </view>
    <view class="flex jc-between ai-center mt-30">
      <view class="itemBottomBox r-50 flex fd-c jc-center ai-start mr-30 pl-45">
        <view class="flex ai-center">
          <text class="fs-28">{{ t('睡眠心率') }}</text>
        </view>
        <view class="">
          <text class="fs-36">{{ sleepSummaryObj.sleepHeartRate || '00' }}</text>
          <text class="fs-24">{{ t('(次/分钟)') }}</text>
        </view>
      </view>
      <view class="itemBottomBox r-50 flex fd-c jc-center ai-start pl-45">
        <view class="flex ai-center">
          <text class="fs-28">{{ t('睡眠总分') }}</text>
        </view>
        <view class="">
          <text class="fs-36">{{ sleepSummaryObj.sleepScore || '00' }}</text>
          <text class="fs-24">{{ t('分') }}</text>
        </view>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.itemBox {
  width: 160rpx;
  box-sizing: border-box;
  border-radius: 50rpx;
  background: #f7f7f7;
}
.itemBottomBox {
  width: 100%;
  height: 160rpx;
  background: #f7f7f7;
}
.chartBox {
  flex: 1;
}
</style>
