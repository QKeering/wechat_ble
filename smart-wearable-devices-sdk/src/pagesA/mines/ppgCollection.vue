<template>
  <view class="page" :class="{ 'v13-page v13-subpage v13-mine-detail': isV13 }">
    <view class="hero"><text class="eyebrow">生物年龄研究估计</text><text class="title">开始检测</text><text class="desc">请稳定佩戴戒指，手臂自然放松，检测过程中尽量保持静止。</text></view>
    <view class="card">
      <view class="pulse" :class="{ active: state === 'collecting' }">♥</view>
      <text class="status">{{ statusTitle }}</text><text class="message">{{ message || defaultMessage }}</text>
      <view v-if="state === 'collecting'" class="progress"><view :style="{ width: `${progress}%` }" /></view>
      <text v-if="state === 'collecting'" class="counter">剩余 {{ remaining }} 秒 · 已收到 {{ sampleCount }} 个采样点</text>
      <text v-if="state === 'collecting'" class="request-id">已收到 {{ receivedFrames }} 个波形包 · 已解析 {{ parsedFrames }} 个</text>
      <text v-if="requestId" class="request-id">请求编号：{{ requestId }}</text>
      <text v-if="assessmentId" class="request-id">评估编号：{{ assessmentId }}</text>
      <button v-if="state === 'idle' || state === 'error'" class="primary" @tap="start">{{ state === 'error' ? '重新检测' : '开始检测' }}</button>
      <button v-if="state === 'done'" class="secondary" @tap="start">重新检测</button>
      <button v-if="state === 'done'" class="primary" @tap="back">返回抗衰页面查看结果</button>
      <button v-if="state === 'error'" class="secondary" @tap="copyDiagnostics">复制采集诊断</button>
      <button v-if="state === 'error'" class="secondary" @tap="back">暂不检测</button>
    </view>
    <view class="notice"><text class="notice-title">检测说明</text><text>采集版本：{{ CAPTURE_VERSION }}</text><text>仅支持已连接的 QKeer L19 戒指</text><text>有效连续片段至少15秒，采集最长120秒后自动提交</text><text>采样不足或运动过大时不会强行生成结果</text><text>结果为研究估计，不用于诊断或治疗决策</text></view>
  </view>
</template>

<script setup lang="ts">
import { useAppearancePage } from '@/appearance/useAppearance';
const { isV13 } = useAppearancePage();
import { computed, onBeforeUnmount, ref } from 'vue';
import { useRingBLE } from '@/composables/useRingBLE';
import { useRingBleStoreSdk } from '@/composables/useRingBleStoreSdk';
import { useRingStore, useUserStore } from '@/stores';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { tryClaimLegacyBleCommandSession } from '@/sdk/ring-ble/legacy/commandSession';
import { buildLegacyCommandBytes, buildLegacyBloodOxygenPpgWaveformProbePayload } from '@/sdk/ring-ble/legacy/protocol';
import { selectL19Capture, summarizeL19Transport, type PpgArrival } from '@/utils/l19PpgRate';
import { classifyMotion, decodeL19PpgFrame, isRepeatedL19Notification } from '@/utils/l19PpgCapture';
import { PPG_ASSESS_PATH, validatePpgAssessmentResponse } from '@/utils/ppgAssessmentResult';

const CAPTURE_VERSION = 'PPG-20261023-BATCH-R3';

type State = 'idle' | 'collecting' | 'submitting' | 'done' | 'error';
type AnyRecord = Record<string, any>;
const DURATION = 120;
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
const requestId = ref('');
const assessmentId = ref('');
const startedAt = ref(0);
const ringStore = useRingStore();
const userStore = useUserStore();
const ble = useRingBLE() as any;
const sdk = useRingBleStoreSdk();
const red: number[] = [], infrared: number[] = [], accelerationX: number[] = [], accelerationY: number[] = [], accelerationZ: number[] = [];
let unsubscribe: (() => void) | null = null;
let releaseSession: (() => void) | null = null;
let timer: ReturnType<typeof setInterval> | null = null;
const unwrap = <T = unknown>(value: any) => value && typeof value === 'object' && 'value' in value ? value.value as T : value as T;
const device = computed<AnyRecord>(() => ({ ...(unwrap<AnyRecord>(userStore.deviceInfo) || {}), ...(unwrap<AnyRecord>(ringStore.deviceInfo) || {}) }));
const statusTitle = computed(() => ({ idle: '准备检测', collecting: '正在检测', submitting: '正在生成结果', done: '检测完成', error: '本次检测未完成' }[state.value]));
const defaultMessage = computed(() => state.value === 'idle' ? '整个过程约 2 分钟，请保持佩戴并静止。' : '请不要退出当前页面。');
const cleanup = () => { if (timer) clearInterval(timer); timer = null; unsubscribe?.(); unsubscribe = null; releaseSession?.(); releaseSession = null; };
const saveDiagnostics = () => {
  const firstAt = arrivals[0]?.at || 0;
  const diagnostic = { version: CAPTURE_VERSION, received: receivedFrames.value, parsed: parsedFrames.value,
    points: infrared.length, summary: summarizeL19Transport(arrivals),
    packets: arrivals.map(p => [p.at - firstAt, p.total, p.count, p.sequence, p.breakBefore ? 1 : 0]) };
  try { uni.setStorageSync('qkeer-last-ppg-transport-diagnostics', diagnostic); } catch (_) { /* UI remains usable if storage is full. */ }
  return diagnostic;
};
const copyDiagnostics = () => uni.setClipboardData({ data: JSON.stringify(saveDiagnostics()) });
const fail = (text: string) => { cleanup(); saveDiagnostics(); state.value = 'error'; message.value = text; };
const back = () => uni.navigateBack();

