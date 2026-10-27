<script setup lang="ts">
import { computed, ref } from 'vue';
import { onLoad, onShow, onPullDownRefresh } from '@dcloudio/uni-app';
import { useAppearancePage } from '@/appearance/useAppearance';
import { useMetabolicObservation } from '@/composables/useMetabolicObservation';
import { metabolicCards } from '@/utils/metabolicDisplay';
import { useMetabolicActions } from './useMetabolicActions';
const props = defineProps<{ assessmentId?: string }>();
const routeId = ref('');
onLoad(query => { routeId.value = String(query?.assessmentId || ''); });
const { isV13 } = useAppearancePage();
const selectedReportId = computed(() => props.assessmentId || routeId.value);
const { capabilities, overview, accessible, readable, loading, error, requestId, load, user } = useMetabolicObservation(true, () => selectedReportId.value);
const { busy, message, preparation, pending, restore, prepare, assess, recover, revoke, download, canAssess, canPdf } = useMetabolicActions(capabilities, load, () => { overview.value = null; });
onShow(() => { restore(); void load(); });
onPullDownRefresh(async () => { try { await load(); } finally { uni.stopPullDownRefresh(); } });
const report = computed(() => readable.value ? overview.value?.report || null : null);
const cards = computed(() => metabolicCards(report.value, capabilities.value));
const simulated = computed(() => report.value?.dataKind === 'synthetic');
const allowedActions = computed(() => Array.isArray(capabilities.value?.allowedActions) ? capabilities.value.allowedActions : []);
const stateText = computed(() => {
  if (!user.token) return '登录后查看代谢观察';
  if (loading.value) return '正在获取功能与授权状态';
  if (error.value) return error.value;
  if (!accessible.value) return capabilities.value?.featureAccess == null ? '功能状态尚未确认，暂未开放' : '此功能暂未开放';
  if (!readable.value) return capabilities.value?.consentState === 'revoked' ? '授权已撤回，相关记录不再展示' : '需要有效的代谢数据授权后才能查看记录';
  if (overview.value?.state === 'revoked') return '授权已撤回，相关记录不再展示';
  if (overview.value?.state === 'consent_required') return '需要完成代谢数据授权';
  if (overview.value?.state === 'no_assessment') return '暂无评估记录';
  if (!report.value) return '当前记录暂不可用';
  return '逐项查看实测记录与模型估算状态';
});
const login = () => uni.navigateTo({ url: '/pages/login/login' });
const open = (page: string) => uni.navigateTo({ url: `/pagesA/healths/metabolic/${page}` });
</script>
<template>
  <view class="metabolic-page" :class="{ 'v13-page v13-subpage': isV13 }">
    <view v-if="simulated" class="simulation-banner">模拟联调 · 非真实个人测量结果</view>
    <view class="intro">
      <text class="heading">{{ selectedReportId ? '指定代谢评估' : '代谢观察' }}</text>
      <text class="copy">最近实测记录与模型估算分开呈现。以下代谢指标不属于戒指直接测量项目。</text>
      <text class="state" aria-live="polite">{{ stateText }}</text>
      <button v-if="!user.token" @tap="login">去登录</button>
      <button v-else :disabled="loading || busy" @tap="load">{{ loading ? '加载中…' : '刷新状态' }}</button>
      <button v-if="accessible && !readable" :disabled="busy || loading" @tap="open('consent')">资料与授权</button>
      <text v-if="requestId" class="trace">查询编号：{{ requestId }}</text>
    </view>
    <template v-if="report">
      <view class="summary">
        <text>评估时间：{{ report.assessmentAt || '未提供' }}</text>
        <text>数据空间：{{ simulated ? '模拟联调' : '真实记录' }}</text>
        <text>评估编号：{{ report.assessmentId }}</text>
        <text v-if="report.computedAt">计算时间：{{ report.computedAt }}</text>
        <text v-if="report.modelId || report.modelVersion">模型：{{ report.modelId || '未提供' }} / {{ report.modelVersion || '未提供' }}</text>
        <text v-if="report.reportVersion">报告版本：{{ report.reportVersion }}</text>
      </view>
      <view v-for="card in cards" :key="card.key" class="metric-card">
        <text class="metric-title">{{ card.label }}</text>
        <view class="metric-section">
          <text class="eyebrow">最近实测</text><text class="value">{{ card.measurementText }}</text>
          <text v-if="card.sampledAt" class="copy">采样时间：{{ card.sampledAt }}</text>
          <text v-if="card.matrix" class="copy">样本类型：{{ card.matrix }}</text>
          <text v-if="card.method" class="copy">检测方法：{{ card.method }}</text>
          <text v-if="card.ldlMethod" class="copy">LDL方法：{{ card.ldlMethod }}</text>
          <text v-if="card.fastingText" class="copy">{{ card.fastingText }}</text>
          <text v-if="card.qcText" class="copy">{{ card.qcText }}</text>
        </view>
        <view class="metric-section estimate">
          <text class="eyebrow">{{ simulated ? '模型估算 · 模拟联调' : '模型估算' }}</text>
          <text class="estimate-value">{{ card.estimateText }}</text>
          <text v-for="(reason, index) in card.reasons" :key="index" class="copy">{{ reason }}</text>
        </view>
        <text v-if="card.key === 'interstitial_glucose'" class="footnote">CGM参考记录，不等同于静脉血或指尖血糖。</text>
      </view>
    </template>
    <view v-else-if="readable && !loading && !error" class="summary">
      <text v-for="card in cards" :key="card.key">{{ card.label }} · {{ stateText }}</text>
    </view>
    <view v-if="accessible && !loading && !error" class="summary">
      <text class="metric-title">资料与报告服务</text>
      <text v-if="message" role="status">{{ message }}</text>
      <text v-if="busy">正在处理，请稍候…</text>
      <button :disabled="busy" @tap="open('consent')">查看授权与用途</button>
      <template v-if="readable">
        <button :disabled="busy" @tap="open('history')">评估历史</button>
        <button v-if="!selectedReportId" :disabled="busy" @tap="prepare">检查资料准备状态</button>
        <text v-if="preparation">{{ preparation.message }}</text>
        <button v-if="canAssess && !selectedReportId" :disabled="busy" @tap="assess(false)">生成观察记录</button>
        <text>生成观察记录用于整理实测与模型状态，不表示真实估算已开放。</text>
        <view v-if="pending && !selectedReportId">
          <text>有一笔待确认操作，将继续使用原操作键。</text>
          <button v-if="pending.requestId" :disabled="busy" @tap="recover">查询本次操作</button>
          <button :disabled="busy || pending.retryable === false" @tap="assess(true)">继续本次请求</button>
        </view>
        <button v-if="report && canPdf && report.canDownloadPdf === true" :disabled="busy" @tap="download(report.assessmentId || '')">打开此评估PDF</button>
        <text v-if="report && (!canPdf || report.canDownloadPdf !== true)">{{ report.pdfUnavailableReason || '此报告PDF暂未开放' }}</text>
      </template>
      <button v-if="allowedActions.includes('revoke')" :disabled="busy" @tap="revoke">撤回代谢授权</button>
      <text>刷新、历史查看和PDF下载不会重新计算。</text>
    </view>
    <text class="disclaimer">本页面用于记录和研究观察，不用于医疗诊断。实测原单位保留，不进行单位换算或正常、异常判断。</text>
  </view>
