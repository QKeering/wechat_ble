import type { RwDiagnosticListener } from '@/sdk/ring-ble/rw/diagnostics';
import type { RwDebugSnapshot } from './rwMeasurementDebug';

type Data = Record<string, any>;
export const RW_HISTORY_CHECKS = [
  { key: 0x0201, label: '设备实际时间', kind: 'time' },
  { key: 0x0202, label: '设备时区', kind: 'timezone' },
  { key: 0x0216, label: '自动心率监测', kind: 'monitor' },
  { key: 0x0225, label: '自动血氧监测', kind: 'monitor' },
  { key: 0x026a, label: '自动 HRV 监测', kind: 'monitor' },
  { key: 0x026b, label: '自动压力监测', kind: 'monitor' },
  { key: 0x0505, label: '睡眠历史', kind: 'history' },
  { key: 0x0503, label: '心率历史', kind: 'history' },
  { key: 0x0509, label: '血氧历史', kind: 'history' },
  { key: 0x050a, label: 'HRV 历史', kind: 'history' },
  { key: 0x051a, label: '当前日活动', kind: 'history' },
  { key: 0x0502, label: '活动历史', kind: 'history' }
] as const;
type Check = { key: number; label: string; kind: string; update?: boolean };
export type RwHistoryCheckResult = {
  key: number; label: string; kind: string; status: string; text: string;
  recordCount: number; rawCount: number; elapsedMs: number; evidence?: Data;
};
export type RwHistoryDebugReport = {
  runId: string; startedAt: number; finishedAt?: number; target: RwDebugSnapshot;
  mode: 'readonly-first-block' | 'clock-validation' | 'vendor-clock-validation' | 'date-step-check'; healthUpload: 'not-requested'; historyComplete: false;
  phoneTime?: string; timezoneMinutes?: number;
  captureSource: 'rw-sdk-pipeline'; cancelled: boolean; conclusion: string;
  checks: RwHistoryCheckResult[]; frames: Data[]; errors: string[];
};
export interface Dependencies {
  snapshot: () => RwDebugSnapshot;
  acquire: (ttlMs: number) => () => void;
  prepare?: (active: () => boolean, timeoutMs: number) => Promise<unknown>;
  subscribe: (listener: RwDiagnosticListener) => () => void;
  sendRead: (key: number, active: () => boolean, timeoutMs: number) => Promise<unknown>;
  sendClock?: (key: number, active: () => boolean, timeoutMs: number) => Promise<unknown>;
  event: (event: string, details: Data) => void;
  progress: (text: string) => void;
}
const id = (value: unknown) => String(value || '').trim().toUpperCase();
const errorText = (error: unknown) => error instanceof Error ? error.message : String(error);
const hhmm = (h: number, m: number) => `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}`;

// Show SDK provenance, not an independently guessed device clock. In particular,
// current-day sequence/relative-hour and receive-time dates are phone-derived.
export const describeRwDateRows = (rows: Data[]) => rows.slice(0, 50).map(row => {
  const source = String(row.timestampSource || 'unknown');
  const deviceDerived = ['device', 'jl_device_time', 'device_jl_seconds_since_2000'].includes(source);
  const seconds = Number(row.unixTime);
  const date = Number.isFinite(seconds) && seconds > 0 ? new Date(seconds * 1000) : null;
  const time = date && Number.isFinite(date.getTime()) ? date.toString() : '无有效解析时间';
  const rawTime = row.rawJlTimeSeconds ?? row.rawUnixTime ?? '未提供';
  return {
    source, deviceDerived, rawTime, unixTime: row.unixTime,
    stepCount: row.stepCount, heartRate: row.heartRate ?? row.heartrate,
    text: `${row.stepCount != null ? `步数 ${row.stepCount}` : `心率 ${row.heartRate ?? row.heartrate ?? '--'}`}；原始时间字段 ${rawTime}；SDK 解析时间 ${time}；来源 ${source}；${deviceDerived ? '设备字段换算，仍需核对协议及新旧记录' : '手机推导或来源未确认，不能证明设备日期正确'}`
  };
});

