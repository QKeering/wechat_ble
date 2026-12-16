<script setup lang="ts">
import { useDisplayPreferences } from './displayPreferences';
import { useI18n } from '@/i18n';
const { displayStyle,motionClass}=useDisplayPreferences();
const { t } = useI18n();
import { computed, onMounted, ref } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import V13Header from './V13Header.vue';
import V13SleepReview from './V13SleepReview.vue';
import MetabolicEntry from '@/components/MetabolicEntry.vue';
import { localDate, useBodyRecords } from './useBodyRecords';
import { validDiaryDate } from './diaryDate';
import { durationText, durationParts, optionalNumber, dailySleepMinutes, invalidDailySleepMinutes } from './preferences';
import { isSuspiciousRwSleepRecord } from '@/utils/sleepDataQuality';
import { useUserStore } from '@/stores/user';
import { useRingStore } from '@/stores';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { hasMeasuredHrv } from '@/homeDetail/vitalSignsHeartDetail/metricFallback';

const props=defineProps<{initialDate?:string;returnToFeedback?:()=>void;recordContext?:boolean}>();
let entryDateApplied=false;
const emit = defineEmits<{ (event: 'report'): void; (event: 'measure'): void }>();
const { date, sleep, vital, activity, goal, loading, error, failed, load } = useBodyRecords(props.initialDate&&validDiaryDate(props.initialDate,localDate())?props.initialDate:undefined);
const showSignals = ref(false),showOtherRecords=ref(false);
const mode = ref<'records' | 'trends'>('records');
const trendsVisited = ref(false);
const review = ref<any>(null);
const showTrends = () => { trendsVisited.value = true; mode.value = 'trends'; };
const consumeReviewRequest = () => {
  const requested = String(uni.getStorageSync('qkeer:v13-review-date') || '');
  if (!requested) return;
  uni.removeStorageSync('qkeer:v13-review-date');
  if (!validDiaryDate(requested,localDate())) return;
  date.value = requested;
  showTrends();
};
function consumeBodyDate(){const value=String(uni.getStorageSync('qkeer:v2-body-date')||'');if(!value)return false;if(!validDiaryDate(value,localDate())){uni.removeStorageSync('qkeer:v2-body-date');return false;}uni.removeStorageSync('qkeer:v13-review-date');uni.removeStorageSync('qkeer:v2-body-date');date.value=value;mode.value='records';return true;}
const handoffError=ref('');
function consumePendingDate(){handoffError.value='';if(props.initialDate){if(!entryDateApplied){if(!validDiaryDate(props.initialDate,localDate())){handoffError.value=t('记录日期待核对，请返回原反馈');return;}date.value=props.initialDate;mode.value='records';entryDateApplied=true;}return;}try{if(!consumeBodyDate())consumeReviewRequest();}catch{handoffError.value=t('日期未能恢复，请重试；当前日期保持不变');}}
onMounted(consumePendingDate);
onShow(consumePendingDate);
const ring = useRingStore(),user=useUserStore();
const showWomenHealth=computed(()=>!!user.token&&(user.userInfo?.sex===1||user.userInfo?.sex==='1'));
const login=()=>uni.navigateTo({url:'/pages/login/login'});
onMounted(load);
const dayLabel = computed(() => t('{month}月{day}日', { month: Number(date.value.slice(5, 7)), day: Number(date.value.slice(8, 10)) }));
const sleepNeedsReview = computed(() => {
 if(invalidDailySleepMinutes(sleep.value.sleepDuration))return true;
 const minutes=dailySleepMinutes(sleep.value.sleepDuration),device=ring.boundDevice||ring.deviceInfo;
 return !!minutes&&isSuspiciousRwSleepRecord({protocol:device?resolveRingProtocol(device as any):'',durationMinutes:minutes,awakeCount:sleep.value.awakeCount});
});
const sleepMinutes=computed(()=>sleepNeedsReview.value?null:dailySleepMinutes(sleep.value.sleepDuration));
const sleepParts=computed(()=>durationParts(sleepMinutes.value));

