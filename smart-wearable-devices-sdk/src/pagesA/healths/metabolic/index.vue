<script setup lang="ts">
import { computed, ref, watch, onMounted } from 'vue';
import { onLoad, onShow, onPullDownRefresh } from '@dcloudio/uni-app';
import { useAppearancePage } from '@/appearance/useAppearance';
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { useMetabolicObservation } from '@/composables/useMetabolicObservation';
import { metabolicCards, isFormulaSimulation, isPublicReference } from '@/utils/metabolicDisplay';
import { grantFormulaConsent, prepareMetric, assessMetric } from '@/api/metabolic';
import { useMetabolicActions } from './useMetabolicActions';
const props = defineProps<{ assessmentId?: string }>();
const routeId = ref('');
onLoad(query => { routeId.value = String(query?.assessmentId || ''); });
const { isV13 } = useAppearancePage();
const selectedReportId = computed(() => props.assessmentId || routeId.value);
const { capabilities, overview, accessible, readable, loading, error, requestId, load, user } = useMetabolicObservation(true, () => selectedReportId.value);
const { busy, message, preparation, pending, restore, prepare, assess, recover, revoke, download, canAssess, canPdf } = useMetabolicActions(capabilities, load, () => { overview.value = null; });
// Report wrapper creates this component after route onLoad; onShow may already have fired.
onMounted(() => { restore(); void load(); });
onShow(() => { restore(); void load(); });
onPullDownRefresh(async () => { try { await load(); } finally { uni.stopPullDownRefresh(); } });
const report = computed(() => readable.value ? overview.value?.report || null : null);
const cards = computed(() => metabolicCards(report.value, capabilities.value));
const simulated = computed(() => report.value?.dataKind === 'synthetic');
const reference = computed(() => isPublicReference(report.value));
const formula = computed(() => isFormulaSimulation(report.value));
const showDetails = ref(false);
const metricCopy: Record<string,string> = {lipids:'总胆固醇、HDL、LDL、甘油三酯',glucose:'空腹血浆葡萄糖参考', 'uric-acid':'血尿酸参考', 'blood-pressure':'采集戒指PPG，查看血压研究估计', 'ppg-vascular-age':'采集戒指PPG，查看血管年龄研究估计'};
const displayTime = (value?: string) => { if (!value) return '时间未提供'; const d = new Date(value); return Number.isFinite(d.getTime()) ? `${d.getFullYear()}年${d.getMonth()+1}月${d.getDate()}日 ${String(d.getHours()).padStart(2,'0')}:${String(d.getMinutes()).padStart(2,'0')}` : value; };
const metricBusy = ref(false), metricMessage = ref('');
const metricGroups = [ {key:'lipids',label:'血脂四项'}, {key:'glucose',label:'空腹血糖'}, {key:'uric-acid',label:'尿酸'}, {key:'blood-pressure',label:'血压'}, {key:'ppg-vascular-age',label:'PPG血管年龄'} ];
const metricPending = new Map<string, {key:string; snapshot:string}>();
const metricOwner = () => JSON.stringify([user.userInfo?.id, user.token]);
watch(metricOwner, () => { metricPending.clear(); metricMessage.value = ''; metricBusy.value = false; });
const startMetric = async (group: string) => {
  if (metricBusy.value) return;
  if (['blood-pressure','ppg-vascular-age'].includes(group)) { uni.navigateTo({url:`/pagesA/mines/ppgCollection?mode=metabolic-reference&metric=${group}`}); return; }
  const owner = metricOwner(); metricBusy.value = true; metricMessage.value = '正在计算';
  try {
    let pending = metricPending.get(group);
    if (!pending) {
      const consent = await grantFormulaConsent();
      if (owner !== metricOwner()) return;
      if (consent.state !== 'succeeded') throw new Error('授权待确认，请到资料与授权页继续');
      const prepared = await prepareMetric(group);
      if (owner !== metricOwner()) return;
      pending = { key: `${group}-${Date.now()}-${Math.random().toString(36).slice(2,10)}`, snapshot: prepared.snapshotId };
      metricPending.set(group,pending);
    }
    const result = await assessMetric(group,pending.key,pending.snapshot);
    if (owner !== metricOwner()) return;
    if (result.state !== 'succeeded') {
      if (!['pending','unknown'].includes(result.state || '')) metricPending.delete(group);
      throw new Error(`本项未完成：${result.errorCode || result.state}；请求号：${result.requestId || ''}。超时请点击同一按钮继续。`);
    }
    metricPending.delete(group);
    const report = result.result as any;
    if (!report?.assessmentId) throw new Error('结果编号未返回');
    uni.navigateTo({url:`/pagesA/healths/metabolic/report?assessmentId=${encodeURIComponent(report.assessmentId)}`});
  } catch (e: any) { if (owner === metricOwner()) metricMessage.value = e?.message || '本项暂不可用'; }
  finally { if (owner === metricOwner()) metricBusy.value = false; }
};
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
  if (reference.value) return '血脂、空腹血糖和尿酸为人群统计参考，血压与血管年龄为PPG研究估计';
  if (formula.value) return '公式模拟结果，不代表真实血脂、尿酸浓度或变化方向';
  return '逐项查看实测记录与模型估算状态';
});
const login = () => uni.navigateTo({ url: '/pages/login/login' });
const open = (page: string) => uni.navigateTo({ url: `/pagesA/healths/metabolic/${page}` });
</script>
<template>
  <view class="metabolic-page" :class="[{ 'v13-page v13-subpage': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <view class="page-intro"><text class="kicker">身体 · 指标参考</text><text class="heading">{{ selectedReportId ? '本次记录' : '代谢观察' }}</text><text class="copy">按需要选择一项，了解这次的记录。</text></view>
    <text v-if="loading || error || !accessible" class="state">{{ stateText }}</text>
    <view v-if="accessible && !selectedReportId" class="project-list">
      <button v-for="group in metricGroups" :key="group.key" class="project" :disabled="metricBusy || busy || loading" @tap="startMetric(group.key)">
        <view class="project-main"><text class="project-name">{{ group.label }}</text><text class="copy">{{ metricCopy[group.key] }}</text><text class="source">{{ ['blood-pressure','ppg-vascular-age'].includes(group.key) ? 'PPG研究估计' : '人群统计参考 · 无需采集PPG' }}</text></view>
        <view class="project-action"><text>{{ metricPending.has(group.key) ? '继续' : '开始' }}</text><uv-icon name="arrow-right" size="14" color="#2459B8" /></view>
      </button>
    </view>
    <text v-if="metricMessage" class="state" role="status">{{ metricMessage }}</text>
    <text v-if="accessible && !selectedReportId" class="consent-note">点击开始即同意本项所需资料用于计算、结果返回及存储，不用于模型训练。<text class="link" @tap="open('consent')">查看用途与授权</text></text>
    <view class="quick-actions"><button v-if="!user.token" @tap="login">登录</button><button v-if="readable" @tap="open('history')">历史记录</button><button :disabled="loading || busy" @tap="load">{{ loading ? '更新中' : '刷新' }}</button></view>
    <template v-if="report">
      <view class="record-heading"><text class="section-title">{{ selectedReportId ? '本次结果' : '最近一次记录' }}</text><text class="copy">{{ displayTime(report.assessmentAt) }}</text></view>
      <text v-if="formula || simulated" class="notice">{{ formula ? '公式模拟值' : '模拟联调记录' }} · 非真实测量结果</text>
      <view v-for="card in cards" :key="card.key" class="metric-card">
        <text class="metric-title">{{ card.label }}</text>
        <text class="source">{{ ['systolic_bp','diastolic_bp','ppg_vascular_age'].includes(card.key) ? 'PPG研究估计' : reference ? '人群统计参考' : '模型估算' }}</text>
        <text class="estimate-value">{{ card.estimateText }}</text>
        <text v-if="card.statusLabel" class="copy">{{ card.statusLabel }}</text>
        <text v-for="(reason,index) in card.reasons" :key="index" class="copy">{{ reason }}</text>
        <view v-if="card.measurementText !== '暂无实测记录'" class="measured"><text class="copy">最近实测 · {{ card.sampledAt }}</text><text>{{ card.measurementText }}</text></view>
      </view>
      <view v-for="(assumption,index) in report.inputAssumptions || []" :key="index"><text v-if="assumption.field === 'waist_cm' && assumption.is_measured === false" class="notice">腰围采用上游人群参考值 {{ assumption.value }} {{ assumption.unit }}，非本人实测。</text></view>
      <text v-if="reference && report.targets?.some(t => ['systolic_bp','diastolic_bp','ppg_vascular_age'].includes(t.key))" class="notice">当前客户端按正向波形、恒定增益假设提交，未经硬件确认，可能影响估计结果。</text>
      <text class="notice">{{ formula ? report.displayNotice : '参考结果不替代实测、诊断或治疗。' }}</text>
      <view class="detail-toggle" role="button" @tap="showDetails = !showDetails"><text>来源与记录详情</text><uv-icon :name="showDetails ? 'arrow-up' : 'arrow-down'" size="14" color="#586A7D" /></view>
      <view v-if="showDetails" class="details"><text>{{ report.displayNotice }}</text><text v-for="card in cards" :key="card.key">{{ card.displayWarning }}</text><text>评估编号：{{ report.assessmentId }}</text><text>计算时间：{{ displayTime(report.computedAt) }}</text><text>模型：{{ report.modelId }} / {{ report.modelVersion }}</text><text>版本：{{ report.reportVersion }}</text><text v-if="requestId">查询编号：{{ requestId }}</text></view>
      <button v-if="canPdf && report.canDownloadPdf" class="text-action" :disabled="busy" @tap="download(report.assessmentId || '')">查看PDF报告</button>
    </template>
    <text v-else-if="readable && !loading && !error" class="empty">还没有记录，选择需要了解的项目开始。</text>
    <view v-if="accessible" class="service-links"><button @tap="open('consent')">资料与授权</button><button v-if="allowedActions.includes('revoke')" :disabled="busy" @tap="revoke">撤回授权</button></view>
    <text v-if="message" class="state">{{ message }}</text>
    <text v-if="reference" class="footer-note">人群统计参考与PPG研究估计，尚未完成本公司戒指和目标人群验证。</text>
  </view>
