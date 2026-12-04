import { parseRwRingData } from '@/sdk/ring-ble/rw/parser';
import { buildRwKeyCommand } from '@/sdk/ring-ble/rw/protocol';
import { describeHistoryFrame, describeRwDateRows, type Dependencies } from './rwHistoryDebug';

type Data = Record<string, any>;
export const createRwHeartHistoryDiagnostic = (deps: Dependencies & {
  backup: (report: Data) => string;
  finish: (active: () => boolean, timeoutMs: number) => Promise<unknown>;
  update: (report: Data) => void;
}) => {
  let running = false;
  let cancel: (() => void) | undefined;
  let approve: (() => void) | undefined;
  const stop = () => cancel?.();
  const confirm = () => approve?.();
  const run = async (timing = { totalMs: 60000, replyMs: 2000, writeMs: 2500, confirmMs: 15000, maxReads: 16 }) => {
    if (running) throw new Error('心率历史测试正在进行');
    running = true;
    const target = deps.snapshot();
    const startedAt = Date.now();
    const deadline = startedAt + timing.totalMs;
    const report: Data = { runId: `rw-heart-history-${startedAt}`, target, startedAt,
      phoneTime: new Date().toString(), timezoneMinutes: -new Date().getTimezoneOffset(),
      frames: [], records: [], dateRows: [], readCount: 0, endedWithEmpty: false,
      backupKey: '', backupStatus: 'not-saved', finishStatus: 'not-requested',
      healthUpload: 'not-requested', backendBackup: 'not-confirmed', errors: [], awaitingConfirmation: false };
    let stopped = false, approved = false;
    let detach = () => {}, release = () => {};
    let request: { sent: boolean; flag: number; packets: Data[] } | undefined;
    let wake: (() => void) | undefined;
    const seen = new Set<string>();
    const parts: number[] = [];
    const active = () => {
      const now = deps.snapshot();
      return !stopped && Date.now() < deadline && now.connected && now.notifyEnabled &&
        now.deviceId === target.deviceId && now.mac === target.mac && now.adapterProtocol === 'rw' && now.resolvedProtocol === 'rw';
    };
    const publish = () => deps.update({ ...report, frames: [...report.frames], records: [...report.records] });
    const delay = (ms: number) => new Promise<void>(resolve => {
      const done = () => { clearTimeout(timer); if (wake === done) wake = undefined; resolve(); };
      const timer = setTimeout(done, Math.max(0, Math.min(ms, deadline - Date.now())));
      wake = done;
      if (!active()) done();
    });
    cancel = () => { stopped = true; wake?.(); };
    const save = () => {
      report.backupKey = deps.backup(report);
      if (!report.backupKey) throw new Error('原始报告备份失败');
      report.backupStatus = 'local-verified';
    };
    const exchange = async (flag: number) => {
      if (!active()) throw new Error('测试取消、连接变化或总超时');
      request = { sent: false, flag, packets: [] };
      const current = request;
      let pending = true, failure: unknown;
      let valid = true;
      const write = (flag === 0x10 ? deps.sendRead(0x0503, () => valid && active(), timing.writeMs)
        : deps.finish(() => valid && active(), timing.writeMs))
        .catch(error => { failure = error; }).finally(() => { pending = false; wake?.(); });
      await delay(timing.writeMs);
      if (pending || !active()) { valid = false; throw new Error('写入超时或测试已停止'); }
      await write;
      if (failure) { valid = false; throw failure; }
      await delay(timing.replyMs);
      valid = false;
      if (!active()) throw new Error('测试取消、连接变化或总超时');
      if (!current.packets.length) throw new Error('未收到心率历史对应回包，超时；未收尾');
      return current.packets;
    };
    try {
      if (!target.namedRw || !active()) throw new Error('请先正常连接 RW 设备');
      release = deps.acquire(timing.totalMs + 5000);
      await deps.prepare?.(active, Math.min(4000, timing.totalMs));
      if (!active()) throw new Error('连接准备失败或已取消');
      detach = deps.subscribe(event => {
        if (!active() || !request) return;
        if (event.type === 'error' || event.type === 'unavailable') {
          if (event.deviceId === target.deviceId) { report.errors.push(event.type === 'error' ? event.message : event.reason); stop(); }
          return;
        }
        if (event.type === 'parsed' || event.packet.deviceId !== target.deviceId) return;
        const bytes = new Uint8Array(event.packet.value);
        const frame = describeHistoryFrame(event.packet.value);
        if (frame.key !== 0x0503) return;
        if (event.type === 'tx' && frame.flag === request.flag) request.sent = true;
        if (!request.sent) return;
        if (bytes.length > 4096 || report.frames.length >= 100) { report.errors.push('报文超过备份上限，停止且禁止收尾'); stop(); return; }
        const full = { ...frame, hex: Array.from(bytes, b => b.toString(16).padStart(2, '0')).join(''),
          hexTruncated: false, direction: event.type, elapsedMs: Date.now() - startedAt };
        report.frames.push(full);
        if (event.type === 'rx' && frame.flag === request.flag) request.packets.push(full);
      });
      for (let index = 0; index < timing.maxReads; index++) {
        deps.progress(`心率历史：读取第 ${index + 1} 包（不删除）`);
        const packets = await exchange(0x10);
        report.readCount++;
        let added = false;
        for (const packet of packets) {
          if (!packet.complete || packet.op !== 0x11) throw new Error('心率历史帧不完整，禁止收尾');
          if (!packet.payloadLength) { report.endedWithEmpty = true; continue; }
          if (seen.has(packet.hex)) continue;
          seen.add(packet.hex); added = true;
          parts.push(...(packet.hex.slice(18).match(/../g) || []).map((byte: string) => parseInt(byte, 16)));
          if (parts.length > 32000) throw new Error('历史缓冲超过上限，禁止收尾');
        }
        // Same parser as the SDK, but run after concatenation (vendor GET_GET_DEL).
        const joined = buildRwKeyCommand(Uint8Array.from([0x05, 0x03, 0x10, ...parts]));
        joined[1] = 0x11;
        const parsed = parseRwRingData(joined);
        report.records = Array.isArray(parsed?.records) ? parsed.records : [];
        report.dateRows = describeRwDateRows(report.records);
        report.assembledPayloadHex = parts.map(byte => byte.toString(16).padStart(2, '0')).join('');
        save(); publish();
        if (report.endedWithEmpty) break;
        if (!added) throw new Error('重复返回同一包，已停止循环；未收尾');
      }
      if (!report.endedWithEmpty) throw new Error('达到读取包数上限，未读到空包；禁止收尾');
      report.conclusion = parts.length ? `读取到空包，拼接解析 ${report.records.length} 条；健康数据未上传`
        : '首包为空，未收到心率历史记录；不能认定校时失败';
      if (parts.length && !report.records.length) throw new Error('收到原始数据但拼接解析无有效记录；已备份，禁止收尾');
      save();
      report.awaitingConfirmation = true;
      report.finishStatus = 'awaiting-confirmation';
      approve = () => { if (active()) { approved = true; wake?.(); } };
      deps.progress('原始报告已在本机备份并校验。15秒内可单独确认 DELETE 收尾；可能清除设备心率历史，不代表上传成功。');
      publish();
      await delay(timing.confirmMs);
      report.awaitingConfirmation = false; approve = undefined;
      if (approved && active()) {
        save(); // A failed persistence check must never be followed by DELETE.
        report.finishStatus = 'sent-unconfirmed';
        const ack = await exchange(0x30);
        if (!ack.some(frame => frame.complete && frame.op === 0x11 && frame.payloadLength === 0)) throw new Error('未收到有效 DELETE 收尾回执');
        report.finishStatus = 'acknowledged';
        report.conclusion += '；已确认执行厂家 DELETE 收尾';
      } else {
        report.finishStatus = 'skipped';
        report.conclusion += '；未确认收尾，未发送 DELETE';
      }
    } catch (error) {
      report.errors.push(error instanceof Error ? error.message : String(error));
      report.conclusion = `心率历史测试未完成：${report.errors[report.errors.length - 1]}`;
    } finally {
      stopped = true; wake?.(); approve = undefined; cancel = undefined;
      report.awaitingConfirmation = false; report.finishedAt = Date.now();
      try { save(); } catch { report.backupStatus = 'failed'; }
      detach(); release(); running = false;
      publish(); deps.progress(report.conclusion);
      deps.event('heart-history-result', { runId: report.runId, deviceMac: target.mac,
        readCount: report.readCount, records: report.records.length, endedWithEmpty: report.endedWithEmpty,
        backupStatus: report.backupStatus, finishStatus: report.finishStatus, conclusion: report.conclusion });
    }
    return report;
  };
  return { run, stop, confirm };
};