const measurements = computed(() => [
  { label: t('当日心率'), value: positive(vital.value.heartRateAvg ?? vital.value.heartRate), unit: '次/分' },
  { label: t('当日HRV'), value: hasMeasuredHrv(vital.value.hrvDisplay) ? positive(vital.value.hrvAvg ?? vital.value.hrv) : null, unit: t('毫秒') },
  { label: t('血氧'), value: positive(vital.value.spo2Avg ?? vital.value.spo2), unit: '%' },
  { label: t('皮肤温度'), value: positive(vital.value.temperatureAvg), unit: '°C' }
]);
function positive(value: unknown) { const n = optionalNumber(value); return n && n > 0 ? n : null; }
const activitySteps=computed(()=>{const value=optionalNumber(activity.value.step);return value!=null&&Number.isSafeInteger(value)?value:null;});
const activityMinutes=computed(()=>{const value=optionalNumber(activity.value.motionTime);return value!=null&&value<=1440?value:null;});
const noRecords=computed(()=>!loading.value&&!error.value&&!failed.value.sleep&&!failed.value.vital&&!failed.value.activity&&!sleepNeedsReview.value&&sleepMinutes.value==null&&measurements.value.every(item=>item.value==null)&&activitySteps.value==null&&activityMinutes.value==null);
const definitions=()=>uni.navigateTo({url:`/pagesA/mines/metricDefinitions?date=${date.value}&metric=heart`});
const openWomen=()=>showWomenHealth.value&&uni.navigateTo({url:'/pagesA/mines/v2Center?section=womenOverview'});
const openReports=()=>uni.navigateTo({url:'/pagesA/mines/v2Center?section=reports'});
const openFeelings=()=>uni.navigateTo({url:`/pagesA/mines/v2Center?section=feelings&date=${encodeURIComponent(date.value)}`});
const detail = (path: string, selectedDate = date.value) => {if(!validDiaryDate(selectedDate,localDate()))return;uni.navigateTo({ url: `${path}${path.includes('?')?'&':'?'}selectedDate=${encodeURIComponent(selectedDate)}&selectedDayIndex=3` });};
function selectRecordDate(value:unknown){if(!validDiaryDate(value,localDate()))return;date.value=value;void load();}
const openCalendar = () => {uni.navigateTo({url:`/pagesA/mines/historyDate?date=${date.value}`,events:{selectedDate:(event:{date:string})=>{selectRecordDate(event?.date);}}});};
defineExpose({ refresh: () => mode.value === 'trends' ? review.value?.refresh() : load(), openCalendar });
</script>

