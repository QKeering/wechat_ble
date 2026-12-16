<script setup lang="ts">
import '@/pagesA/healths/i18n/pack';
import { useI18n } from '@/i18n';
import { computed, ref, watch } from 'vue';
import { useAppearancePage } from '@/appearance/useAppearance';
import { useDisplayPreferences } from '@/appearance/displayPreferences';
const { t } = useI18n();
const {isV13}=useAppearancePage();
const {displayStyle}=useDisplayPreferences();
const completedAt=ref(''),saveState=ref('unconfirmed');
import { onLoad } from '@dcloudio/uni-app';
import { useUserStore } from '@/stores/user';
import { useRingStore } from '@/stores';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { hasQKeerL19SeDevice } from '@/utils/deviceCapabilities';

const userStore = useUserStore();
const ringStore = useRingStore();
const isCurrentRwRing = () =>
  [userStore.deviceInfo, ringStore.deviceInfo, ringStore.boundDevice].some(
    (device) => device && resolveRingProtocol(device as any) === 'rw'
  );
const isCurrentTemperatureUnsupported = () =>
  isCurrentRwRing() || hasQKeerL19SeDevice([userStore.deviceInfo, ringStore.deviceInfo, ringStore.boundDevice]);

type MetricKey = 'heartRate' | 'spo2' | 'temperature' | 'heartRateVariability';

const metrics = ref<Record<MetricKey, string>>({
  heartRate: '',
  spo2: '',
  temperature: '',
  heartRateVariability: ''
});

const metricCards = computed(() => {
  const cards = [
  {
    key: 'heartRate',
    label: '心率',
    value: metrics.value.heartRate || '-',
    unit: metrics.value.heartRate ? 'bpm' : ''
  },
  {
    key: 'heartRateVariability',
    label: 'HRV',
    value: metrics.value.heartRateVariability || '-',
    unit: metrics.value.heartRateVariability ? 'ms' : ''
  },
  {
    key: 'spo2',
    label: '血氧',
    value: metrics.value.spo2 || '-',
    unit: metrics.value.spo2 ? '%' : ''
  },
  {
    key: 'temperature',
    label: '皮肤温度',
    value: metrics.value.temperature || '-',
    unit: metrics.value.temperature ? '°C' : ''
  }
  ];
  return isCurrentTemperatureUnsupported() ? cards.filter((card) => card.key !== 'temperature') : cards;
});

const hasValidResult = computed(() => metricCards.value.some(item=>item.value!=='-'));
const completeResult = computed(()=>metricCards.value.every(item=>item.value!=='-'));
const resultLabel=computed(()=>!hasValidResult.value?t('本次未获得有效结果'):completeResult.value?t('本轮支持项目已返回结果'):t('本次获得部分结果'));
watch(()=>[userStore.token,userStore.userInfo?.id],()=>{metrics.value={heartRate:'',spo2:'',temperature:'',heartRateVariability:''};completedAt.value='';saveState.value='unconfirmed';},{flush:'sync'});

const normalizeMetric = (value: unknown) => {
  if ((typeof value!=='string'&&typeof value!=='number') || value === '') return '';
  const numeric = Number(value);
  if (Number.isFinite(numeric) && numeric > 0) return `${numeric}`;
  if (typeof value === 'string') {
    const matched = value.trim().match(/^(\d+(?:\.\d+)?)(?:\s*(?:bpm|ms|%|°C|℃|次\/分|毫秒))?$/i);
    if (matched) {
      const parsed = Number(matched[1]);
      if (Number.isFinite(parsed) && parsed > 0) return `${parsed}`;
    }
  }
  return '';
};

const getOptionMetric = (options: Record<string, unknown>, aliases: string[]) => {
  for (const alias of aliases) {
    const value = normalizeMetric(options[alias]);
    if (value) return value;
  }
  return '';
};

const retryMeasurement=()=>uni.redirectTo({url:'/pagesA/healths/deviceData'});
const leftClick = () => {
  uni.switchTab({
    url: '/pages/health/health'
  });
};

onLoad((options = {}) => {
  const reportOptions = options as Record<string, unknown>;
  const time=typeof reportOptions.completedAt==='string'?reportOptions.completedAt:'';
  completedAt.value=/^\d{4}-\d{2}-\d{2}T/.test(time)&&Number.isFinite(Date.parse(time))?new Date(time).toLocaleString():'';
  saveState.value=reportOptions.saveState==='submitted'?'submitted':'unconfirmed';
  metrics.value = {
    heartRate: getOptionMetric(reportOptions, ['heartRate', 'heart_rate', 'heartRateValue', 'hr', 'HR']),
    spo2: getOptionMetric(reportOptions, [
      'spo2',
      'SpO2',
      'SPO2',
      'bloodOxygen',
      'blood_oxygen',
      'bloodOxygenSaturation',
      'oxygen',
      'oxygenSaturation'
    ]),
    temperature: isCurrentTemperatureUnsupported()
      ? ''
      : getOptionMetric(reportOptions, ['temperature', 'temp', 'bodyTemperature', 'body_temperature', 'bodyTemp', 'skinTemperature']),
    heartRateVariability: getOptionMetric(reportOptions, ['heartRateVariability', 'heart_rate_variability', 'hrv', 'HRV'])
  };
});
</script>

