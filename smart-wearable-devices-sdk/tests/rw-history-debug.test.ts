import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { ref } from 'vue';
import { createRwRingAdapter } from '../src/sdk/ring-ble/rw/adapter';
import { subscribeRwDiagnostics, RW_DIAGNOSTIC_READ_KEYS } from '../src/sdk/ring-ble/rw/diagnostics';
import { buildRwKeyCommand, parseRwKeyFrame } from '../src/sdk/ring-ble/rw/protocol';
import { createRwHistoryDiagnostic, RW_HISTORY_CHECKS, describeRwDateRows, describeRwClockSample } from '../src/pagesA/mines/rwHistoryDebug';
import { createRwHeartHistoryDiagnostic } from '../src/pagesA/mines/rwHeartHistoryDebug';
import { runRwHistoryPreflight } from '../src/sdk/ring-ble/rw/history';

const device = { deviceId: '46:00:00:00:12:D9', mac: '46:00:00:00:12:D9', name: 'SY15-A', protocol: 'rw' as const,
  serviceId: '0000A00A-0000-1000-8000-00805F9B34FB', cmdCharId: '0000B002-0000-1000-8000-00805F9B34FB',
  dataCharId: '0000B003-0000-1000-8000-00805F9B34FB', notifyEnabled: true };
let notify: ((event: any) => void) | undefined;
let registers = 0, removals = 0, closes = 0, locks = 0, runtimeDisconnected = 0;
let connected = true, l19 = false, dispatchThrows = false, silent = false, writeFails = false;
let physicalConnected = true, holdConnectionQuery = false, notifyFails = false;
let heldConnectionQuery: any;
let notifyEnables = 0;
let heartPackets: number[][] | null = null;
let delayedSleep = false, badPayload = false, ackTime = true, disabledMonitor = false;
let missingClockAck = 0;
let heldWrite: any;
let holdNextWrite = false;
const writes: any[] = [];
const business: any[] = [];
const events: any[] = [];
const timers = new Set<ReturnType<typeof setTimeout>>();
const packet = (key: number, data: number[] = [], flag = 0x10) => {
  const bytes = buildRwKeyCommand(Uint8Array.from([key >> 8, key & 255, flag, ...data]));
  bytes[1] = 0x11;
  return bytes;
};
const emit = (bytes: Uint8Array, targetId = device.deviceId) => notify?.({ deviceId: targetId,
  serviceId: device.serviceId, characteristicId: device.dataCharId, value: bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.length) });
