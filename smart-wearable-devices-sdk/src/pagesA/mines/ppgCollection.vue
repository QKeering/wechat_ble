<template>
  <view class="page" :class="{ 'v13-page v13-subpage v13-mine-detail': isV13 }">
    <view class="hero"><text class="eyebrow">{{ formulaMode ? t('多指标参考 · 非诊断报告') : t('生物年龄研究估计') }}</text><text class="title">{{ metricGroup === "blood-pressure" ? t('血压测量') : metricGroup === "ppg-vascular-age" ? t('PPG血管年龄测量') : t('开始检测') }}</text><text class="desc">{{ t('请稳定佩戴戒指，手臂自然放松，检测过程中尽量保持静止。') }}</text></view>
    <view class="card">
      <view class="pulse" :class="{ active: state === 'collecting' }">♥</view>
      <text class="status">{{ statusTitle }}</text><view v-if="state === 'done' && resultAge !== null" class="age-result">
        <text class="age-label">{{ t('年龄参考') }}</text>
        <view><text class="age-value">{{ resultAge.toFixed(1) }}</text><text class="age-unit">{{ t('岁') }}</text></view>
      </view>
      <text v-else class="message">{{ message || defaultMessage }}</text>
      <view v-if="state === 'collecting'" class="progress"><view :style="{ width: `${progress}%` }" /></view>
      <text v-if="state === 'collecting'" class="counter">{{ t('剩余 {seconds} 秒 · 已收到 {count} 个采样点', { seconds: remaining, count: sampleCount }) }}</text>
      <text v-if="state === 'collecting'" class="request-id">{{ t('已收到 {received} 个波形包 · 已解析 {parsed} 个', { received: receivedFrames, parsed: parsedFrames }) }}</text>
      <text v-if="requestId" class="request-id">{{ t('请求编号：{id}', { id: requestId }) }}</text>
      <text v-if="assessmentId" class="request-id">{{ t('评估编号：{id}', { id: assessmentId }) }}</text>
      <button v-if="state === 'idle' || state === 'error'" class="primary" @tap="start">{{ formulaMode ? (formulaUnconfirmed ? t('继续本次请求') : state === 'error' ? t('重新采集') : t('开始测量')) : state === 'error' ? t('重新检测') : t('开始检测') }}</button>
      <button v-if="state === 'done'" class="secondary" @tap="start">{{ t('重新检测') }}</button>
      <button v-if="state === 'done'" class="primary" @tap="back">{{ formulaMode ? t('查看结果') : t('返回抗衰页面查看结果') }}</button>
      <button v-if="state === 'error' && !unwrap(sdk.isConnected)" class="primary" @tap="connectDevice">{{ t('连接设备') }}</button>
      <button v-if="state === 'error'" class="secondary" @tap="copyDiagnostics">{{ t('复制采集诊断') }}</button>
      <button v-if="state === 'error'" class="secondary" @tap="back">{{ t('暂不检测') }}</button>
    </view>
    <view v-if="referenceMode" class="notice"><text>{{ t('默认参数：525nm、反射式、正向波形、恒定增益，与小轻生物年龄一致，未经硬件确认。该假设可能影响结果，不可据此判断真实血压或健康变化。') }}</text></view>
    <view v-if="formulaMode" class="notice"><text>{{ t('点击开始测量即同意读取基础资料、采集本次PPG并传给代谢上游，用于人群统计参考、PPG血压和血管年龄研究估计、结果返回与存储。不包含模型训练，可在代谢页撤回。协议版本 public-reference-consent-v1。') }}</text><text>{{ t('血脂、空腹血糖及尿酸为人群统计参考，血压和血管年龄为PPG研究估计，均未完成本公司戒指验证，不替代实测、诊断或治疗。') }}</text></view><view class="notice"><text class="notice-title">{{ t('检测说明') }}</text><text>{{ t('采集版本：{version}', { version: CAPTURE_VERSION }) }}</text><text>{{ t('支持已连接且使用 legacy 协议的戒指') }}</text><text>{{ formulaMode ? t('按真实采样率提交连续原始片段，由上游判断是否可计算，不补点或重采样') : t('有效连续片段至少15秒，采集最长120秒后自动提交') }}</text><text>{{ t('满足采集条件后提交后端质检，运动情况如实上报') }}</text><text>{{ t('结果为研究估计，不用于诊断或治疗决策') }}</text></view>
  </view>