// Describe transport bytes only; metric decoding always comes from the actual
// SDK subscriber. A diagnostic-side parser must not conceal SDK parse failures.
export const describeHistoryFrame = (value: ArrayBuffer) => {
  const bytes = new Uint8Array(value);
  const declaredLength = bytes.length >= 4 ? ((bytes[2] << 8) | bytes[3]) : 0;
  return {
    key: bytes.length >= 9 && bytes[0] === 0xab ? (bytes[6] << 8) | bytes[7] : null,
    flag: bytes[8], op: bytes[1], length: bytes.length,
    complete: bytes[0] === 0xab && declaredLength >= 3 && bytes.length === declaredLength + 6,
    payloadLength: Math.max(0, declaredLength - 3),
    hex: Array.from(bytes.slice(0, 240), b => b.toString(16).padStart(2, '0')).join(''),
    hexTruncated: bytes.length > 240
  };
};

// Diagnostic evidence only: vendor APP decodes the first 051A block's header
// as local seconds since 2000. Never feed this candidate into health records.
export const describeRwClockSample = (raw: Data[]) => {
  const frame = raw.find(item => item.complete && item.op === 0x11 && item.flag === 0x10 &&
    item.key === 0x051a && item.payloadLength >= 16 && item.payloadLength % 16 === 0);
  if (!frame || !Number.isFinite(frame.receivedAt)) return undefined;
  const rawSeconds = Number.parseInt(frame.hex.slice(18, 26), 16);
  if (!Number.isFinite(rawSeconds) || rawSeconds === 0) return undefined;
  const times = Array.from({ length: Math.min(frame.payloadLength / 16, Math.floor((frame.hex.length - 18) / 32)) },
    (_, index) => Number.parseInt(frame.hex.slice(18 + index * 32, 26 + index * 32), 16));
  // Hourly continuation records have whole-hour timestamps progressing by 3600.
  // A summary header is followed by the midnight detail for that same day.
  const hourly = times.length >= 2 && times.every((time, index) => time % 3600 === 0 && (!index || time - times[index - 1] === 3600));
  const header = !hourly && times.length >= 2 && times[1] % 86400 === 0 &&
    rawSeconds >= times[1] && rawSeconds < times[1] + 86400;
  const blockKind = hourly ? 'hourly-continuation' : header ? 'summary-header' : 'unknown';
  const timezoneMinutes = -new Date(frame.receivedAt).getTimezoneOffset();
  const candidateTimestamp = (rawSeconds + 946684800 - timezoneMinutes * 60) * 1000;
  const driftSeconds = Math.round((candidateTimestamp - frame.receivedAt) / 1000);
  return { rawSeconds, rawHex: frame.hex.slice(18, 26), candidateTimestamp,
    candidateTime: new Date(candidateTimestamp).toString(), receivedAt: frame.receivedAt,
    timezoneMinutes, driftSeconds, blockKind, consistent: header && Math.abs(driftSeconds) <= 120,
    note: '按厂家 APP 首块汇总时间格式换算；可能为缓存或续块，不能单独证明当前时钟或设备时区正确' };
};