</template>
<style scoped>
.metabolic-page{min-height:100vh;box-sizing:border-box;padding:28rpx 30rpx 64rpx;background:#f2f5f8;color:#102640}.intro,.summary,.metric-card{background:white;padding:30rpx;border-radius:28rpx;margin-bottom:24rpx}.heading{display:block;font-size:40rpx;font-weight:600}.copy,.state,.trace,.disclaimer,.footnote{display:block;font-size:25rpx;line-height:1.7;color:#586a7d;margin-top:14rpx}.state{color:#102640}.intro button{margin:24rpx 0 0;background:#e6eef8;color:#2459b8;font-size:27rpx;border-radius:24rpx}.intro button::after{border:0}.summary text{display:block;font-size:25rpx;line-height:1.9;overflow-wrap:anywhere}.metric-title{font-size:31rpx!important;font-weight:600}.metric-section{padding-top:24rpx}.eyebrow{display:block;font-size:23rpx;color:#586a7d}.value{display:block;font-size:35rpx;margin-top:12rpx}.estimate{margin-top:24rpx;border-top:1rpx solid #e4eaf1}.estimate-value{display:block;font-size:27rpx;line-height:1.7;margin-top:12rpx}.simulation-banner{position:sticky;top:0;z-index:2;padding:22rpx;background:#e8eefb;color:#2459b8;font-size:27rpx;font-weight:600;border-radius:18rpx;margin-bottom:24rpx}.footnote,.disclaimer,.trace{font-size:23rpx}.disclaimer{padding:0 12rpx}.v13-page{background:#faf8f4}
</style>