</template>

<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { useAppearancePage } from '@/appearance/useAppearance';
import { useI18n } from '@/i18n';
const { isV13 } = useAppearancePage();
const { t } = useI18n();
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { onLoad, onHide, onShow } from '@dcloudio/uni-app';
import { grantFormulaConsent, createFormulaAssessment, prepareReferenceAssessment, createReferenceAssessment, prepareMetric, assessMetric, type MetabolicOperation } from '@/api/metabolic';
import { useRingBLE } from '@/composables/useRingBLE';
import { useRingBleStoreSdk } from '@/composables/useRingBleStoreSdk';
import { useRingStore, useUserStore } from '@/stores';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { tryClaimLegacyBleCommandSession } from '@/sdk/ring-ble/legacy/commandSession';
import { buildLegacyCommandBytes, buildLegacyBloodOxygenPpgWaveformProbePayload } from '@/sdk/ring-ble/legacy/protocol';
import { selectL19Capture, summarizeL19Transport, l19TailReady, type PpgArrival } from '@/utils/l19PpgRate';
import { classifyMotion, decodeL19PpgFrame, isRepeatedL19Notification } from '@/utils/l19PpgCapture';
import { PPG_ASSESS_PATH, validatePpgAssessmentResponse } from '@/utils/ppgAssessmentResult';

const CAPTURE_VERSION = 'PPG-20261119-LEGACY-R8';
const formulaMode = ref(false);
const referenceMode = ref(false);
let referenceSnapshot = "";
let metricGroup = "";
let formulaKey = '', captureOwner = '';
let formulaPayload: Record<string, unknown> | null = null;
const formulaUnconfirmed = ref(false);

