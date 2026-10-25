import { getRwForegroundMetricValue } from '@/composables/useRwForegroundMeasurement';

export const RW_DEBUG_METRICS = {
  blood_oxygen: { label: '血氧', unit: '%', controlKey: 0x09, keys: [0x024e, 0x0509], durationMs: 45000, readAt: [1500, 8000, 18000, 28000] },
  heart_rate: { label: '心率', unit: '次/分', controlKey: 0x03, keys: [0x0224, 0x0503], durationMs: 45000, readAt: [1500, 8000, 18000, 28000] },
  hrv: { label: 'HRV', unit: '毫秒', controlKey: 0x0a, keys: [0x0269, 0x050a], durationMs: 65000, readAt: [1500, 8000, 18000, 28000, 40000, 52000] },
  temperature: { label: '皮肤温度', unit: '℃', controlKey: 0x08, keys: [0x0508, 0x0230], durationMs: 65000, readAt: [12000, 24000, 38000, 52000] }
} as const;
export type RwDebugMetric = keyof typeof RW_DEBUG_METRICS;
export type RwDebugMode = 'existing' | 'window';
type Data = Record<string, any>;
export type RwDebugSnapshot = {
  deviceId: string; mac: string; name: string; connected: boolean; notifyEnabled: boolean;
  namedRw: boolean; resolvedProtocol: string; adapterProtocol: string;
  declaredProtocol: string; boundProtocol: string; compatAdapterProtocol: string;
};
type Capture = { tx: (packet: Data) => void; rx: (packet: Data) => void; parsed: (record: Data) => void;
  disconnected: () => void; error: (stage: string, message: string) => void };
export interface RwDebugDependencies {
  snapshot: () => RwDebugSnapshot;
  acquire: (metric: RwDebugMetric, ttlMs: number) => () => void;
  capture: (handlers: Capture) => () => void;
  existing: (metric: RwDebugMetric) => Promise<unknown>;
  control: (metric: RwDebugMetric, enabled: boolean) => Promise<unknown>;
  read: (metric: RwDebugMetric) => Promise<unknown>;
  event: (event: string, details: Data) => void;
  progress: (text: string) => void;
}
const identity = (value: unknown) => String(value || '').trim().toUpperCase();
const message = (error: unknown) => error instanceof Error ? error.message : String(error);

export const describeRwDebugFrame = (value: any) => {
  const bytes = value instanceof Uint8Array ? value : new Uint8Array(value || new ArrayBuffer(0));
  const hex = Array.from(bytes.slice(0, 96), byte => byte.toString(16).padStart(2, '0')).join('').toUpperCase();
  const length = bytes.length;
  if (bytes[0] === 0xab && length >= 7) {
    const payloadSize = (bytes[2] << 8) | bytes[3];
    const offset = length === payloadSize + 4 ? 4 : length === payloadSize + 6 ? 6 : -1;
    if (offset >= 0 && payloadSize >= 3) {
      const key = (bytes[offset] << 8) | bytes[offset + 1];
      return { family: 'rw-key', hex, length, key, flag: bytes[offset + 2],
        controlKey: key === 0x0609 ? bytes[offset + 3] : undefined,
        action: key === 0x0609 ? bytes[offset + 5] : undefined };
    }
  }
  // Shared history/time packets do not prove L19 routing. Only classify its
  // dedicated realtime commands here; malformed/fragmented packets stay unknown.
  return { family: bytes[0] === 0 && length >= 4 && [0x31, 0x32, 0x34].includes(bytes[2]) ? 'l19-measure' : 'unknown',
    hex, length, key: undefined, flag: undefined, controlKey: undefined, action: undefined };
};