const later = (fn: () => void, ms = 3) => {
  const timer = setTimeout(() => { timers.delete(timer); fn(); }, ms); timers.add(timer);
};
(globalThis as any).uni = {
  getStorageSync: () => undefined, setStorageSync: () => {},
  getSystemInfoSync: () => ({ platform: 'android' }),
  onBLECharacteristicValueChange: (callback: any) => { registers++; notify = callback; },
  offBLECharacteristicValueChange: () => { removals++; },
  closeBLEConnection: () => { closes++; },
  getConnectedBluetoothDevices: (options: any) => {
    if (holdConnectionQuery) { heldConnectionQuery = options; return; }
    options.success({ devices: physicalConnected ? [device] : [] });
  },
  notifyBLECharacteristicValueChange: (options: any) => {
    notifyEnables++;
    assert.equal(options.state, true);
    if (notifyFails) options.fail(new Error('notify failed'));
    else options.success({});
  },
  writeBLECharacteristicValue: (options: any) => {
    const frame = parseRwKeyFrame(new Uint8Array(options.value))!;
    writes.push(frame);
    if (holdNextWrite) { holdNextWrite = false; heldWrite = options; return; }
    if (writeFails) { options.fail(new Error('simulated write failure')); return; }
    options.success({});
    if (silent) return;
    if (frame.key === 0x0503 && heartPackets) {
      emit(packet(frame.key, frame.flag === 0x30 ? [] : heartPackets.shift() || [], frame.flag));
      return;
    }
    if (frame.flag === 0 && [0x0201, 0x0202, 0x020e].includes(frame.key)) {
      if (frame.key !== missingClockAck) emit(packet(frame.key, [], 0));
      return;
    }
    if (frame.key === 0x0201) {
      if (ackTime) emit(packet(frame.key, [], 0));
      else {
        const d = new Date();
        emit(packet(frame.key, [d.getFullYear() - 2000, d.getMonth() + 1, d.getDate(), d.getHours(), d.getMinutes(), d.getSeconds()]));
      }
    } else if (frame.key === 0x0202) emit(packet(frame.key, [32, 2]));
    else if ([0x0216, 0x0225, 0x026a, 0x026b].includes(frame.key)) {
      emit(packet(frame.key, disabledMonitor ? [0, 0, 0, 23, 59, 0] : [1, 0, 0, 23, 59, 60]));
    } else if (frame.key === 0x051a) {
      emit(Uint8Array.from(Buffer.from('ab1100230d99051a1001502e880000074b000a2e0c00e876a001502e80000005c0000806a100b74800', 'hex')));
    } else {
      emit(packet(frame.key));
      if (frame.key === 0x0505 && delayedSleep) later(() => {
        const sleep = packet(0x0505, Array.from(Buffer.from('2e2221701100002e2225a80100002e22283c0200002e222ff8010000', 'hex')));
        emit(sleep); emit(sleep);
      });
      if (frame.key === 0x0505 && badPayload) later(() => emit(packet(frame.key, [255])));
    }
  }
};
const adapter = createRwRingAdapter({ devices: ref([]), isScanning: ref(false) }, {
  getDeviceInfo: () => ({ ...device, name: l19 ? 'QKeer L19' : device.name }),
  onParsedData: record => { if (dispatchThrows) throw new Error('delivery failed'); business.push(record); },
  onDisconnected: () => { runtimeDisconnected++; }
});
adapter.setupDataListener();
const native = notify;
const snapshot = () => ({ ...device, connected, namedRw: !l19, declaredProtocol: 'rw', boundProtocol: 'rw',
  resolvedProtocol: l19 ? 'legacy' : 'rw', adapterProtocol: 'rw', compatAdapterProtocol: 'rw' });
const runner = createRwHistoryDiagnostic({ snapshot,
  prepare: (active, timeoutMs) => adapter.prepareRwDiagnostics(active, timeoutMs),
  acquire: () => { assert.equal(locks, 0); locks++; return () => { locks--; }; },
  subscribe: listener => subscribeRwDiagnostics(adapter, listener),
  sendRead: (key, active, timeoutMs) => adapter.sendRwDiagnosticRead(key, active, timeoutMs),
  sendClock: (key, active, timeoutMs) => adapter.sendRwDiagnosticClock(key, active, timeoutMs),
  event: (event, data) => events.push({ event, ...data }), progress: () => {}
});
const timing = { replyMs: 12, writeMs: 80, totalMs: 1500 };
const clean = () => { assert.equal(locks, 0); assert.equal(registers, 1); assert.equal(removals, 0);
  assert.equal(closes, 0); assert.equal(runtimeDisconnected, 0); assert.equal(notify, native); };

for (let i = 0; i < 2; i++) {
  const report = await runner.run(timing);
  assert.equal(report.checks.length, RW_HISTORY_CHECKS.length, JSON.stringify(report));
  assert.equal(report.checks.find(c => c.key === 0x0201)?.status, 'ack-only');
  assert.equal(report.checks.find(c => c.key === 0x0505)?.status, 'empty');
  assert.equal(report.checks.find(c => c.key === 0x051a)?.recordCount, 0); // Invalid device clock: raw evidence only.
  assert.equal(report.healthUpload, 'not-requested');
  assert.equal(report.historyComplete, false);
  assert.match(report.conclusion, /不能视为同步成功/);
  clean();
}
assert(writes.every(frame => frame.flag === 0x10 && frame.data.length === 0 &&
  (RW_DIAGNOSTIC_READ_KEYS as readonly number[]).includes(frame.key)));
assert(events.some(event => event.event === 'result' && event.deviceMac === device.mac && event.startedAt));
console.log('Actual SDK pipeline: D9 empty packets and invalid-clock steps withheld, repeat test, READ-only writes: PASS');