type State = 'idle' | 'collecting' | 'submitting' | 'done' | 'error';
type AnyRecord = Record<string, any>;
const DURATION = 120;
const TAIL_WAIT_SECONDS = 15;
const arrivals: PpgArrival[] = [];
let lastSequence: number | null = null;
let previousNotification: { at: number; raw: number[] } | null = null;
const receivedFrames = ref(0), parsedFrames = ref(0);
let repeatedSequenceFrames = 0;
let missingFrames = 0, outOfOrderFrames = 0, duplicateFrames = 0;
const state = ref<State>('idle');
const remaining = ref(DURATION);
const progress = ref(0);
const sampleCount = ref(0);
const message = ref('');
const resultAge = ref<number | null>(null);
const requestId = ref('');
const assessmentId = ref('');
const startedAt = ref(0);
const ringStore = useRingStore();
const userStore = useUserStore();
const owner = () => JSON.stringify([userStore.userInfo?.id, userStore.token]);
const ble = useRingBLE() as any;
const sdk = useRingBleStoreSdk();
const red: number[] = [], infrared: number[] = [], accelerationX: number[] = [], accelerationY: number[] = [], accelerationZ: number[] = [];
let unsubscribe: (() => void) | null = null;
let releaseSession: (() => void) | null = null;
let timer: ReturnType<typeof setInterval> | null = null;
const unwrap = <T = unknown>(value: any) => value && typeof value === 'object' && 'value' in value ? value.value as T : value as T;
const device = computed<AnyRecord>(() => ({ ...(unwrap<AnyRecord>(userStore.deviceInfo) || {}), ...(unwrap<AnyRecord>(ringStore.deviceInfo) || {}) }));
const statusTitle = computed(() => ({ idle: t('准备检测'), collecting: t('正在检测'), submitting: t('正在生成结果'), done: t('检测完成'), error: t('本次检测未完成') }[state.value]));
const defaultMessage = computed(() => state.value === 'idle' ? t('整个过程约 2 分钟，请保持佩戴并静止。') : t('请不要退出当前页面。'));
let pageVisible = true;
let screenRequested = false;
const restoreScreen = () => {
  if (!screenRequested) return;
  screenRequested = false;
  uni.setKeepScreenOn({ keepScreenOn: false, fail: () => {} });
};
const keepScreen = () => {
  screenRequested = true;
  uni.setKeepScreenOn({ keepScreenOn: true,
    success: () => { if (!screenRequested || !pageVisible || state.value !== 'collecting') uni.setKeepScreenOn({ keepScreenOn: false, fail: () => {} }); },
    fail: () => { if (state.value === 'collecting') message.value = t('无法保持亮屏，请保持页面打开并避免锁屏。'); }
  });
};
const cleanup = () => { restoreScreen(); if (timer) clearInterval(timer); timer = null; unsubscribe?.(); unsubscribe = null; releaseSession?.(); releaseSession = null; };
const saveDiagnostics = () => {
  const firstAt = arrivals[0]?.at || 0;
  const diagnostic = { connection: { model: String(device.value.model || '').slice(0, 64), modelKey: String(device.value.modelKey || '').slice(0, 64), connected: Boolean(unwrap(sdk.isConnected)), protocol: resolveRingProtocol(device.value as any), modelKnown: Boolean([device.value.modelName, device.value.productName, device.value.bleName, device.value.localName, device.value.name, device.value.deviceName].filter(Boolean).length) }, version: CAPTURE_VERSION, received: receivedFrames.value, parsed: parsedFrames.value,
    points: infrared.length, summary: summarizeL19Transport(arrivals),
    sequenceInformative: new Set(arrivals.map(p => p.sequence)).size > 1,
    selected: selectL19Capture(arrivals),
    requestId: requestId.value, assessmentId: assessmentId.value, status: state.value, message: message.value,
    requestedRate: 50, requestedRateIsConfirmed: false,
    hardwareAssumptions: { wavelength_nm: 525, optical_mode: 'reflection', pulse_direction: 'positive', gain_constant: true, confirmed: false, source: 'operator_requested_defaults' },
    receiveSpanSeconds: arrivals.length > 1 ? (arrivals[arrivals.length - 1].at - firstAt) / 1000 : 0,
    tailWaitSeconds: TAIL_WAIT_SECONDS,
    // Bounded diagnostics survive clipboard/message limits; contain no waveform.
    packetsHead: arrivals.slice(0, 6).map(p => [p.at - firstAt, p.total, p.count, p.sequence]),
    packetsTail: arrivals.slice(-6).map(p => [p.at - firstAt, p.total, p.count, p.sequence]),
    receiveGaps: arrivals.flatMap((p,i) => i && p.at-arrivals[i-1].at > 1500 ? [[i,p.at-arrivals[i-1].at]] : []).slice(0,24) };
  try { uni.setStorageSync('qkeer-last-ppg-transport-diagnostics', diagnostic); } catch (_) { /* UI remains usable if storage is full. */ }
  return diagnostic;
};
const copyDiagnostics = () => uni.setClipboardData({ data: JSON.stringify(saveDiagnostics()) });
const fail = (text: string) => { cleanup(); state.value = 'error'; message.value = text; saveDiagnostics(); };
const back = () => formulaMode.value && assessmentId.value
  ? uni.redirectTo({ url: `/pagesA/healths/metabolic/report?assessmentId=${encodeURIComponent(assessmentId.value)}` }) : uni.navigateBack();