const submit = async () => {
  cleanup();
  if (state.value !== 'collecting') return;
  const capture = selectL19Capture(arrivals);
  if (!capture) {
    const span = arrivals.length > 1 ? (arrivals[arrivals.length - 1].at - arrivals[0].at) / 1000 : 0;
    const detail = summarizeL19Transport(arrivals);
    return fail(`本地未提交：序号切分${detail.sequenceCuts}次，同刻回调${detail.sameTimestamp}次，长停顿${detail.longGaps}次，最长连续${detail.longestSegmentSeconds.toFixed(1)}秒。收到${infrared.length}点，解析${parsedFrames.value}/${receivedFrames.value}包，接收跨度${span.toFixed(1)}秒，未找到可识别为25/50/100Hz的15秒稳定片段。请点击“复制采集诊断”发给支持定位。`);
  }
  const sourceRate = capture.rate;
  const receivedSampleCount = infrared.length;
  const trimmedSamples = receivedSampleCount - capture.sampleCount;
  const captureEnd = capture.endAt;
  // Timer/packet boundaries can include up to two extra seconds. Trim actual
  // trailing samples to the supported120s window, never pad missing samples.
  for (const channel of [red, infrared, accelerationX, accelerationY, accelerationZ]) {
    channel.splice(0, capture.offset); channel.length = capture.sampleCount;
  }
  const motionState = classifyMotion(accelerationX, accelerationY, accelerationZ);
  if (motionState === 'motion') return fail('检测过程中手部运动较大，请保持静止后重试。');
  state.value = 'submitting'; message.value = `已采集${capture.duration.toFixed(1)}秒连续数据，正在提交质量检查。`;
  try {
    const info = device.value;
    const response: any = await (uni as any).$uv.http.post(PPG_ASSESS_PATH, {
      device_model: info.modelName || info.productName || info.bleName || info.name || 'QkeerRingL19', firmware_version: info.firmwareVersion || info.softwareVersion || 'unknown',
      sample_rate_hz: sourceRate, duration_seconds: Math.round(capture.duration), capture_diagnostics: { missing_frames: 0, out_of_order_frames: 0, original_missing_frames: missingFrames, original_out_of_order_frames: outOfOrderFrames, selected_offset: capture.offset, duplicate_frames: duplicateFrames, repeated_sequence_frames: repeatedSequenceFrames, received_frames: receivedFrames.value, parsed_frames: parsedFrames.value, capture_version: CAPTURE_VERSION, rate_detection: 'stable_segment_v3', partial_capture: capture.duration < DURATION, planned_duration_seconds: DURATION, received_sample_count: receivedSampleCount, trimmed_samples: trimmedSamples, first_packet_at: arrivals[0]?.at, last_packet_at: arrivals[arrivals.length - 1]?.at }, red_samples: red, infrared_samples: infrared,
      acceleration_x: accelerationX, acceleration_y: accelerationY, acceleration_z: accelerationZ, captured_at: new Date(captureEnd).toISOString(), motion_state: motionState, gain_constant: true, qc_pass: true
    }, { timeout: 120000, custom: { auth: true, catch: true, toast: false, returnAll: true } });
    const result = validatePpgAssessmentResponse(response);
    requestId.value = result.requestId;
    assessmentId.value = result.assessmentId;
    state.value = 'done';
    message.value = result.message;
  } catch (error: any) {
    const detail = error?.result?.detail || error?.data?.detail || error?.detail;
    requestId.value = String(detail?.requestId || '');
    fail(detail?.message || error?.rawMsg || error?.msg || error?.message || '数据提交失败，请稍后重试。');
  }
};