export const summarizeRwHistoryCheck = (check: Check, raw: Data[], parsed: Data[], elapsedMs: number): RwHistoryCheckResult => {
  const result: RwHistoryCheckResult = { ...check, status: 'timeout', text: '超时：未收到对应回包', recordCount: 0, rawCount: raw.length, elapsedMs };
  const set = (status: string, text: string, evidence?: Data) => ({ ...result, status, text, evidence });
  if (check.update) return raw.some(frame => frame.complete && frame.op === 0x11 && frame.flag === 0)
    ? set('ack-only', '收到写入回执；仍需读回验证，不能证明校时成功')
    : set('unconfirmed', '已尝试写入，未收到确认回执；请查看报告');
  const reads = raw.filter(frame => frame.complete && frame.op === 0x11 && frame.flag === 0x10);
  const records = parsed.filter(record => record.flag === 0x10 && record.protocol === 'rw');
  if (check.kind === 'time') {
    const time = records.find(record => record.type === 'device_time' && Number.isFinite(record.deviceTimestamp));
    if (time && reads.some(frame => frame.payloadLength >= 6)) {
      // Never use parsed.timestamp: it is the phone's receive time even for ACKs.
      const fields = time.deviceTimeFields;
      const receivedAt = Number(time.receivedAt);
      const date = new Date(time.deviceTimestamp);
      const rawDate = time.data;
      if (!fields || fields.month !== date.getMonth() + 1 || fields.day !== date.getDate() ||
          fields.hour !== date.getHours() || fields.minute !== date.getMinutes() || fields.second !== date.getSeconds() ||
          fields.year !== date.getFullYear() || !Number.isFinite(receivedAt) || !Array.isArray(rawDate) ||
          rawDate[1] < 1 || rawDate[1] > 12 || rawDate[2] < 1 || rawDate[2] > 31) return set('invalid', '时间字段无效，无法校验');
      const driftSeconds = Math.round((time.deviceTimestamp - receivedAt) / 1000);
      return set(Math.abs(driftSeconds) <= 120 ? 'verified' : 'mismatch',
        `${fields.year}-${String(fields.month).padStart(2, '0')}-${String(fields.day).padStart(2, '0')} ${hhmm(fields.hour, fields.minute)}；与手机差 ${driftSeconds} 秒`,
        { deviceTimeFields: fields, deviceTimestamp: time.deviceTimestamp, receivedAt, driftSeconds });
    }
  } else if (check.kind === 'timezone') {
    // Keep the vendor's raw encoding, rather than treating a timezone ACK or
    // the quarter-hour encoded byte as a verified hour offset.
    if (reads.some(frame => frame.payloadLength >= 2)) return set('readback', '收到时区原始配置，编码见报告（未换算验证）', { raw: reads.map(frame => frame.hex) });
  } else if (check.kind === 'monitor') {
    const config = records.find(record => record.type === 'rw_health_monitoring');
    if (config && reads.some(frame => frame.payloadLength >= 6)) {
      const evidence = { enabled: config.enabled, startHour: config.startHour, startMinute: config.startMinute,
        endHour: config.endHour, endMinute: config.endMinute, intervalMinutes: config.interval };
      if (config.enabled === false) return set('disabled', '未开启自动监测', evidence);
      if (typeof config.enabled !== 'boolean' || !Number.isInteger(config.interval) || config.interval <= 0 ||
          ![config.startHour, config.endHour].every(h => Number.isInteger(h) && h >= 0 && h <= 23) ||
          ![config.startMinute, config.endMinute].every(m => Number.isInteger(m) && m >= 0 && m <= 59)) return set('invalid', '监测配置字段无效', evidence);
      return set(config.enabled ? 'readback' : 'disabled',
        `${config.enabled ? '已开启' : '未开启'}；${hhmm(config.startHour, config.startMinute)}–${hhmm(config.endHour, config.endMinute)}；每 ${config.interval} 分钟`, evidence);
    }
  } else {
    const payloads = reads.filter(frame => frame.payloadLength > 0);
    const history = records.filter(record => record.type === 'rw_health_data');
    const rows = history.flatMap(record => Array.isArray(record.records) ? record.records : []);
    // A repeated identical notification is one block, not extra history records.
    const unique = [...new Map(rows.map(record => [JSON.stringify(record), record])).values()];
    result.recordCount = unique.length;
    if (payloads.length && unique.length) return set('records', `收到首块，解析 ${unique.length} 条（未取全、未上传）`, {
      records: unique.slice(0, 2), timestampSources: [...new Set(unique.map(record => record.timestampSource).filter(Boolean))]
    });
    if (payloads.length) return set(history.some(record => record.value != null) ? 'value-only' : 'unparsed-payload',
      history.some(record => record.value != null) ? '有单次值，但没有历史记录' : '原始包有内容，尚未形成记录（可能需后续分片）', { parsedTypes: records.map(record => record.type) });
    if (reads.length) return set('empty', '设备返回空包；本次没有历史记录');
  }
  if (reads.some(frame => frame.payloadLength > 0)) return set('unparsed-payload', '原始包有内容，但 SDK 未解析出有效配置');
  if (raw.some(frame => !frame.complete)) return set('incomplete-frame', '收到不完整帧；不能判定为没有数据');
  if (raw.length) return set('ack-only', '仅收到回执，未读回有效内容');
  return result;
};