export const getRwDebugSample = (metric: RwDebugMetric, record: Data, target: RwDebugSnapshot, startedAt: number) => {
  if (identity(record.deviceId) !== identity(target.deviceId) || record.protocol !== 'rw') return null;
  const receivedAt = Number(record.receivedAt || record.parsedAt || record.timestamp || 0);
  if (!Number.isFinite(receivedAt) || receivedAt < startedAt) return null;
  if ((record.sourceType || record.type) !== 'rw_health_data') return null;
  if ((record.records?.length || record.metrics?.records?.length || record.raw?.records?.length || 0) > 0) return null;
  const key = Number(record.key ?? record.metrics?.key);
  const flag = Number(record.flag ?? record.metrics?.flag);
  if (!(RW_DEBUG_METRICS[metric].keys as readonly number[]).includes(key)) return null;
  if (key >= 0x0500 && ![0x10, 0x11].includes(flag)) return null;
  return getRwForegroundMetricValue(metric, record);
};

export const createRwMeasurementDiagnostic = (deps: RwDebugDependencies) => {
  let active = false;
  let stopReason = '';
  let wake: (() => void) | undefined;
  const stop = (reason = '用户停止') => { if (active) { stopReason = reason; wake?.(); } };
  const run = async (metric: RwDebugMetric, mode: RwDebugMode, timing?: { durationMs: number; readAt: number[]; commandMs?: number; drainMs?: number }) => {
    if (active) throw new Error('测试仍在进行中');
    active = true;
    stopReason = '';
    const config = RW_DEBUG_METRICS[metric];
    const durationMs = timing?.durationMs ?? config.durationMs;
    const commandMs = timing?.commandMs ?? 5000;
    const startedAt = Date.now();
    const target = deps.snapshot();
    const report: Data = { runId: `rw-measure-${startedAt}`, metric, mode, target, startedAt,
      durationMs, firstValueMs: null, lastValue: null, sampleCount: 0, txCount: 0, rxCount: 0,
      parsedCount: 0, captureSource: 'rw-sdk-pipeline', enabledAtMs: null, firstDisableAtMs: null, stopWrite: 'not-needed', stopAck: false,
      legacyMeasureTx: false, rwMeasureTx: false, frames: [], samples: [], errors: [] };
    let release = () => {};
    let detach = () => {};
    let attempted = false;
    let collecting = false;
    let collectionEndedAt = 0;
    let stopRequestedAt = 0;
    let sameLink = true;
    let firstMetricTxAt: number | null = null;
    const seen = new Set<string>();
    const sampleKeys = new Set<string>();
    const emit = (event: string, details: Data) => deps.event(event, {
      runId: report.runId, deviceId: target.deviceId, deviceMac: target.mac, metric, mode,
      elapsedMs: Date.now() - startedAt, ...details
    });
    const delay = (ms: number, cancellable = true) => new Promise<void>(resolve => {
      const finish = () => { clearTimeout(timer); if (wake === finish) wake = undefined; resolve(); };
      const timer = setTimeout(finish, Math.max(0, ms));
      if (cancellable) { wake = finish; if (stopReason) finish(); }
    });
    const command = async (task: () => Promise<unknown>, label: string) => {
      let timer: ReturnType<typeof setTimeout> | undefined;
      try {
        return await Promise.race([Promise.resolve().then(task), new Promise((_, reject) => {
          timer = setTimeout(() => reject(new Error(`${label}写入超时`)), commandMs);
        })]);
      } finally { if (timer) clearTimeout(timer); }
    };
    const assertLink = () => {
      const current = deps.snapshot();
      if (!sameLink || !current.connected || identity(current.deviceId) !== identity(target.deviceId) ||
          identity(current.mac) !== identity(target.mac) || current.adapterProtocol !== 'rw' || current.resolvedProtocol !== 'rw') {
        throw new Error('连接或协议已变化，停止测试，不自动重连');
      }
    };
    const packet = (direction: 'tx' | 'rx', input: Data) => {
      if (identity(input.deviceId) !== identity(target.deviceId)) return;
      const frame = { direction, elapsedMs: Date.now() - startedAt, serviceId: input.serviceId,
        characteristicId: input.characteristicId, ...describeRwDebugFrame(input.value) };
      report[direction === 'tx' ? 'txCount' : 'rxCount']++;
      if (report.frames.length < 80 || (direction === 'tx' && frame.key === 0x0609 && frame.controlKey === config.controlKey)) {
        report.frames.push(frame); emit('frame', frame);
      }
      if (direction === 'tx') {
        if (frame.family === 'l19-measure') report.legacyMeasureTx = true;
        if (frame.family === 'rw-key' && (frame.controlKey === config.controlKey || (config.keys as readonly number[]).includes(frame.key!))) {
          if ((frame.controlKey === config.controlKey && frame.action === 1) || (config.keys as readonly number[]).includes(frame.key!)) {
            report.rwMeasureTx = true;
            firstMetricTxAt ??= Date.now();
          }
          if (frame.controlKey === config.controlKey && frame.action === 1) report.enabledAtMs ??= frame.elapsedMs;
          if (frame.controlKey === config.controlKey && frame.action === 0) report.firstDisableAtMs ??= frame.elapsedMs;
        }
      }
    };
    try {
      emit('start', { target, durationMs });
      if (!target.connected || !target.deviceId || !target.notifyEnabled) throw new Error('请先连接并完成通知通道初始化；测试不自动连接');
      if (!target.namedRw || target.resolvedProtocol !== 'rw' || target.adapterProtocol !== 'rw') {
        throw new Error(`协议不一致：识别=${target.resolvedProtocol}，实际适配器=${target.adapterProtocol}；未发送测量命令`);
      }
      release = deps.acquire(metric, durationMs + commandMs * 4 + 5000);
      detach = deps.capture({
        tx: input => packet('tx', input), rx: input => packet('rx', input),
        disconnected: () => { sameLink = false; stop('设备断开'); },
        error: (stage, message) => {
          const detail = `SDK ${stage}: ${message}`;
          if (!report.errors.includes(detail)) report.errors.push(detail);
          emit('pipeline-error', { stage, message });
        },
        parsed: record => {
          if (identity(record.deviceId) !== identity(target.deviceId)) return;
          const receivedAt = Number(record.receivedAt || record.parsedAt || record.timestamp || 0);
          if (receivedAt < startedAt || !Number.isFinite(receivedAt)) return;
          const key = JSON.stringify([record.type, record.sourceType, record.key, receivedAt, record.raw, record.value]);
          if (seen.has(key)) return;
          seen.add(key);
          report.parsedCount++;
          if (stopRequestedAt && receivedAt >= stopRequestedAt && (record.sourceType || record.type) === 'rw_health_data_control_ack' &&
              record.controlKey === config.controlKey && record.controlAction === 0 && record.success === true) report.stopAck = true;
          // SDK batches parsed records. Include a delayed delivery only when its
          // actual receive time was within this collection window.
          const value = firstMetricTxAt != null && (collecting || receivedAt <= collectionEndedAt)
            ? getRwDebugSample(metric, record, target, firstMetricTxAt) : null;
          const detail = { type: record.type, sourceType: record.sourceType, protocol: record.protocol,
            key: record.key, flag: record.flag, status: record.status, controlAction: record.controlAction,
            accepted: value != null, value };
          if (report.parsedCount <= 80) emit('parsed', detail);
          if (value == null) return;
          const sampleKey = `${receivedAt}:${record.key ?? record.metrics?.key}:${value}`;
          if (sampleKeys.has(sampleKey)) return;
          sampleKeys.add(sampleKey);
          const elapsedMs = receivedAt - startedAt;
          report.firstValueMs = report.firstValueMs == null ? elapsedMs : Math.min(report.firstValueMs, elapsedMs);
          if (report.lastValueAt == null || receivedAt >= report.lastValueAt) { report.lastValue = value; report.lastValueAt = receivedAt; }
          report.sampleCount++;
          if (report.samples.length < 80) report.samples.push({ elapsedMs, value });
        }
      });
      assertLink();
      collecting = true;
      attempted = true;
      const collectStartedAt = Date.now();
      deps.progress(mode === 'existing' ? '测试现有入口，记录实际启停时序' : `RW 持续采集中（${durationMs / 1000}秒）`);
      await command(() => mode === 'existing' ? deps.existing(metric) : deps.control(metric, true), '开始采集');
      emit('start-command-returned', { adapterProtocol: deps.snapshot().adapterProtocol });
      const readAt = [...(timing?.readAt ?? config.readAt)];
      let nextRead = 0;
      while (!stopReason && Date.now() - collectStartedAt < durationMs) {
        assertLink();
        const elapsed = Date.now() - collectStartedAt;
        deps.progress(`${config.label}：${Math.min(Math.floor(elapsed / 1000), Math.ceil(durationMs / 1000))}/${Math.ceil(durationMs / 1000)}秒；有效回包 ${report.sampleCount}`);
        if (mode === 'window' && nextRead < readAt.length && elapsed >= readAt[nextRead]) {
          nextRead++;
          await command(() => deps.read(metric), '读取数据');
        } else {
          await delay(Math.min(250, durationMs - elapsed, mode === 'window' && nextRead < readAt.length ? Math.max(1, readAt[nextRead] - elapsed) : 250));
        }
      }
    } catch (error) {
      report.errors.push(message(error));
      emit('failed', { error: message(error) });
    } finally {
      collecting = false;
      collectionEndedAt = Date.now();
      if (attempted) {
        deps.progress('正在停止采集并清理测试，不断开连接');
        try {
          assertLink();
          report.stopWrite = 'pending';
          stopRequestedAt = Date.now();
          report.stopAck = false;
          await command(() => deps.control(metric, false), '停止采集');
          report.stopWrite = 'ok';
          await delay(timing?.drainMs ?? 1500, false);
        } catch (error) { report.stopWrite = 'failed'; report.errors.push(message(error)); }
      }
      try { detach(); } finally { release(); active = false; wake = undefined; }
      report.cancelled = Boolean(stopReason);
      report.stopReason = stopReason;
      report.elapsedMs = Date.now() - startedAt;
      report.collectionMs = report.enabledAtMs != null && report.firstDisableAtMs != null ? report.firstDisableAtMs - report.enabledAtMs : null;
      report.passed = !report.cancelled && !report.errors.length && report.lastValue != null && report.stopWrite === 'ok' && !report.legacyMeasureTx;
      report.conclusion = report.errors.length ? report.errors.join('；') : report.cancelled ? `测试已停止：${stopReason}` :
        report.legacyMeasureTx ? '发现 L19 实时测量报文，请检查协议路由' :
        !report.rwMeasureTx ? '未捕获 RW 测量写入，不能确认命令链路' :
        report.lastValue != null ? 'RW 命令及有效数据回传已打通（不等于医学准确性验证）' :
        report.collectionMs != null && report.collectionMs < 1000 ? '已走 RW，但采集不足1秒即停止；请对比 RW 持续采集测试' :
        report.rxCount > 0 ? '已走 RW 且收到通知，但没有本轮有效指标；检查回包/状态/解析' : '已走 RW 写入，但观察期内未收到通知';
      emit('result', { passed: report.passed, cancelled: report.cancelled, conclusion: report.conclusion,
        actualAdapter: target.adapterProtocol, captureSource: report.captureSource, txCount: report.txCount, rxCount: report.rxCount,
        parsedCount: report.parsedCount, firstValueMs: report.firstValueMs, lastValue: report.lastValue,
        collectionMs: report.collectionMs, stopWrite: report.stopWrite, stopAck: report.stopAck });
      deps.progress(report.conclusion);
    }
    return report;
  };
  return { run, stop };
};