<template>
  <view :style="displayStyle" :class="motionClass" class="v13-page">
    <V13Header :title="mode==='trends'?t('睡眠回顾'):t('身体')" :back="!!returnToFeedback" :back-action="returnToFeedback" />
    <view class="v13-content">
      <view class="v13-body__date" role="button" @tap="openCalendar"><text>{{ dayLabel }} · {{ t('身体记录') }}</text><uv-icon name="calendar" size="18" color="#526b7c" /></view>
      <view class="v13-body__tabs"><button :class="{ selected: mode === 'records' }" @tap="mode = 'records'">{{ t('记录') }}</button><button :class="{ selected: mode === 'trends' }" @tap="showTrends">{{ t('趋势') }}</button></view>
      <view v-if="handoffError" role="alert"><text class="v13-copy">{{handoffError}}</text><button class="v13-body__error" @tap="consumePendingDate">{{ t('重新恢复日期') }}</button></view>
      <V13SleepReview v-if="trendsVisited" v-show="mode === 'trends'" id="v13-review" ref="review" :date="date" @select="day => detail('/homeDetail/sleepPage/sleepPage', day)" />
      <view v-show="mode === 'records'">
      <text class="v13-heading">{{ t('按自己的节奏，') }}<br/>{{ t('看见身体的变化。') }}</text>
      <view v-if="!user.token"><text class="v13-copy">{{ t('登录后查看当前账号记录；尚未读取不代表没有记录。') }}</text><button @tap="login">{{ t('登录并核对记录') }}</button></view><text v-if="error&&user.token" class="v13-body__error" role="button" @tap="load">{{ error }}</text>
      <view v-if="loading" class="v13-body__loading" :aria-label="t('正在加载记录')"><view /><view /></view>
      <template v-else-if="user.token">
        <button v-if="noRecords" class="v13-row" @tap="detail('/pagesA/mines/v2Center?section=noRecords')">{{ t('没有新记录，也可以从自己开始') }} ›</button>
        <view class="v13-body__sleep" role="button" @tap="detail('/homeDetail/sleepPage/sleepPage')">
          <view class="v13-body__section-line"><text>{{date===localDate()?t('昨晚睡眠时长'):t('本晚睡眠时长')}}</text></view>
          <view v-if="sleepMinutes" class="v13-body__sleep-value"><view class="v13-body__duration-part"><text>{{ sleepParts?.hours }}</text><text class="v13-body__sleep-unit">{{ t('小时') }}</text></view><view class="v13-body__duration-part"><text>{{ sleepParts?.minutes }}</text><text class="v13-body__sleep-unit">{{ t('分') }}</text></view></view>
          <text v-else class="v13-body__sleep-value v13-body__sleep-value--empty">{{ sleep.syncStatus==='syncing' ? t('睡眠数据同步中') : failed.sleep ? t('睡眠记录暂未读取') : sleepNeedsReview ? t('记录待核对') : t('暂无睡眠记录') }}</text>
          <text v-if="sleepNeedsReview" class="v13-copy">{{ t('已有记录需要进一步核对，暂不作为可用睡眠时长。') }}</text><text v-if="failed.sleep && sleepMinutes" class="v13-copy">{{ t('刷新失败，显示本次日期已加载的睡眠记录') }}</text>
          <text class="v13-copy">{{ goal ? t('睡眠目标 {duration}', { duration: durationText(goal) }) : failed.goal ? t('睡眠目标暂未加载，可重试') : t('尚未设置睡眠目标') }}</text>
          <text v-if="failed.goal && goal" class="v13-copy">{{ t('目标读取失败，保留已加载目标') }}</text>
          <text class="v13-body__link">{{ t('查看所选日期的完整睡眠记录') }}</text>
        </view>
        <view class="v13-row" role="button" @tap="detail('/homeDetail/exercise/exercise')"><view><text>{{ date === localDate() ? t('今天的活动') : t('当天的活动') }}</text><text class="v13-row__caption">{{ activitySteps == null ? (failed.activity ? t('活动记录暂未加载') : t('暂无活动记录')) : t('{steps}步', { steps: activitySteps }) }}{{ activityMinutes == null ? '' : ` · ${t('活动 {minutes} 分钟', { minutes: activityMinutes })}` }}</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
        <text v-if="failed.activity" class="v13-copy">{{ activitySteps == null ? t('活动记录暂未加载，请重试') : t('活动刷新失败，显示本次日期已加载记录') }}</text>
        <view v-if="showWomenHealth" class="v13-row" role="button" @tap="openWomen"><view><text>{{ t('女性健康') }}</text><text class="v13-row__caption">{{ t('自主记录阶段、关注与感受') }}</text></view><uv-icon name="arrow-right" color="#225b83" size="15" /></view><view class="v13-row" role="button" @tap="openFeelings"><view><text>{{ t('身体日记') }}</text><text class="v13-row__caption">{{ t('留下自己的感受，和身体记录一起看') }}</text></view><uv-icon name="arrow-right" color="#225b83" size="15" /></view><view class="v13-row" role="button" @tap="openReports"><view><text>{{ t('检测记录') }}</text><text class="v13-row__caption">{{ t('查看已有评估与报告来源') }}</text></view><uv-icon name="arrow-right" color="#225b83" size="15" /></view><view v-if="!recordContext" class="v13-row" role="button" @tap="emit('measure')"><view><text>{{ t('测量') }}</text><text class="v13-row__caption">{{ t('连接戒指，选择项目开始测量') }}</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
        <MetabolicEntry v-if="!recordContext" /><button class="v13-body__other" :aria-expanded="showOtherRecords" @tap="showOtherRecords=!showOtherRecords">{{showOtherRecords?t('收起扩展记录'):t('更多记录与指标')}} {{showOtherRecords?'⌃':'⌄'}}</button><view v-if="showOtherRecords"><view class="v13-row" @tap="showSignals = !showSignals"><text>{{ t('生命体征') }}</text><text>{{ showSignals ? t('收起') : t('查看当日指标') }} ›</text></view>
        <view v-if="showSignals" class="v13-body__metrics">
          <view v-for="item in measurements" :key="item.label" class="v13-body__metric" role="button" @tap="detail('/homeDetail/vitalSigns/vitalSigns')">
            <text class="v13-copy">{{ item.label }}</text>
            <view class="v13-body__metric-value">{{ item.value ?? '—' }}<text v-if="item.value != null">{{ item.unit }}</text></view>
            <text class="v13-body__metric-caption">{{ failed.vital ? (item.value == null ? t('暂未加载，请重试') : t('已加载记录，刷新失败')) : item.value == null ? t('暂无有效记录') : t('来自当日同步记录') }}</text>
          </view>
        </view>
        <view v-if="showSignals" class="v13-row" role="button" @tap="definitions"><text>{{ t('指标定义与口径') }}</text><text>{{ t('查看') }} ›</text></view><view class="v13-row" role="button" @tap="detail('/homeDetail/relaxStatus/relaxStatus')"><view><text>{{ t('压力与放松') }}</text><text class="v13-row__caption">{{ t('看看一天里的状态变化') }}</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
        <view v-if="!recordContext" class="v13-row" role="button" @tap="emit('report')"><view><text>{{ t('生活习惯报告') }}</text><text class="v13-row__caption">{{ t('了解近期的生活节奏') }}</text></view><uv-icon name="arrow-right" color="#102640" size="15" /></view>
        </view>
      </template>
      <text class="v13-copy v13-body__note">{{ t('缺失的指标保留为空。记录帮助了解自身状态，不用于医疗诊断。') }}</text>
      </view>
    </view>
  </view>