const sendFormula = async () => {
  if (!formulaPayload || owner() !== captureOwner) return;
  state.value = 'submitting'; formulaUnconfirmed.value = true;
  try {
    const result: MetabolicOperation = await (referenceMode.value ? (metricGroup ? assessMetric(metricGroup, formulaKey, referenceSnapshot, formulaPayload) : createReferenceAssessment(formulaKey, referenceSnapshot, formulaPayload)) : createFormulaAssessment(formulaKey, formulaPayload));
    if (owner() !== captureOwner) return;
    requestId.value = result.requestId || '';
    const report = result.result as any;
    if (result.state !== 'succeeded') {
      formulaUnconfirmed.value = result.state === 'unknown' || result.state === 'pending';
      throw new Error(formulaUnconfirmed.value ? t('结果尚未确认，请继续本次请求，不会重复创建') : t('上游未完成计算：{code}{extra}', { code: result.errorCode || result.state || t('原因未提供'), extra: result.upstreamRequestId ? t('；上游请求号：{id}', { id: result.upstreamRequestId }) : '' }));
    }
    if ((referenceMode.value ? report?.resultKind !== 'public_reference_ppg' : report?.resultKind !== 'formula_simulation' || !report?.isSimulated) || !report?.assessmentId || !report?.displayNotice)
      throw new Error(t('结果来源暂未确认，不展示数值'));
    formulaUnconfirmed.value = false;
    assessmentId.value = report.assessmentId;
    state.value = 'done'; message.value = report.displayNotice;
  } catch (error: any) {
    if (owner() !== captureOwner) return;
    if ([401,403,409,422].includes(error?.status)) formulaUnconfirmed.value = false;
    fail(error?.message || t('提交结果暂未确认，请继续本次请求'));
  }
};

const submit = async () => {
  cleanup();
  if (state.value !== 'collecting') return;
  const capture = selectL19Capture(arrivals);
  if (!capture) {
    const span = arrivals.length > 1 ? (arrivals[arrivals.length - 1].at - arrivals[0].at) / 1000 : 0;
    const detail = summarizeL19Transport(arrivals);
    if (detail.longGaps > 0 && new Set(arrivals.map(p => p.sequence)).size <= 1) return fail(t('本地未提交：数据批量延迟到达，设备未提供可用递增序号，无法核实真实采样率和连续性。不是已确认手部运动或设备断采。请复制诊断联系支持，无需反复重测。'));
    return fail(t('本地未提交：序号切分{cuts}次，同刻回调{same}次，长停顿{gaps}次，最长连续{longest}秒。收到{points}点，解析{parsed}/{received}包，接收跨度{span}秒，未找到可识别为25/50/100Hz的15秒稳定片段。请点击“复制采集诊断”发给支持定位。', { cuts: detail.sequenceCuts, same: detail.sameTimestamp, gaps: detail.longGaps, longest: detail.longestSegmentSeconds.toFixed(1), points: infrared.length, parsed: parsedFrames.value, received: receivedFrames.value, span: span.toFixed(1) }));
  }
  const sourceRate = capture.rate;
  if (formulaMode.value && !referenceMode.value && (sourceRate !== 25 || capture.duration < 30 || capture.duration > 120))
    return fail(t('多指标参考要求真实25Hz、30—120秒连续PPG；当前片段不满足，未进行补点或重采样。'));
  if (referenceMode.value && (capture.sampleCount < sourceRate * 30 || capture.duration < 30)) {
    const missing = Math.max(0, sourceRate * 30 - capture.sampleCount);
    return fail(t('本地未提交：本次选中{points}点、{duration}秒，实际{rate}Hz；至少需要{needed}点、30秒，缺{missing}点。请重新采集并保持连接稳定。', { points: capture.sampleCount, duration: capture.duration.toFixed(2), rate: sourceRate, needed: sourceRate * 30, missing }));
  }
  const receivedSampleCount = infrared.length;
  const trimmedSamples = receivedSampleCount - capture.sampleCount;
  const captureEnd = capture.endAt;
  // Timer/packet boundaries can include up to two extra seconds. Trim actual
  // trailing samples to the supported120s window, never pad missing samples.
  for (const channel of [red, infrared, accelerationX, accelerationY, accelerationZ]) {
    channel.splice(0, capture.offset); channel.length = capture.sampleCount;
  }
  const motionState = classifyMotion(accelerationX, accelerationY, accelerationZ);
  state.value = 'submitting'; message.value = t('已采集{seconds}秒连续数据，正在提交质量检查。', { seconds: capture.duration.toFixed(1) });
  try {
    const info = device.value;
    if (formulaMode.value) {
      formulaPayload = {
        format_version: 'ppg-raw-window-1.0', sampling_hz: sourceRate, samples: [...infrared],
        window_end: new Date(captureEnd).toISOString(), window_start: new Date(captureEnd - infrared.length / sourceRate * 1000).toISOString(),
        // Operator defaults shared with h5_xiaoqing bioage; not hardware-confirmed.
        wavelength_nm: 525, optical_mode: 'reflection', pulse_direction: 'positive', sensor_channel: 'infrared', unit: 'adc_counts',
        device_model: info.modelName || info.productName || info.bleName || info.name || 'unknown', device_id: info.deviceId,
        firmware_version: info.firmwareVersion || info.softwareVersion || 'unknown', signal_processing_version: CAPTURE_VERSION,
        motion_state: motionState === 'motion' ? 'moving' : motionState, gain_constant: true, qc_pass: motionState === 'rest'
      };
      await sendFormula(); return;
    }
    const response: any = await (uni as any).$uv.http.post(PPG_ASSESS_PATH, {
      device_model: info.modelName || info.productName || info.bleName || info.name || 'unknown', firmware_version: info.firmwareVersion || info.softwareVersion || 'unknown',
      sample_rate_hz: sourceRate, duration_seconds: Math.round(capture.duration), capture_diagnostics: { missing_frames: 0, out_of_order_frames: 0, original_missing_frames: missingFrames, original_out_of_order_frames: outOfOrderFrames, selected_offset: capture.offset, duplicate_frames: duplicateFrames, repeated_sequence_frames: repeatedSequenceFrames, received_frames: receivedFrames.value, parsed_frames: parsedFrames.value, capture_version: CAPTURE_VERSION, rate_detection: 'stable_segment_v3', partial_capture: capture.duration < DURATION, planned_duration_seconds: DURATION, received_sample_count: receivedSampleCount, trimmed_samples: trimmedSamples, first_packet_at: arrivals[0]?.at, last_packet_at: arrivals[arrivals.length - 1]?.at }, red_samples: red, infrared_samples: infrared,
      acceleration_x: accelerationX, acceleration_y: accelerationY, acceleration_z: accelerationZ, captured_at: new Date(captureEnd).toISOString(), motion_state: motionState === 'motion' ? 'moving' : motionState, gain_constant: true, qc_pass: motionState === 'rest'
    }, { timeout: 120000, custom: { auth: true, catch: true, toast: false, returnAll: true } });
    const result = validatePpgAssessmentResponse(response);
    requestId.value = result.requestId;
    assessmentId.value = result.assessmentId;
    resultAge.value = result.age;
    state.value = 'done';
    message.value = result.message;
  } catch (error: any) {
    const detail = error?.result?.detail || error?.data?.detail || error?.detail;
    requestId.value = String(detail?.requestId || '');
    fail(detail?.message || error?.rawMsg || error?.msg || error?.message || t('数据提交失败，请稍后重试。'));
  }
};