ackTime = false; delayedSleep = true;
const delayed = await runner.run(timing);
assert.equal(delayed.checks[0].status, 'verified', JSON.stringify(delayed.checks[0]));
assert.equal(delayed.checks.find(c => c.key === 0x0505)?.status, 'records', JSON.stringify(delayed));
assert.equal(delayed.checks.find(c => c.key === 0x0505)?.recordCount, 3, 'three decoded segments, not six from duplicate notification');
assert.match(delayed.conclusion, /尚未取全/);
delayedSleep = false; disabledMonitor = true; badPayload = true;
const invalid = await runner.run(timing);
assert.equal(invalid.checks.find(c => c.key === 0x0216)?.status, 'disabled');
assert.equal(invalid.checks.find(c => c.key === 0x0505)?.status, 'unparsed-payload');
disabledMonitor = false; badPayload = false;
console.log('Clock ACK is not clock verification; delayed payload, disabled monitor, undecoded payload: PASS');

silent = true;
const noReply = await runner.run({ ...timing, replyMs: 2 });
assert(noReply.checks.every(c => c.status === 'timeout'));
const cancelling = runner.run(timing);
later(() => runner.stop('用户停止'));
assert.equal((await cancelling).cancelled, true);
clean();
const countAfterCancel = writes.length;
emit(packet(0x0505, [1, 2, 3]));
await new Promise(resolve => setTimeout(resolve, 20));
assert.equal(writes.length, countAfterCancel);
const disconnecting = runner.run(timing);
later(() => { connected = false; });
assert.match((await disconnecting).conclusion, /连接变化/);
connected = true;
const deadline = await runner.run({ replyMs: 100, writeMs: 50, totalMs: 10 });
assert.match(deadline.conclusion, /总时限/);
clean();

// A queued write must not execute after the cancelled diagnostic releases its lock.
holdNextWrite = true;
const blocker = adapter.sendBytes(packet(0x0203), 'test/blocker');
await new Promise(resolve => setTimeout(resolve, 2));
const queued = runner.run({ replyMs: 10, writeMs: 12, totalMs: 200 });
const queuedReport = await queued;
assert.match(queuedReport.conclusion, /写入超时|写入失败.*timed out/);
const beforeUnblock = writes.length;
heldWrite.success({});
await blocker;
await new Promise(resolve => setTimeout(resolve, 20));
assert.equal(writes.length, beforeUnblock);
clean();
silent = false; writeFails = true;
assert.match((await runner.run(timing)).conclusion, /写入失败/);
writeFails = false; clean();
dispatchThrows = true;
const dispatchError = await runner.run(timing);
assert(dispatchError.errors.some(text => text.includes('delivery failed')));
assert.match(dispatchError.conclusion, /SDK 接收链路出现异常/);
dispatchThrows = false;
console.log('Timeout, stop/hide, disconnect, deadline, late queued write and pipeline error safely release locks: PASS');

l19 = true;
const beforeL19 = writes.length;
assert.match((await runner.run(timing)).conclusion, /SY \/ RW/);
await assert.rejects(adapter.sendRwDiagnosticRead(0x0505, () => true, 50));
assert.equal(writes.length, beforeL19);
l19 = false;
await assert.rejects(adapter.sendRwDiagnosticRead(0x0609, () => true, 50));
clean();
const page = readFileSync('src/pagesA/mines/bleCommandDebug.vue', 'utf8');
for (const text of ['华为 MTU / 历史链路测试', '佩戴门禁与心率测量链路', '充电与电量隔离测试', '采集周期写入回读',
  'runCollectPeriodTest', 'runWearMeasureChainTest', 'runMtuHistoryCompatibilityTest', 'runBatteryIsolationTest']) assert(!page.includes(text), text);
assert(page.includes('SY / RW 历史数据检查') && page.includes('开始只读检查'));
assert(page.includes("onHide(() => rwHistoryDiagnostic.stop('页面隐藏'))"));
assert(page.includes("rwHistoryDiagnostic.stop('离开测试页面')"));
assert(page.includes("ble.releaseVitalMeasurementLock(token, 'rw-history-debug-finished')"));
assert(!page.includes('onBLECharacteristicValueChange'));
assert(page.includes('RW 持续采集') && page.includes('设备维护'));
console.log('L19 untouched; unsafe commands rejected; four retired test blocks fully removed: PASS');
ackTime = true;
const clockStart = writes.length;
const clockReport = await runner.run(timing, true);
assert.equal(clockReport.mode, 'clock-validation');
assert.equal(clockReport.checks.length, 9);
assert.deepEqual(writes.slice(clockStart).map(f => [f.key, f.flag]),
  [[0x051a, 0x10], [0x0201, 0x10], [0x0202, 0x10], [0x0202, 0], [0x0201, 0], [0x0201, 0x10], [0x0202, 0x10], [0x051a, 0x10], [0x051a, 0x10]]);