const start = async () => {
  if (state.value === 'collecting' || state.value === 'submitting') return;
  const info = device.value;
  const name = [info.modelName, info.productName, info.bleName, info.localName, info.name, info.deviceName].filter(Boolean).join(' ');
  if (resolveRingProtocol(info as any) !== 'legacy' || !/L19/i.test(name)) return fail('请先连接 QKeer L19 戒指。');
  const deviceId = String(info.deviceId || '').trim();
  const release = tryClaimLegacyBleCommandSession(DURATION * 1000 + 8000, { reason: 'bioage-ppg-detection', caller: 'ppgCollection.start', deviceId });
  if (!release) return fail('设备正在同步，请稍后重试。');
  try {
    const ready = await ble.ensureCommunicationReady?.();
    if (!ready) throw new Error('戒指通信尚未就绪，请重新连接后再试。');
    cleanup(); releaseSession = release;
    red.length = infrared.length = accelerationX.length = accelerationY.length = accelerationZ.length = 0;
    previousNotification = null; receivedFrames.value = parsedFrames.value = repeatedSequenceFrames = 0;
    arrivals.length = 0;
    lastSequence = null; missingFrames = outOfOrderFrames = duplicateFrames = 0;
    sampleCount.value = 0; remaining.value = DURATION; progress.value = 0; requestId.value = ''; assessmentId.value = ''; startedAt.value = Date.now(); state.value = 'collecting'; message.value = '正在接收检测数据，请保持手臂放松。';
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
          fail('接收数据量超出支持范围，请联系支持核对固件采样率。');
          return;
        }
        red.push(sample.red); infrared.push(sample.infrared); accelerationX.push(sample.accelerationX); accelerationY.push(sample.accelerationY); accelerationZ.push(sample.accelerationZ);
      }
      arrivals.push({ at: notification.receivedAt, total: infrared.length, count: infrared.length - beforeCount, breakBefore, sequence });
      sampleCount.value = infrared.length;
    });
    await sdk.sendBytes(buildLegacyCommandBytes(0x32, 0x00, { payload: buildLegacyBloodOxygenPpgWaveformProbePayload(DURATION) }), 'bioage/ppg-detection');
    timer = setInterval(() => { const elapsed = Math.floor((Date.now() - startedAt.value) / 1000); remaining.value = Math.max(0, DURATION - elapsed); progress.value = Math.min(100, Math.round(elapsed / DURATION * 100)); if (elapsed >= DURATION) void submit(); }, 500);
  } catch (error: any) { release(); releaseSession = null; fail(error?.message || error?.errMsg || '检测启动失败。'); }
};
onBeforeUnmount(cleanup);
</script>

<style scoped>
.page{min-height:100vh;padding:52rpx 32rpx;background:linear-gradient(180deg,#e8f4ff,#f8fbff);box-sizing:border-box;color:#10203d}.hero{display:flex;flex-direction:column;padding:18rpx 8rpx 34rpx}.eyebrow{font-size:24rpx;color:#2879ef;font-weight:700}.title{font-size:48rpx;font-weight:800;margin:12rpx 0}.desc{font-size:27rpx;line-height:1.7;color:#6f819f}.card{display:flex;flex-direction:column;align-items:center;padding:48rpx 34rpx;border-radius:40rpx;background:#fff;box-shadow:0 24rpx 70rpx rgba(59,101,159,.12)}.pulse{width:150rpx;height:150rpx;border-radius:50%;display:flex;align-items:center;justify-content:center;background:#edf5ff;color:#2c78ef;font-size:60rpx}.pulse.active{animation:pulse 1.2s infinite}.status{font-size:34rpx;font-weight:800;margin-top:28rpx}.message{font-size:25rpx;color:#7183a1;line-height:1.65;text-align:center;margin:14rpx 0 24rpx}.request-id{font-size:22rpx;color:#8a9ab3;margin-bottom:8rpx}.progress{width:100%;height:14rpx;border-radius:8rpx;background:#e8f0fb;overflow:hidden}.progress view{height:100%;background:#2c78ef}.counter{margin:18rpx 0;font-size:24rpx;color:#557095}.primary,.secondary{width:100%;border:0;border-radius:50rpx;margin-top:18rpx;font-size:29rpx}.primary{background:#2c78ef;color:#fff}.secondary{background:#eef4fb;color:#4f6484}.notice{display:flex;flex-direction:column;gap:14rpx;margin-top:28rpx;padding:30rpx;border-radius:30rpx;background:rgba(255,255,255,.78);font-size:24rpx;color:#71809a}.notice-title{font-size:28rpx;font-weight:800;color:#233654}@keyframes pulse{50%{transform:scale(1.06);box-shadow:0 0 0 24rpx rgba(44,120,239,.08)}}
</style>

<style scoped>
</style>
