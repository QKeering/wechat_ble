import './support/uni-stub';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRwMeasurementDiagnostic, describeRwDebugFrame, getRwDebugSample, RW_DEBUG_METRICS, type RwDebugDependencies } from '../src/pagesA/mines/rwMeasurementDebug';
import { buildRwControlHealthDataCommand, buildRwReadKeyCommand, RwKey } from '../src/sdk/ring-ble/rw/protocol';
import { ensureRingWornBeforeMeasurement, requiresRingWearPreflight } from '../src/utils/ringWearGate';

assert.equal(requiresRingWearPreflight('rw'), false);
assert.equal(requiresRingWearPreflight('legacy'), true);
let rwWearProbeCalled = false;
assert.equal(
  await ensureRingWornBeforeMeasurement(
    async () => {
      rwWearProbeCalled = true;
      return { supported: true, state: 'worn' };
    },
    { protocol: 'rw' }
  ),
  true
);
assert.equal(rwWearProbeCalled, false);
assert.equal(await ensureRingWornBeforeMeasurement(async () => ({ supported: true, state: 'worn' }), { protocol: 'legacy' }), true);
console.log('RW foreground metrics bypass LastData wear preflight; legacy wear preflight remains required: PASS');

const target = {
  deviceId: 'rw-ios-device',
  mac: '46:00:00:00:12:D9',
  name: 'SY15-A',
  connected: true,
  notifyEnabled: true,
  namedRw: true,
  declaredProtocol: 'rw',
  boundProtocol: 'legacy',
  resolvedProtocol: 'rw',
  adapterProtocol: 'rw',
  compatAdapterProtocol: 'legacy'
};
const control = (enabled: boolean) => buildRwControlHealthDataCommand(0x09, enabled);
const packet = (value: Uint8Array, deviceId = target.deviceId) => ({ deviceId, serviceId: 'a00a', characteristicId: 'b002', value });
const reading = (value = 97, overrides = {}) => ({
  deviceId: target.deviceId,
  protocol: 'rw',
  type: 'rw_health_data',
  key: 0x024e,
  receivedAt: Date.now(),
  flag: 0x10,
  name: 'blood_oxygen',
  value,
  ...overrides
});

assert.equal(describeRwDebugFrame(control(true)).family, 'rw-key');
assert.equal(describeRwDebugFrame(control(false)).action, 0);
assert.equal(describeRwDebugFrame(new Uint8Array([0, 1, 0x32, 0, 3])).family, 'l19-measure');
assert.equal(describeRwDebugFrame(new Uint8Array([0, 1, 0x36, 1, 0])).family, 'unknown');
assert.equal(describeRwDebugFrame(new Uint8Array([0xab, 0x11, 0, 16, 0, 0, 5])).family, 'unknown');
const now = Date.now();
assert.equal(getRwDebugSample('blood_oxygen', reading(), target, now - 1), 97);
for (const overrides of [
  { deviceId: 'other-device' },
  { receivedAt: now - 60000 },
  { protocol: 'legacy' },
  { type: 'rw_health_data_control_ack' },
  { type: 'rw_health_data_ack' },
  { key: 0x0503 },
  { records: [{ value: 97 }] },
  { value: 0 },
  { key: 0x0509, flag: 0 },
  { value: 101 }
])
  assert.equal(getRwDebugSample('blood_oxygen', reading(97, overrides), target, now - 1), null);
for (const [metric, value] of [
  ['heart_rate', 76],
  ['hrv', 42],
  ['temperature', 36.4]
] as const) {
  assert.equal(getRwDebugSample(metric, { ...reading(value), key: RW_DEBUG_METRICS[metric].keys[0], name: metric }, target, now - 1), value);
}
console.log('Wire protocol, metric matching, old/other-device/history/ACK rejection: PASS');

const harness = (options: { actualProtocol?: string; hang?: boolean; failStop?: boolean; valid?: boolean; late?: boolean; legacy?: boolean; noOp?: boolean } = {}) => {
  let capture: Parameters<RwDebugDependencies['capture']>[0];
  let locked = false;
  let detached = 0;
  const calls: string[] = [];
  const events: any[] = [];
  const deps: RwDebugDependencies = {
    snapshot: () => ({ ...target, adapterProtocol: options.actualProtocol || 'rw' }),
    acquire: () => {
      assert(!locked);
      locked = true;
      return () => {
        locked = false;
      };
    },
    capture: (handlers) => {
      capture = handlers;
      return () => {
        detached++;
      };
    },
    existing: async () => {
      calls.push('existing');
      if (options.noOp) return;
      capture.tx(packet(options.legacy ? new Uint8Array([0, 1, 0x32, 0, 3]) : control(true)));
      await new Promise((resolve) => setTimeout(resolve, 2));
      capture.tx(packet(control(false)));
    },
    control: async (_, enabled) => {
      calls.push(enabled ? 'on' : 'off');
      capture.tx(packet(control(enabled)));
      if (enabled && options.hang) return new Promise(() => {});
      if (!enabled) {
        if (options.failStop) throw new Error('mock stop failure');
        capture.parsed({ ...reading(), type: 'rw_health_data_control_ack', controlKey: 9, controlAction: 0, success: true });
        if (options.late) {
          // Last packet arrived before stop, but SDK delivered it while draining.
          const sample = reading(96, { receivedAt: Date.now() - 1 });
          capture.parsed(sample);
          capture.parsed({ ...sample, type: 'active_OxyGenMeasure', sourceType: 'rw_health_data' });
          capture.parsed(reading(99, { receivedAt: Date.now() + 1000 }));
        }
      }
    },
    read: async () => {
      calls.push('read');
      capture.tx(packet(buildRwReadKeyCommand(RwKey.AppRealTimeBloodOxygen)));
      capture.rx(packet(new Uint8Array([0xab, 0x11, 0, 4, 0, 0, 5, 9, 0x10, 97])));
      if (options.valid) capture.parsed(reading());
    },
    event: (event, detail) => events.push({ event, ...detail }),
    progress: () => {}
  };
  return {
    runner: createRwMeasurementDiagnostic(deps),
    calls,
    events,
    get locked() {
      return locked;
    },
    get detached() {
      return detached;
    },
    disconnect: () => capture.disconnected()
  };
};
// Keep reads apart even on Windows' coarser timer resolution.
const timing = { durationMs: 80, readAt: [5, 35], commandMs: 30, drainMs: 1 };
const blocked = harness({ actualProtocol: 'legacy' });
const blockedReport = await blocked.runner.run('blood_oxygen', 'window', timing);
assert.equal(blockedReport.passed, false);
assert.match(blockedReport.conclusion, /协议不一致/);
assert.deepEqual(blocked.calls, []);