assert.equal(clockReport.checks[3].status, 'ack-only');
assert.equal(clockReport.checks[5].status, 'ack-only');
assert.match(clockReport.conclusion, /尚未交叉验证通过/);
assert.equal(clockReport.timezoneMinutes, -new Date().getTimezoneOffset());
assert.equal(writes[clockStart + 4].data.length, 6);
const receivedAt = new Date(2026, 8, 6, 17, 10, 17).getTime();
const sampleFrame = { key: 0x051a, flag: 0x10, op: 0x11, complete: true, payloadLength: 16,
  receivedAt, hex: 'ab1100130000051a1032305af900000f9b0015c83101f16ca0' };
assert.equal(describeRwClockSample([sampleFrame])?.driftSeconds, 0);
assert.equal(describeRwClockSample([{ ...sampleFrame, hex: sampleFrame.hex.replace('32305af9', '01502ec5') }])?.consistent, false);
assert.equal(describeRwClockSample([{ ...sampleFrame, payloadLength: 0 }]), undefined);
assert.equal(describeRwClockSample([{ ...sampleFrame, complete: false }]), undefined);
await assert.rejects(adapter.sendRwDiagnosticClock(0x0505, () => true, 50));
l19 = true;
await assert.rejects(adapter.sendRwDiagnosticClock(0x0201, () => true, 50));
l19 = false;
const beforeCancelledClock = writes.length;
await assert.rejects(adapter.sendRwDiagnosticClock(0x0201, () => false, 50));
assert.equal(writes.length, beforeCancelledClock);
clean();
assert(page.includes('校时并交叉验证活动包时间'));
console.log('Clock before/update/after samples, ACK not verified, guarded writes, no DELETE or disconnect: PASS');
const vendorStart = writes.length;
const vendorReport = await runner.run(timing, 'vendor-clock-validation');
assert.equal(vendorReport.mode, 'vendor-clock-validation');
assert.deepEqual(writes.slice(vendorStart).map(f => [f.key, f.flag]),
  [[0x051a, 0x10], [0x0202, 0], [0x0201, 0], [0x020e, 0], [0x051a, 0x10], [0x051a, 0x10]]);
assert.deepEqual(writes[vendorStart + 3].data, new Uint8Array([1]));
for (const key of [0x0202, 0x0201, 0x020e]) {
  missingClockAck = key;
  const start = writes.length;
  const failed = await runner.run(timing, 'vendor-clock-validation');
  assert.match(failed.conclusion, /未收到对应写入回执/);
  assert.equal(writes.at(-1).key, key);
  assert(writes.slice(start).every(f => f.flag !== 0x30));
  assert.equal(locks, 0);
}
missingClockAck = 0;
assert(page.includes('厂家流程校时测试'));
console.log('Vendor clock sequence, 24-hour setting, missing ACK abort at each step and lock release: PASS');
const formalStart = writes.length;
await adapter.updateDeviceTime(Date.now(), 8);
assert.deepEqual(writes.slice(formalStart).map(f => [f.key, f.flag]), [[0x0202, 0], [0x0201, 0], [0x020e, 0]]);
await adapter.readDeviceTime();
assert.equal(writes.length, formalStart + 3, 'RW must not issue unsupported clock reads');
missingClockAck = 0x0201;
await assert.rejects(adapter.updateDeviceTime(Date.now(), 8), /ACK timeout/);
assert.equal(writes.at(-1).key, 0x0201);
missingClockAck = 0;
const headerFrame = { ...sampleFrame, payloadLength: 32,
  hex: 'ab1100230000051a1032305af900000f9b0015c83101f16ca0322f698000000d720012c43901ac91c0' };
assert.equal(describeRwClockSample([headerFrame])?.blockKind, 'summary-header');
assert.equal(describeRwClockSample([headerFrame])?.consistent, true);
const continuationFrame = { ...sampleFrame, payloadLength: 32,
  hex: 'ab1100230000051a10322fe810000000000000000000000000322ff620000000000000000000000000' };
