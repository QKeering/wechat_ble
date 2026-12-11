<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import { computed, ref, watch } from 'vue';
const { t } = useI18n();
import echarts from '@/utils/echarts';
import { intervalCalorieTrend, applyTrendAxis } from '../activityTrend';
import { calorieOption } from '@/homeDetail/exercise/echartOptions';
import type { motionCalorie, Point } from '@/types/api/homeDetail';
import { cloneDeep } from 'lodash-es';
import { MOTION_CALORIE_DISPLAY_UNIT, formatMotionCalorieKcal, normalizeMotionCalorieKcal } from '@/utils/motionCalorie';
import { normalizeCalorieGoalKcal } from '@/utils/calorieGoal';
import { useUserStore } from '@/stores/user';
const userStore = useUserStore();
const props = defineProps({
  currentDate:{type:String,default:''},
  motionCalorieObj: {
    type: Object as () => motionCalorie,
    default: () => ({})
  },
  sleepDurationMinutes: {
    type: Number,
    default: 0
  },
  goalInfo: {
    type: Object as () => Record<string, any>,
    default: () => ({})
  }
});
watch(
  () => [props.motionCalorieObj, props.sleepDurationMinutes, props.goalInfo, props.currentDate],
  async (newVal, oldVal) => {
    if (newVal !== oldVal) {
      await initChart();
    }
  },
  { deep: true }
);
const chartRef = ref<any>(null);
let calorieChart: any = null;
const toPositiveNumber = (value: unknown) => {
  if (value == null || value === '') return 0;
  const numeric = Number(String(value).replace(/[^\d.-]/g, ''));
  return Number.isFinite(numeric) && numeric > 0 ? numeric : 0;
};
const targetCalorie = computed(() =>
  normalizeCalorieGoalKcal(
    toPositiveNumber(props.goalInfo?.calorie) ||
      toPositiveNumber(props.goalInfo?.calorieTarget) ||
      props.motionCalorieObj?.targetCalorie
  )
);
const normalizeCalorie = (value: unknown) =>
  normalizeMotionCalorieKcal(value, {
    targetCalorie: targetCalorie.value,
    unit: props.motionCalorieObj?.calorieUnit
  }) || 0;