const connectDevice = () => uni.navigateTo({ url: '/pagesA/mines/connectDevice' });
const start = async () => {
  if (state.value === 'collecting' || state.value === 'submitting') return;
  if (formulaMode.value && formulaUnconfirmed.value) { await sendFormula(); return; }
  if (!unwrap(sdk.isConnected)) return fail(t('设备未连接，请先连接戒指'));
  state.value = 'submitting'; message.value = t('正在恢复设备通信');
  try {
    const ready = await ble.ensureCommunicationReady?.();
    if (!unwrap(sdk.isConnected)) return fail(t('设备未连接，请先连接戒指'));
    if (!ready) return fail(t('设备已连接，但通信恢复失败，请重试或重新连接戒指'));
  } catch (_) {
    return fail(unwrap(sdk.isConnected) ? t('设备已连接，但通信恢复失败，请重试或重新连接戒指') : t('设备未连接，请先连接戒指'));
  }
  const info = device.value;
  if (resolveRingProtocol(info as any) !== 'legacy') return fail(t('此设备暂不支持该项检测，目前支持 legacy 协议戒指'));
  state.value = 'idle';
  const deviceId = String(info.deviceId || '').trim();
  if (formulaMode.value) {
    captureOwner = owner();
    state.value = 'submitting'; message.value = t('正在读取基础资料与授权状态');
    try {
      const consent = await grantFormulaConsent();
      if (owner() !== captureOwner) return;
      if (consent.state !== 'succeeded') throw new Error(t('授权结果待确认，请到代谢资料与授权页继续'));
      if (referenceMode.value) { const prepared = await (metricGroup ? prepareMetric(metricGroup) : prepareReferenceAssessment()); if (owner() !== captureOwner) return; referenceSnapshot = prepared.snapshotId; }
      formulaKey = `formula-${Date.now()}-${Math.random().toString(36).slice(2,14)}`;
      formulaPayload = null;
      state.value = 'idle';
    } catch (error: any) { fail(error?.message || t('请先补齐基础资料和授权')); return; }
  }
  const release = tryClaimLegacyBleCommandSession((DURATION + TAIL_WAIT_SECONDS) * 1000 + 8000, { reason: 'bioage-ppg-detection', caller: 'ppgCollection.start', deviceId });
  if (!release) return fail(t('设备正在同步，请稍后重试。'));
  try {
    const ready = await ble.ensureCommunicationReady?.();
    if (!ready) throw new Error(t('设备已连接，但通信尚未就绪，请重试或重新连接戒指'));
    if (!pageVisible) { release(); return; }
    cleanup(); releaseSession = release;
    red.length = infrared.length = accelerationX.length = accelerationY.length = accelerationZ.length = 0;
    previousNotification = null; receivedFrames.value = parsedFrames.value = repeatedSequenceFrames = 0;
    arrivals.length = 0;
    lastSequence = null; missingFrames = outOfOrderFrames = duplicateFrames = 0;
    resultAge.value = null;
    sampleCount.value = 0; remaining.value = DURATION; progress.value = 0; requestId.value = ''; assessmentId.value = ''; startedAt.value = Date.now(); state.value = 'collecting'; message.value = t('正在等待戒指波形数据，请保持页面打开并保持手臂放松。');
    keepScreen();
    unsubscribe = sdk.subscribeRawNotifications((notification) => {
      if (notification.protocol !== 'legacy' || notification.receivedAt < startedAt.value) return;
      if (deviceId && notification.deviceId && notification.deviceId !== deviceId) return;
      const raw = [...notification.raw];
      if (raw[2] !== 0x32 || raw[3] !== 0x01) return;
      receivedFrames.value += 1;
      if (isRepeatedL19Notification(previousNotification, notification.receivedAt, raw)) { duplicateFrames += 1; return; }
      previousNotification = { at: notification.receivedAt, raw };
      const samples = decodeL19PpgFrame(raw);
      if (!samples.length) return;
      parsedFrames.value += 1;
      let breakBefore = false;
      const sequence = samples[0].sequence;
      if (lastSequence !== null) {
        const delta = (sequence - lastSequence + 256) % 256;
        if (delta === 0) repeatedSequenceFrames += 1;
        if (delta > 128) { outOfOrderFrames += 1; breakBefore = true; }
        if (delta > 1 && delta <= 128) { missingFrames += delta - 1; breakBefore = true; }
      }
      lastSequence = sequence;
      const beforeCount = infrared.length;
      for (const sample of samples) {
        if (infrared.length >= 15000) {
          fail(t('接收数据量超出支持范围，请联系支持核对固件采样率。'));
          return;
        }
        red.push(sample.red); infrared.push(sample.infrared); accelerationX.push(sample.accelerationX); accelerationY.push(sample.accelerationY); accelerationZ.push(sample.accelerationZ);
      }
      arrivals.push({ at: notification.receivedAt, total: infrared.length, count: infrared.length - beforeCount, breakBefore, sequence });
      sampleCount.value = infrared.length;
    });
    await sdk.sendBytes(buildLegacyCommandBytes(0x32, 0x00, { payload: buildLegacyBloodOxygenPpgWaveformProbePayload(DURATION) }), 'bioage/ppg-detection');
    if (!pageVisible || state.value !== 'collecting') return;
    timer = setInterval(() => { const elapsed = Math.floor((Date.now() - startedAt.value) / 1000); remaining.value = Math.max(0, DURATION - elapsed); progress.value = Math.min(100, Math.round(elapsed / DURATION * 100)); if (elapsed >= DURATION) { message.value = t('采集时间已到，正在等待尾包，请保持页面打开。'); const lastAt = arrivals[arrivals.length - 1]?.at || startedAt.value; if (l19TailReady(elapsed, Date.now() - lastAt, summarizeL19Transport(arrivals).maximumGapMs, DURATION, TAIL_WAIT_SECONDS)) void submit(); } }, 500);
  } catch (error: any) { release(); releaseSession = null; fail(error?.message || error?.errMsg || t('检测启动失败。')); }
};
onLoad(query => {
  metricGroup = ['blood-pressure', 'ppg-vascular-age'].includes(String(query?.metric || '')) ? String(query?.metric) : '';
  referenceMode.value = Boolean(metricGroup) || query?.mode === 'metabolic-reference';
  formulaMode.value = referenceMode.value || query?.mode === 'metabolic-formula';
  if (formulaMode.value && query?.autoStart === '1') void start();
});
onBeforeUnmount(cleanup);
onShow(() => { pageVisible = true; });
onHide(() => { pageVisible = false; if (state.value === 'collecting') fail(t('锁屏或切后台已中断本次采集，请保持页面打开后重新开始。')); else restoreScreen(); });
watch(owner, () => { if (formulaMode.value) { cleanup(); formulaPayload = null; formulaUnconfirmed.value = false; assessmentId.value = ''; requestId.value = ''; state.value = 'idle'; message.value = ''; } });
</script>