assert.equal(describeRwClockSample([continuationFrame])?.blockKind, 'hourly-continuation');
assert.equal(describeRwClockSample([continuationFrame])?.consistent, false);
console.log('Formal RW clock: only vendor writes, ACK timeout stops, unsupported reads suppressed; hourly continuation excluded: PASS');
const preflightStart = writes.length;
await runRwHistoryPreflight(adapter as any, { preflightDelayMs: 0 }, { timeoutMs: 100 });
assert.deepEqual(writes.slice(preflightStart).map(f => [f.key, f.flag]),
  [[0x0202, 0], [0x0201, 0], [0x020e, 0], [0x0216, 0], [0x0225, 0], [0x026a, 0], [0x026b, 0]]);
missingClockAck = 0x0202;
const failedPreflightStart = writes.length;
await assert.rejects(runRwHistoryPreflight(adapter as any, { preflightDelayMs: 0 }, { timeoutMs: 100 }), /ACK timeout/);
assert.equal(writes.length, failedPreflightStart + 1);
missingClockAck = 0;
const historySource = readFileSync('src/sdk/ring-ble/rw/history.ts', 'utf8');
assert(!historySource.includes('buildRwReadDateTimeKeyCommand'));
assert(!historySource.includes('history/preflight-read-time-key'));
console.log('Real home-history preflight delegates vendor clock, no 0201 READ, failure stops downstream writes: PASS');
const dateStart = writes.length;
const dateReport = await runner.run(timing, 'date-step-check');
assert.equal(dateReport.mode, 'date-step-check');
assert.deepEqual(writes.slice(dateStart).map(f => [f.key, f.flag]), [[0x051a, 0x10], [0x0503, 0x10]]);
assert.equal(dateReport.checks[0].recordCount, 0);
assert.equal(dateReport.checks[0].evidence?.dateRows.length, 0);
assert(dateReport.checks[0].evidence?.dateRows.every((row: any) => !row.deviceDerived));
assert.equal(dateReport.checks[1].status, 'empty');
assert.match(dateReport.checks[1].text, /不能据此判断校时失败/);
assert.equal(dateReport.healthUpload, 'not-requested');
assert.equal(dateReport.historyComplete, false);
assert.match(dateReport.conclusion, /旧历史也不能单独证明时钟错误/);
const dates = describeRwDateRows([
  { timestampSource: 'device', unixTime: 1788650000, rawUnixTime: 1788650000, heartRate: 72 },
  { timestampSource: 'received_at', unixTime: 1788650000, rawUnixTime: 0, heartRate: 73 },
  { timestampSource: 'current_day_key_hour', unixTime: 1788650000, rawJlTimeSeconds: 22, stepCount: 100 },
  { heartRate: 75 }
]);
assert.deepEqual(dates.map(row => row.deviceDerived), [true, false, false, false]);
assert.equal(dates[1].rawTime, 0);
assert.match(dates[3].text, /无有效解析时间/);
assert(page.includes('只读核对日期 / 步数 / 心率'));
clean();
console.log('Date/step read-only sequence, raw provenance, phone fallback never verifies device date: PASS');
const beforePrepareFailure = writes.length;
physicalConnected = false;
assert.match((await runner.run(timing, 'date-step-check')).conclusion, /实际 BLE 连接/);
physicalConnected = true;
notifyFails = true;
assert.match((await runner.run(timing, 'date-step-check')).conclusion, /notify failed/);
notifyFails = false;
assert.equal(writes.length, beforePrepareFailure);
clean();
holdConnectionQuery = true;
const queryTimeout = await runner.run({ ...timing, totalMs: 25 }, 'date-step-check');
assert.match(queryTimeout.conclusion, /超时/);
const beforeLateCallback = notifyEnables;
heldConnectionQuery.success({ devices: [device] });
await new Promise(resolve => setTimeout(resolve, 10));
assert.equal(notifyEnables, beforeLateCallback);
holdConnectionQuery = false;
clean();
adapter.clearDataListener();
const registrationsAfterClear = registers;
const removalCount = removals;
const restoredReport = await runner.run(timing, 'date-step-check');
assert.equal(restoredReport.checks[0].recordCount, 0);
assert.equal(registers, registrationsAfterClear + 1);
await runner.run(timing, 'date-step-check');
assert.equal(registers, registrationsAfterClear + 1, 'repeat preparation must not add a second native listener');
assert.equal(removals, removalCount);
assert.equal(closes, 0);
assert.equal(runtimeDisconnected, 0);
assert.equal(locks, 0);
l19 = true;
await assert.rejects(adapter.prepareRwDiagnostics(() => true, 50));
l19 = false;
console.log('Physical connection verification, notify retry, late callback guard, missing-listener restoration and repeat safety: PASS');
let backupFails = false, approvedFinish = false;
const backups: string[] = [];
const heartRunner = createRwHeartHistoryDiagnostic({ snapshot,
  acquire: () => { assert.equal(locks, 0); locks++; return () => { locks--; }; },
  prepare: (active, timeout) => adapter.prepareRwDiagnostics(active, timeout),
  subscribe: listener => subscribeRwDiagnostics(adapter, listener),
  sendRead: (key, active, timeout) => adapter.sendRwDiagnosticRead(key, active, timeout),
  finish: (active, timeout) => adapter.finishRwHeartHistoryDiagnostic(active, timeout),
  backup: report => { if (backupFails) throw new Error('backup failed'); backups.push(JSON.stringify(report)); return 'test-backup'; },
  update: report => { if (report.awaitingConfirmation && approvedFinish) heartRunner.confirm(); },
  event: () => {}, progress: () => {}
});
const heartTiming = { totalMs: 1200, replyMs: 3, writeMs: 40, confirmMs: 5, maxReads: 5 };
const rawSeconds = 1788665000;
const heartBytes = [rawSeconds & 255, (rawSeconds >>> 8) & 255, (rawSeconds >>> 16) & 255, rawSeconds >>> 24, 72, 0];
heartPackets = [heartBytes.slice(0, 3), heartBytes.slice(3), []];
approvedFinish = true;
const heartStart = writes.length;
const heartReport = await heartRunner.run(heartTiming);
assert.equal(heartReport.records.length, 1, JSON.stringify(heartReport));
assert.equal(heartReport.records[0].heartRate, 72);
assert.equal(heartReport.finishStatus, 'acknowledged');
assert.equal(heartReport.healthUpload, 'not-requested');
assert.deepEqual(writes.slice(heartStart).map(frame => [frame.key, frame.flag]), [[1283,16],[1283,16],[1283,16],[1283,48]]);
assert(backups.some(value => value.includes('assembledPayloadHex')));
heartPackets = [[]]; approvedFinish = false;
const noConfirmStart = writes.length;
assert.equal((await heartRunner.run(heartTiming)).finishStatus, 'skipped');
assert(writes.slice(noConfirmStart).every(frame => frame.flag === 16));
heartPackets = [heartBytes, heartBytes, []]; approvedFinish = true;
const repeated = await heartRunner.run(heartTiming);
assert.match(repeated.conclusion, /重复返回同一包/);
assert.equal(repeated.finishStatus, 'not-requested');
heartPackets = [heartBytes, []]; backupFails = true;
const backupStart = writes.length;
const failedBackup = await heartRunner.run(heartTiming);
assert.equal(failedBackup.backupStatus, 'failed');
assert(writes.slice(backupStart).every(frame => frame.flag === 16));
backupFails = false;
heartPackets = [[1,2,3], []];
assert.match((await heartRunner.run(heartTiming)).conclusion, /解析无有效记录/);
heartPackets = [heartBytes, []];
const cancelStart = writes.length;
const cancelledHeart = heartRunner.run({ ...heartTiming, replyMs: 30 });
later(() => heartRunner.stop(), 5);
await cancelledHeart;
heartRunner.confirm();
assert(writes.slice(cancelStart).every(frame => frame.flag === 16));
assert.equal(locks, 0);
heartPackets = null;
assert.equal(locks, 0); assert.equal(closes, 0);
l19 = true;
await assert.rejects(adapter.finishRwHeartHistoryDiagnostic(() => true, 50));
l19 = false;
console.log('Heart GET/GET/empty + separately approved DELETE, concatenation, local backup failure, repeat and no-confirm safety: PASS');