export const createRwHistoryDiagnostic = (deps: Dependencies) => {
  let running = false;
  let cancel: ((reason: string) => void) | undefined;
  const stop = (reason = '用户停止') => cancel?.(reason);
  const run = async (timing = { replyMs: 2000, writeMs: 2500, totalMs: 40000 }, mode: boolean | 'date-step-check' | 'vendor-clock-validation' = false) => {
    const vendorClock = mode === 'vendor-clock-validation';
    const clock = mode === true || vendorClock;
    const dateCheck = mode === 'date-step-check';
    if (running) throw new Error('历史检查仍在进行中');
    running = true;
    const startedAt = Date.now();
    const target = deps.snapshot();
    const report: RwHistoryDebugReport = { runId: `rw-history-${startedAt}`, startedAt, target,
      mode: vendorClock ? 'vendor-clock-validation' : clock ? 'clock-validation' : dateCheck ? 'date-step-check' : 'readonly-first-block', healthUpload: 'not-requested', historyComplete: false,
      phoneTime: new Date(startedAt).toString(), timezoneMinutes: -new Date(startedAt).getTimezoneOffset(),
      captureSource: 'rw-sdk-pipeline', cancelled: false, conclusion: '', checks: [], frames: [], errors: [] };
    let release = () => {};
    let detach = () => {};
    let reason = '';
    let wake: (() => void) | undefined;
    let current: { key: number; sent: boolean; raw: Data[]; parsed: Data[] } | undefined;
    const deadline = startedAt + timing.totalMs;
    const emit = (event: string, details: Data) => deps.event(event, { runId: report.runId, deviceId: target.deviceId,
      deviceMac: target.mac, startedAt, ...details });
    const active = () => {
      const now = deps.snapshot();
      return !reason && Date.now() < deadline && now.connected && now.notifyEnabled &&
        id(now.deviceId) === id(target.deviceId) && id(now.mac) === id(target.mac) &&
        now.adapterProtocol === 'rw' && now.resolvedProtocol === 'rw';
    };
    cancel = text => { reason = text; report.cancelled = true; wake?.(); };
    const delay = (ms: number) => new Promise<void>(resolve => {
      const finish = () => { clearTimeout(timer); if (wake === finish) wake = undefined; resolve(); };
      const timer = setTimeout(finish, Math.max(0, Math.min(ms, deadline - Date.now())));
      wake = finish;
      if (!active()) finish();
    });
    try {
      if (!target.namedRw || target.resolvedProtocol !== 'rw' || target.adapterProtocol !== 'rw' ||
          !target.deviceId || !target.mac || !active()) throw new Error('请先正常连接 SY / RW 设备；本测试不连接、不切换协议');
      release = deps.acquire(timing.totalMs + 5000);
      if (deps.prepare) {
        deps.progress('正在核实实际连接与 RW 通知监听，不断开设备');
        emit('prepare-start', { mode: report.mode });
        const ready = await deps.prepare(active, Math.min(4000, deadline - Date.now()));
        if (!active()) throw new Error(reason || '通知准备期间连接变化或检查超时');
        emit('prepare-ready', { ready });
      }
      detach = deps.subscribe(event => {
        if (!active() || !current) return;
        if (event.type === 'unavailable' || event.type === 'error') {
          if (id(event.deviceId) !== id(target.deviceId)) return;
          if (event.type === 'unavailable') stop('设备连接已断开');
          else { report.errors.push(`${event.stage}: ${event.message}`); emit('pipeline-error', { stage: event.stage, message: event.message }); }
          return;
        }
        if (event.type === 'parsed') {
          if (current.sent && id(event.record.deviceId) === id(target.deviceId) && event.record.protocol === 'rw' &&
              event.record.key === current.key && current.parsed.length < 80) current.parsed.push(event.record);
          return;
        }
        if (id(event.packet.deviceId) !== id(target.deviceId)) return;
        const frame = describeHistoryFrame(event.packet.value);
        if (frame.key !== current.key) return;
        if (event.type === 'tx') current.sent = true;
        if (!current.sent) return;
        const evidence = { ...frame, direction: event.type, elapsedMs: Date.now() - startedAt };
        if (report.frames.length < 80) { report.frames.push(evidence); emit('frame', evidence); }
        if (event.type === 'rx' && current.raw.length < 40) current.raw.push({ ...frame, receivedAt: Date.now() });
      });
      emit('start', { target, mode: report.mode, phoneTime: report.phoneTime, timezoneMinutes: report.timezoneMinutes, healthUpload: report.healthUpload });
      const clockChecks: Check[] = [
        { key: 0x051a, kind: 'clock-sample', label: '校时前：活动包原始时间' },
        ...RW_HISTORY_CHECKS.slice(0, 2).map(item => ({ ...item, label: `校时前：${item.label}` })),
        { key: 0x0202, kind: 'timezone', label: '写入手机时区', update: true },
        { key: 0x0201, kind: 'time', label: '写入手机时间', update: true },
        ...RW_HISTORY_CHECKS.slice(0, 2).map(item => ({ ...item, label: `校时后：${item.label}` })),
        { key: 0x051a, kind: 'clock-sample', label: '校时后：活动包时间交叉核对' },
        { key: 0x051a, kind: 'clock-sample', label: '校时后：活动包时间再次核对' }
      ];
      const vendorClockChecks: Check[] = [
        { key: 0x051a, kind: 'clock-sample', label: '校时前：活动包原始时间' },
        { key: 0x0202, kind: 'timezone', label: '厂家顺序：写入手机时区并等待回执', update: true },
        { key: 0x0201, kind: 'time', label: '厂家顺序：写入手机时间并等待回执', update: true },
        { key: 0x020e, kind: 'time-format', label: '厂家顺序：写入24小时制并等待回执', update: true },
        { key: 0x051a, kind: 'clock-sample', label: '校时后：活动包时间交叉核对' },
        { key: 0x051a, kind: 'clock-sample', label: '校时后：活动包时间再次核对' }
      ];
      const checks: readonly Check[] = vendorClock ? vendorClockChecks : clock ? clockChecks : dateCheck ? [
        { key: 0x051a, label: '当前日步数原始包（首块）', kind: 'history' },
        { key: 0x0503, label: '心率历史时间核对（首块）', kind: 'history' }
      ] : RW_HISTORY_CHECKS;
      for (const [index, check] of checks.entries()) {
        if (!active()) throw new Error(reason || '连接变化或检查总时限已到');
        deps.progress(`检查 ${index + 1}/${checks.length}：${check.label}`);
        current = { key: check.key, sent: false, raw: [], parsed: [] };
        const request = current;
        const itemStart = Date.now();
        let writeError = '';
        let writeDone = false;
        let requestActive = true;
        // Guarded writes cannot start later from the SDK queue after cancellation.
        const write = Promise.resolve().then(() => {
          const send = check.update ? deps.sendClock : deps.sendRead;
          if (!send) throw new Error('当前版本不支持安全校时');
          return send(check.key, () => requestActive && active(), Math.min(timing.writeMs, deadline - Date.now()));
        })
          .catch(error => { writeError = errorText(error); }).finally(() => { writeDone = true; wake?.(); });
        await delay(Math.min(timing.writeMs, deadline - Date.now()));
        if (!writeDone) { requestActive = false; throw new Error(reason || '诊断读取写入超时，已停止后续命令'); }
        await write;
        if (!active()) { requestActive = false; throw new Error(reason || '连接变化或检查总时限已到'); }
        if (writeError) {
          requestActive = false;
          throw new Error(`${check.label}写入失败：${writeError}`);
        }
        // An immediate ACK/empty packet must not hide a delayed payload.
        await delay(timing.replyMs);
        requestActive = false;
        if (!active()) throw new Error(reason || '连接变化或检查总时限已到');
        const result = summarizeRwHistoryCheck(check, request.raw, request.parsed, Date.now() - itemStart);
        if (check.kind === 'clock-sample') {
          const sample = describeRwClockSample(request.raw);
          result.evidence = { sample, rawFrames: request.raw };
          if (sample) {
            result.status = sample.blockKind === 'summary-header' ? (sample.consistent ? 'time-consistent' : 'time-inconsistent') : 'not-clock-sample';
            result.text = sample.blockKind === 'summary-header'
              ? `活动汇总时间 ${sample.candidateTime}；与手机差 ${sample.driftSeconds} 秒；${sample.consistent ? '时间接近' : '时间不一致'}（活动包交叉证据）`
              : `${sample.blockKind === 'hourly-continuation' ? '小时明细续块' : '尚未识别为汇总首块'}：${sample.candidateTime}；不作为当前时钟采样，不判为校时失败`;
          } else result.text += '；没有可交叉核对的活动包时间';
        }
        if (dateCheck) {
          const health = request.parsed.filter(row => row.protocol === 'rw' && row.flag === 0x10 && row.type === 'rw_health_data');
          const rows = [...new Map(health.flatMap(row => Array.isArray(row.records) ? row.records : [])
            .map(row => [JSON.stringify(row), row])).values()];
          result.evidence = { ...result.evidence, dateRows: describeRwDateRows(rows),
            sdkValues: health.map(row => row.value), records: rows.slice(0, 50), recordsTruncated: rows.length > 50,
            rawFrames: request.raw.map(frame => ({ hex: frame.hex, truncated: frame.hexTruncated })),
            note: '仅首块，不求和为今日总步数；历史旧日期不等于当前时钟错误；未核对首页缓存或上传' };
          if (!rows.length) result.text += '；没有可核对的记录时间，不能据此判断校时失败';
        }
        report.checks.push(result);
        emit('item', result);
        if (vendorClock && check.update && result.status !== 'ack-only') {
          throw new Error(`${check.label}：未收到对应写入回执，已停止后续命令；不能确认设备是否执行`);
        }
      }
      if (dateCheck) {
        report.conclusion = '只读核对结束：请复制报告并附上首页今日/昨日步数。手机推导日期不能证明设备已校时；旧历史也不能单独证明时钟错误。仅首块，未取全、未删除、未上传健康数据。';
      } else if (clock) {
        const samples = report.checks.filter(item => item.kind === 'clock-sample').slice(1)
          .filter(item => item.evidence?.sample?.blockKind === 'summary-header');
        const a = samples[0]?.evidence?.sample;
        const b = samples[1]?.evidence?.sample;
        const advances = a && b && b.rawSeconds > a.rawSeconds &&
          Math.abs((b.rawSeconds - a.rawSeconds) - (b.receivedAt - a.receivedAt) / 1000) <= 3;
        report.conclusion = a?.consistent && !b
          ? '校时后活动汇总时间与手机接近，已取得校时生效的交叉证据；小时续块不参与时钟比较。尚未验证持续推进或独立时区读回。'
          : a?.consistent && b?.consistent
          ? `校时后两次活动包时间与手机接近；${advances ? '时间正常推进' : '尚未确认时间推进，可能返回缓存'}。这属于交叉证据，实际时钟及设备时区仍以读回为准。`
          : '校时已尝试，活动包时间尚未交叉验证通过；空回执不等于校时失败，异常时间也可能来自缓存/续块。请复制报告。';
      } else {
      const sleep = report.checks.find(check => check.key === 0x0505)!;
      report.conclusion = sleep.status === 'records' ? '读到睡眠首块；尚未取全、尚未验证上传，请返回首页同步'
        : sleep.status === 'empty' ? '睡眠返回空包；需结合监测配置继续排查，不能视为同步成功'
        : `睡眠未验证：${sleep.text}`;
      }
      if (report.errors.length) report.conclusion = `SDK 接收链路出现异常；${report.conclusion}`;
    } catch (error) {
      const text = errorText(error);
      report.errors.push(text);
      report.conclusion = `检查未完成：${text}`;
      emit('failed', { message: text, cancelled: report.cancelled });
    } finally {
      reason ||= 'finished';
      wake?.();
      current = undefined;
      detach();
      release();
      report.finishedAt = Date.now();
      cancel = undefined;
      running = false;
      // Keep this summary compact enough for backend log truncation limits.
      emit('result', { conclusion: report.conclusion, cancelled: report.cancelled, healthUpload: report.healthUpload,
        historyComplete: false, elapsedMs: report.finishedAt - startedAt,
        checks: report.checks.map(({ key, status, recordCount }) => ({ key, status, recordCount })) });
      deps.progress(report.conclusion);
    }
    return report;
  };
  return { run, stop };
};