<style scoped>
.age-result{display:flex;flex-direction:column;align-items:center;margin:24rpx 0 32rpx}.age-label{font-size:26rpx;color:#7183a1;margin-bottom:8rpx}.age-value{font-size:112rpx;font-weight:800;line-height:1.15;color:#2879ef}.age-unit{font-size:30rpx;color:#557095;margin-left:10rpx}
.page{min-height:100vh;padding:52rpx 32rpx;background:linear-gradient(180deg,#e8f4ff,#f8fbff);box-sizing:border-box;color:#10203d}.hero{display:flex;flex-direction:column;padding:18rpx 8rpx 34rpx}.eyebrow{font-size:24rpx;color:#2879ef;font-weight:700}.title{font-size:48rpx;font-weight:800;margin:12rpx 0}.desc{font-size:27rpx;line-height:1.7;color:#6f819f}.card{display:flex;flex-direction:column;align-items:center;padding:48rpx 34rpx;border-radius:40rpx;background:#fff;box-shadow:0 24rpx 70rpx rgba(59,101,159,.12)}.pulse{width:150rpx;height:150rpx;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#edf5ff;color:#2c78ef;font-size:60rpx}.pulse.active{animation:pulse 1.2s infinite}.status{font-size:34rpx;font-weight:800;margin-top:28rpx}.message{font-size:25rpx;color:#7183a1;line-height:1.65;text-align:center;margin:14rpx 0 24rpx}.request-id{font-size:22rpx;color:#8a9ab3;margin-bottom:8rpx}.progress{width:100%;height:14rpx;border-radius:8rpx;background:#e8f0fb;overflow:hidden}.progress view{height:100%;background:#2c78ef}.counter{margin:18rpx 0;font-size:24rpx;color:#557095}.primary,.secondary{width:100%;border:0;border-radius:50rpx;margin-top:18rpx;font-size:29rpx}.primary{background:#2c78ef;color:#fff}.secondary{background:#eef4fb;color:#4f6484}.notice{display:flex;flex-direction:column;gap:14rpx;margin-top:28rpx;padding:30rpx;border-radius:30rpx;background:rgba(255,255,255,.78);font-size:24rpx;color:#71809a}.notice-title{font-size:28rpx;font-weight:800;color:#233654}@keyframes pulse{50%{transform:scale(1.06);box-shadow:0 0 0 24rpx rgba(44,120,239,.08)}}
</style>

<style scoped>
</style>