</template>

<style scoped>.v13-body__date{display: flex;justify-content: space-between;align-items: center;min-height: 44px;color: #526b7c;margin-bottom: 32rpx}.v13-body__tabs{display: flex;margin-bottom: 30rpx}.v13-body__tabs button{min-height: 44px;margin: 0;padding: 0;background: transparent;color: #526b7c;border-radius: 0}.v13-body__tabs button::after{border: 0}.v13-body__tabs .selected{border-bottom: 3rpx solid #225b83}.v13-body__section-line{display: flex;justify-content: space-between}.v13-body__sleep-value{font-family: inherit}.v13-body__sleep-unit{font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif;margin: 0 6rpx}.v13-body__sleep-value--empty{font-family: inherit}.v13-body__link{display: block;margin-top: 26rpx}.v13-body__metrics{grid-template-columns: 1fr 1fr;gap: 36rpx 28rpx}.v13-body__metric-value{font-family: inherit}.v13-body__metric-value text{font-family: 'PingFang SC', 'Microsoft YaHei', sans-serif;margin-left: 6rpx}.v13-body__metric-caption{display: block;color: #526b7c;margin-top: 14rpx}.v13-body__note{margin-top: 40rpx;font-size: 23rpx}.v13-body__error{display: block;color: #225b83;padding: 24rpx 0}.v13-body__loading{padding-top: 50rpx}.v13-body__loading view{height: 240rpx;border-radius: 24rpx;background: #eaf0f5;margin-bottom: 30rpx}
</style>

<style scoped>.v13-page{background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}.v13-body__sleep{background:transparent;padding:18rpx 0 32rpx;border-radius:0;margin-top:32rpx;border-bottom:1rpx solid #dce5eb}.v13-body__sleep-value{margin-top:26rpx}.v13-body__metrics{display:block;padding:0}.v13-body__metric{padding:24rpx 0;border-bottom:1rpx solid #dce5eb}.v13-body__metric-value{margin-top:8rpx}.v13-body__link{color:#225b83}.v13-body__tabs .selected{color:#225b83;border-bottom-color:#6e95aa}</style>

<style scoped>.v13-content>.v13-heading,.v13-content>view>.v13-heading{font-weight:400}.v13-body__sleep-value{color:#163348;display:flex;align-items:baseline;flex-wrap:wrap;gap:0 8rpx;line-height:1.5}.v13-body__section-line{font-size:var(--v2-caption-size,26rpx);line-height:1.8;color:#526b7c}.v13-body__sleep-unit{font-size:var(--v2-caption-size,26rpx);color:#526b7c}.v13-body__other{display:block;width:100%;text-align:left;background:transparent;border-radius:0;font-size:var(--v2-body-size,32rpx);line-height:1.8;color:#225b83;margin:24rpx 0;padding:20rpx 0;min-height:44px}.v13-body__other::after{border:0}.v13-body__date-value{display:flex;align-items:center;gap:20rpx;color:#526b7c}</style>

<style scoped>.v13-body__date{flex-wrap:wrap;gap:12rpx;font-size:var(--v2-caption-size,26rpx)}.v13-body__tabs{flex-wrap:wrap;gap:16rpx 30rpx}.v13-body__tabs button{font-size:var(--v2-body-size,32rpx);line-height:1.7;white-space:normal}.v13-body__section-line{flex-wrap:wrap;gap:8rpx 20rpx}.v13-body__sleep-value{font-size:calc(110rpx * var(--v2-text-scale,1))}.v13-body__duration-part{display:inline-flex;align-items:baseline;white-space:nowrap}.v13-body__sleep-value--empty{font-size:var(--v2-heading-size,44rpx)}.v13-body__metric-value{font-size:calc(44rpx * var(--v2-text-scale,1));overflow-wrap:anywhere}.v13-body__metric-value text,.v13-body__metric-caption{font-size:var(--v2-caption-size,26rpx);line-height:1.8}.v13-body__link,.v13-body__error{font-size:var(--v2-body-size,32rpx);line-height:1.8}
</style>