</template>
<style scoped>
.metabolic-page{min-height:100vh;box-sizing:border-box;padding:42rpx 38rpx 64rpx;background:#faf8f4;color:#102640;font-family:inherit}.page-intro{padding:12rpx 0 36rpx}.kicker{display:block;color:#586a7d;font-size:23rpx;letter-spacing:2rpx}.heading{display:block;font-size:44rpx;font-weight:600;margin:16rpx 0}.copy,.state,.notice,.consent-note,.footer-note{display:block;font-size:25rpx;line-height:1.75;color:#586a7d}.project-list{background:#fff;border-radius:28rpx;padding:0 28rpx}.project{display:flex;align-items:center;justify-content:space-between;gap:24rpx;padding:30rpx 0;margin:0;border-radius:0;background:transparent;text-align:left;line-height:1.5;border-bottom:1rpx solid #e7ebee}.project:last-child{border-bottom:0}.project::after,button::after{border:0}.project-main{flex:1}.project-name{display:block;font-size:31rpx;font-weight:600;color:#102640;margin-bottom:8rpx}.source{display:block;font-size:22rpx;line-height:1.6;color:#627c8b;margin-top:8rpx}.project-action{display:flex;align-items:center;gap:8rpx;font-size:25rpx;color:#2459b8;min-width:70rpx}.project[disabled]{opacity:.5}.consent-note{font-size:22rpx;margin:24rpx 8rpx}.link{color:#2459b8}.quick-actions,.service-links{display:flex;gap:28rpx;flex-wrap:wrap}.quick-actions button,.service-links button,.text-action{margin:0;background:transparent;color:#2459b8;font-size:25rpx;line-height:44px;padding:0 8rpx;min-height:44px}.record-heading{margin:36rpx 0 20rpx}.section-title{font-size:30rpx;font-weight:600}.metric-card{margin-bottom:20rpx;background:white;padding:32rpx;border-radius:28rpx}.metric-title{font-size:30rpx;font-weight:600}.estimate-value{display:block;font-size:34rpx;font-weight:500;line-height:1.6;margin:24rpx 0 12rpx;color:#102640}.measured{border-top:1rpx solid #e7ebee;margin-top:24rpx;padding-top:20rpx;font-size:28rpx}.notice{font-size:23rpx;margin:18rpx 8rpx}.detail-toggle{display:flex;justify-content:space-between;align-items:center;min-height:48px;font-size:25rpx;border-bottom:1rpx solid #e0e7ec}.details{padding:24rpx 0;overflow-wrap:anywhere}.details text{display:block;font-size:23rpx;line-height:1.8;color:#586a7d}.empty{display:block;margin:40rpx 0;font-size:27rpx;color:#586a7d;line-height:1.8}.service-links{margin-top:32rpx;border-top:1rpx solid #e0e7ec;padding-top:12rpx}.footer-note{font-size:22rpx;margin:24rpx 8rpx}.state{margin:20rpx 0}

.metabolic-page.v13-page{font-size:var(--v2-body-size,32rpx)}
.v13-page .heading{font-size:var(--v2-heading-size,44rpx);font-weight:400;line-height:1.6;overflow-wrap:anywhere}
.v13-page .project-name,.v13-page .section-title,.v13-page .metric-title,.v13-page .measured{font-size:var(--v2-body-size,32rpx);line-height:1.7;overflow-wrap:anywhere}
.v13-page .copy,.v13-page .state,.v13-page .notice,.v13-page .consent-note,.v13-page .footer-note,.v13-page .source,.v13-page .kicker,.v13-page .details text,.v13-page .project-action,.v13-page .detail-toggle{font-size:var(--v2-caption-size,26rpx);line-height:1.8;overflow-wrap:anywhere}
.v13-page .estimate-value{font-size:var(--v2-heading-size,44rpx);overflow-wrap:anywhere}
.v13-page .project{flex-wrap:wrap;min-height:44px}.v13-page .project-main{min-width:0;flex:1 1 65%}
.v13-page .project-action{flex-shrink:0;min-height:44px;align-items:center}
.v13-page .quick-actions button,.v13-page .service-links button,.v13-page .text-action{font-size:var(--v2-body-size,32rpx);height:auto;line-height:1.7;padding:16rpx 8rpx;white-space:normal;overflow-wrap:anywhere}
</style>