const calorieUnit = computed(() => MOTION_CALORIE_DISPLAY_UNIT);
const getAgeFromBirthday = (birthday: unknown) => {
  const birthdayText = String(birthday || '').trim();
  if (!birthdayText) return 30;
  const birthDate = new Date(birthdayText.replace(/-/g, '/'));
  if (Number.isNaN(birthDate.getTime())) return 30;
  const today = new Date();
  let age = today.getFullYear() - birthDate.getFullYear();
  const monthDiff = today.getMonth() - birthDate.getMonth();
  if (monthDiff < 0 || (monthDiff === 0 && today.getDate() < birthDate.getDate())) age -= 1;
  return Math.min(100, Math.max(12, age || 30));
};
const estimateDailyBasalCalorie = computed(() => {
  const profile = userStore.userInfo || {};
  const weight = toPositiveNumber(profile.weight) || 60;
  const height = toPositiveNumber(profile.height) || 165;
  const age = getAgeFromBirthday(profile.birthday || profile.birthDay);
  const sex = String(profile.sex ?? profile.gender ?? '').trim();
  const isFemale = sex === '1' || sex.toLowerCase() === 'female';
  const isMale = sex === '0' || sex.toLowerCase() === 'male';
  const adjustment = isFemale ? -161 : isMale ? 5 : -78;
  return Math.max(900, Math.round(10 * weight + 6.25 * height - 5 * age + adjustment));
});
const basalActiveRatio = computed(() => {
  const sleepMinutes = Number(props.sleepDurationMinutes) || 0;
  if (sleepMinutes <= 0) return 1;
  return Math.min(1, Math.max(0, (1440 - Math.min(sleepMinutes, 1440)) / 1440));
});
const rawBasalCalorie = computed(() => normalizeCalorie(props.motionCalorieObj?.basalCalorie));
const dailyBasalCalorie = computed(() => rawBasalCalorie.value > 0 ? rawBasalCalorie.value : estimateDailyBasalCalorie.value);
const motionCalorie = computed(() => normalizeCalorie(props.motionCalorieObj?.motionCalorie));
const basalCalorie = computed(() => dailyBasalCalorie.value * basalActiveRatio.value);
const totalCalorie = computed(() => {
  const rawTotal = normalizeCalorie(props.motionCalorieObj?.totalCalorie);
  if (rawTotal > 0 && rawBasalCalorie.value > 0) {
    return Math.max(0, rawTotal - rawBasalCalorie.value + basalCalorie.value);
  }
  if (motionCalorie.value > 0 || basalCalorie.value > 0) {
    return motionCalorie.value + basalCalorie.value;
  }
  return rawTotal;
});
const totalCalorieText = computed(() => formatMotionCalorieKcal(totalCalorie.value));
const motionCalorieText = computed(() => formatMotionCalorieKcal(motionCalorie.value));
const basalCalorieText = computed(() => formatMotionCalorieKcal(basalCalorie.value));
const hasTotalCalorie = computed(() => totalCalorie.value > 0);
const hasMotionCalorie = computed(() => motionCalorie.value > 0);
const hasBasalCalorie = computed(() => basalCalorie.value > 0);
const getProcessedOption = () => {
  const option=cloneDeep(calorieOption);
  const now=new Date();
  const today=`${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`;
  const cutoff=props.currentDate&&props.currentDate<today?1440:now.getHours()*60+now.getMinutes();
  const samples=(props.motionCalorieObj?.motionCalorieChart||[]).map(item=>({time:item.time,value:normalizeCalorie(item.value)}));
  const points=intervalCalorieTrend(samples,basalCalorie.value,cutoff);
  option.series=[{...option.series[0],name:t('每30分钟热量消耗（含估算）'),data:points}];
  applyTrendAxis(option);
  option.grid={...option.grid,left:'10%',right:'7%',bottom:'5%',containLabel:false};
  option.xAxis.axisLabel.show=false;
  const values=points.map(p=>p[1]||0);
  option.yAxis.max=Math.max(10,Math.ceil(Math.max(0,...values)/10)*10);
  option.yAxis.interval=option.yAxis.max/5;
  option.tooltip={show:true,trigger:'axis',formatter:(items:any[])=>{
    const item=items?.[0],point=item?.data;
    if(!point||point[1]===null)return t('该时段暂无完整采样');
    const label=(minute:number)=>`${String(Math.floor(minute/60)).padStart(2,'0')}:${String(minute%60).padStart(2,'0')}`;
    return `${label(point[0]-15)}—${label(point[0]+15)}\n${t('约 {value} 千卡', { value: point[1] })}`;
  }};
  return option;
};
const initChart = async () => {
  if (!chartRef.value) return;
  try {
    calorieChart = calorieChart || await chartRef.value.init(echarts);
    calorieChart.setOption(getProcessedOption(), false);
  } catch (error) {
    console.error('图表初始化失败:', error);
  }
};
</script>
<template>
  <view class="p-30 bg-white r-50 mb-30">
    <view class="">
      <text class="fs-36">{{ t('全天热量') }}</text>
      <text class="fs-28">({{ calorieUnit }})</text>
      <slot></slot>
    </view>
    <view class="flex jc-center mb-30 mt-30">
      <view class="flex jc-center ai-center">
        <view class="calorie-icon"></view>
        <view>
          <text class="fs-48">{{ hasTotalCalorie ? totalCalorieText : '00' }}</text>
          <text class="fs-28 ml-10 t-979797">/{{ targetCalorie }}{{ calorieUnit }}</text>
        </view>
      </view>
    </view>
    <view class="flex jc-between pl-50 pr-50">
      <view class="fd-c jc-center ai-center">
        <view class="fs-48 ta-c">{{ hasBasalCalorie ? basalCalorieText : '00' }}</view>
        <view class="flex ai-center">
          <view class="dot base-dot"></view>
          <text class="fs-24 t-979797">{{ t('基础代谢') }}</text>
        </view>
      </view>
      <view class="fd-c jc-between ai-center">
        <view class="fs-48 ta-c">{{ hasMotionCalorie ? motionCalorieText : '00' }}</view>
        <view class="flex ai-center">
          <view class="dot active-dot"></view>
          <text class="fs-24 t-979797">{{ t('活动消耗') }}</text>
        </view>
      </view>
    </view>
    <view class="flex ai-center jc-center mt-20">
      <l-echart ref="chartRef" @finished="initChart" style="width: 100%; height: 324rpx; margin: 0"></l-echart>
    </view>
    <view class="calorie-time-axis"><text v-for="clock in ['00:00','06:00','12:00','18:00','24:00']" :key="clock">{{clock}}</text></view>
    <view class="fs-28 ta-c" style="color: #ff5d7c">{{ t('每30分钟消耗，含基础代谢估算。') }}</view>
  </view>
</template>

<style lang="scss" scoped>
.dot {
  width: 16rpx;
  height: 16rpx;
  border-radius: 50%;
  margin-right: 8rpx;
}
.calorie-icon {
  width: 28rpx;
  height: 40rpx;
  margin-right: 12rpx;
  border-radius: 18rpx 18rpx 20rpx 20rpx;
  background: linear-gradient(180deg, #ff8a5b 0%, #ff4d6d 100%);
  transform: rotate(12deg);
}
.base-dot {
  background-color: #ffd5dd; /* 灰色 */
}
.active-dot {
  background-color: #ff6b8b; /* 粉红色 */
}
</style>

<style scoped>
.calorie-time-axis{position:relative;height:44rpx;margin-left:10%;margin-right:7%;font-size:21rpx;color:#73818e;line-height:36rpx}
.calorie-time-axis text{position:absolute;transform:translateX(-50%);white-space:nowrap}
.calorie-time-axis text:nth-child(1){left:0}.calorie-time-axis text:nth-child(2){left:25%}.calorie-time-axis text:nth-child(3){left:50%}.calorie-time-axis text:nth-child(4){left:75%}.calorie-time-axis text:nth-child(5){left:100%}
</style>