const short = harness();
const shortReport = await short.runner.run('blood_oxygen', 'existing', timing);
assert.equal(shortReport.legacyMeasureTx, false);
assert(shortReport.collectionMs < 1000);
assert.match(shortReport.conclusion, /采集不足/);
assert.deepEqual(short.calls, ['existing', 'off']);
const noOp = harness({ noOp: true });
assert.equal((await noOp.runner.run('blood_oxygen', 'existing', timing)).rwMeasureTx, false);

const good = harness({ valid: true, late: true });
const goodReport = await good.runner.run('blood_oxygen', 'window', timing);
assert.equal(goodReport.passed, true);
assert.equal(goodReport.lastValue, 96);
assert.equal(goodReport.sampleCount, 3); // Two reads plus one drained sample, no alias double count.
assert.equal(goodReport.stopAck, true);
assert.equal(good.calls[0], 'on');
assert.equal(good.calls.at(-1), 'off');
assert(goodReport.collectionMs >= timing.durationMs);
assert.equal(good.locked, false);
assert.equal(good.detached, 1);
console.log('Live adapter guard, short-window detection, full-window and final sample: PASS');

const cancelled = harness();
const cancelledTask = cancelled.runner.run('blood_oxygen', 'window', { ...timing, durationMs: 200 });
setTimeout(() => cancelled.runner.stop(), 5);
const cancelledReport = await cancelledTask;
assert.equal(cancelledReport.cancelled, true);
assert.equal(cancelled.calls.at(-1), 'off');
assert.equal(cancelled.locked, false);
assert.equal(cancelled.detached, 1);
const repeat = await cancelled.runner.run('blood_oxygen', 'window', timing);
assert.equal(repeat.cancelled, false);

const hanging = harness({ hang: true });
const timeoutReport = await hanging.runner.run('blood_oxygen', 'window', timing);
assert.match(timeoutReport.conclusion, /超时/);
assert.deepEqual(hanging.calls, ['on', 'off']);
assert.equal(hanging.locked, false);
const failedStop = harness({ failStop: true, valid: true });
const failedStopReport = await failedStop.runner.run('blood_oxygen', 'window', timing);
assert.equal(failedStopReport.passed, false);
assert.equal(failedStopReport.stopWrite, 'failed');
assert.equal(failedStop.locked, false);
const disconnect = harness();
const disconnectTask = disconnect.runner.run('blood_oxygen', 'window', { ...timing, durationMs: 200 });
setTimeout(disconnect.disconnect, 5);
const disconnectReport = await disconnectTask;
assert.equal(disconnectReport.cancelled, true);
assert.equal(disconnectReport.stopWrite, 'failed');
assert.equal(disconnect.locked, false);
const wrongWire = harness({ legacy: true });
assert.equal((await wrongWire.runner.run('blood_oxygen', 'existing', timing)).legacyMeasureTx, true);
console.log('Cancel/repeat, write timeout, stop failure, disconnect without reconnect: PASS');

const page = readFileSync('src/pagesA/mines/bleCommandDebug.vue', 'utf8');
assert(page.includes('const liveSdk = useRingBleStoreSdk()'));
assert(page.includes('adapterProtocol: liveSdk.adapter.protocol'));
const captureSource = page.slice(page.indexOf('  capture: handlers => {'), page.indexOf('  existing: async metric => {'));
assert(captureSource.includes('subscribeRwDiagnostics(liveSdk.adapter'));
assert(!/onBLECharacteristicValueChange|offBLECharacteristicValueChange|addInterceptor|removeInterceptor/.test(captureSource));
assert(!captureSource.includes('watch('));
assert(page.includes("ble.releaseVitalMeasurementLock(vitalLock, 'rw-debug-finished')"));
assert(!page.includes('vitalLock.token'));
assert(page.includes("onHide(() => rwDiagnostic.stop('页面隐藏'))"));
assert(page.includes("rwDiagnostic.stop('离开测试页面')"));
assert(page.includes('RW 持续采集') && page.includes('复制对比报告'));
console.log('Page wiring: SDK subscription only, exact lock token and native listener preservation: PASS');