<template>
  <view class="report-page" :class="{'v2-result':isV13}" :style="isV13?displayStyle:{}">
    <uv-navbar
      placeholder
      leftIcon="arrow-left"
      :title="isV13?t('本次测量结果'):t('本次记录')"
      :bgColor="isV13?'transparent':'#f1f3f6'"
      @leftClick="leftClick"
    ></uv-navbar>

    <view class="hero">
      <text class="hero-eyebrow">{{ t('智能戒指') }}</text>
      <text class="hero-title">{{isV13?t('先看本次实际返回的记录。'):t('本次戒指记录')}}</text>
      <text class="hero-desc">{{ resultLabel }}</text>
    </view>

    <view v-if="isV13" class="result-context"><text v-if="completedAt">{{ t('完成时间：{time}',{time:completedAt}) }}</text><text>{{ t('提交状态：{status}',{status:saveState==='submitted'?t('本次提交成功'):t('尚未确认提交成功')}) }}</text><text>{{ t('只显示本次带入的结果，未返回项目保留为空；不从历史记录补齐。') }}</text></view>
    <view class="metric-grid">
      <view v-for="item in metricCards" :key="item.key" class="metric-card">
        <text class="metric-label">{{ t(item.label) }}</text>
        <view class="metric-value-row">
          <text class="metric-value">{{ isV13&&item.value==='-'?t('本次未返回'):item.value }}</text>
          <text v-if="item.unit" class="metric-unit">{{ item.unit }}</text>
        </view>
      </view>
    </view>

    <view v-if="isV13" class="result-actions"><button @tap="leftClick">{{ t('查看身体记录') }}</button><button @tap="retryMeasurement">{{ t('重新测量') }}</button></view>
    <view class="tip-card">
      <text class="tip-title">{{ t('说明') }}</text>
      <text class="tip-text">{{ t('戒指记录受佩戴方式和活动影响，仅供日常参考，不能用于诊断、治疗或医疗监护。使用本 App 时，尤其在作出任何医疗决定前，请咨询医生。') }}</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.report-page {
  min-height: 100vh;
  box-sizing: border-box;
  padding: 30rpx;
  background: #f1f3f6;
}

.hero {
  display: flex;
  flex-direction: column;
  gap: 14rpx;
  padding: 42rpx 36rpx;
  border-radius: 32rpx;
  background: linear-gradient(135deg, #2e70fc, #6b8eff);
  color: #fff;
}

.hero-eyebrow {
  font-size: 24rpx;
  opacity: 0.82;
}

.hero-title {
  font-size: 48rpx;
  font-weight: 700;
}

.hero-desc {
  font-size: 28rpx;
  opacity: 0.9;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20rpx;
  margin-top: 28rpx;
}

.metric-card {
  min-height: 156rpx;
  box-sizing: border-box;
  padding: 28rpx;
  border-radius: 24rpx;
  background: #fff;
}

.metric-label {
  display: block;
  color: #8b95a5;
  font-size: 26rpx;
}

.metric-value-row {
  display: flex;
  align-items: baseline;
  gap: 10rpx;
  margin-top: 22rpx;
}

.metric-value {
  color: #111827;
  font-size: 44rpx;
  font-weight: 700;
  line-height: 1.1;
}

.metric-unit {
  color: #6b7280;
  font-size: 24rpx;
}

.tip-card {
  display: flex;
  flex-direction: column;
  gap: 12rpx;
  margin-top: 28rpx;
  padding: 30rpx;
  border-radius: 24rpx;
  background: #fff;
}

.tip-title {
  color: #111827;
  font-size: 30rpx;
  font-weight: 700;
}

.tip-text {
  color: #6b7280;
  font-size: 26rpx;
  line-height: 1.6;
}
</style>

<style scoped>
.v2-result{background:linear-gradient(160deg,#e0edf4,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348;padding:30rpx 46rpx}
.v2-result .hero{background:transparent;color:#163348;padding:32rpx 0;box-shadow:none;border-radius:0}.v2-result .hero-title{font-size:var(--v2-heading-size,42rpx);font-weight:400;line-height:1.65}.v2-result .hero-eyebrow,.v2-result .hero-desc{font-size:var(--v2-caption-size,27rpx);line-height:1.8;opacity:1;color:#526b7c}
.v2-result .metric-grid{display:block;margin-top:20rpx}.v2-result .metric-card{background:transparent;border-radius:0;box-shadow:none;padding:28rpx 0;border-bottom:1rpx solid #d6e2e9}.v2-result .metric-value{font-size:var(--v2-heading-size,40rpx);color:#225b83;line-height:1.6;overflow-wrap:anywhere}.v2-result .metric-label{font-size:var(--v2-body-size,30rpx);color:#163348}.v2-result .metric-unit{font-size:var(--v2-caption-size,25rpx);color:#526b7c}
.result-context text{display:block;font-size:var(--v2-caption-size,26rpx);color:#526b7c;line-height:1.8;margin:16rpx 0}.result-actions button{background:#d5e7f3;color:#225b83;font-size:var(--v2-body-size,30rpx);min-height:44px;line-height:1.7;padding:24rpx;border-radius:24rpx;margin:24rpx 0}.result-actions button::after{border:0}.v2-result .tip-card{background:transparent;padding:24rpx 0}.v2-result .tip-title{font-size:var(--v2-body-size,30rpx)}.v2-result .tip-text{font-size:var(--v2-caption-size,26rpx);line-height:1.8;color:#526b7c}
.v2-result .metric-value,.v2-result .tip-title{font-weight:400}.v2-result .metric-value-row{flex-wrap:wrap}.v2-result .result-actions button{height:auto;white-space:normal}.v2-result .result-actions button+button{background:transparent;text-align:left;padding-left:0}
</style>
