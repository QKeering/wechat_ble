import './support/uni-stub';
import assert from 'node:assert/strict';
import { ref } from 'vue';
import { createRwRingAdapter } from '../src/sdk/ring-ble/rw/adapter';
import { subscribeRwDiagnostics } from '../src/sdk/ring-ble/rw/diagnostics';
import { parseRwKeyFrame } from '../src/sdk/ring-ble/rw/protocol';
import { createRwMeasurementDiagnostic, type RwDebugDependencies } from '../src/pagesA/mines/rwMeasurementDebug';

const device = {
  deviceId: '46:00:00:00:12:D9',
  mac: '46:00:00:00:12:D9',
  name: 'SY15-A',
  protocol: 'rw' as const,
  serviceId: '0000A00A-0000-1000-8000-00805F9B34FB',
  cmdCharId: '0000B002-0000-1000-8000-00805F9B34FB',
  dataCharId: '0000B003-0000-1000-8000-00805F9B34FB',
  notifyEnabled: true
};
const realPackets = ['AB110009390D024E0001502EAB6300', 'AB11000968BD024E0001502EAC6200', 'AB1100099EDD024E0001502EB26100'];
let nativeNotify: ((packet: any) => void) | undefined;
let nativeRegisters = 0;
let nativeRemoves = 0;
let physicalCloses = 0;
let live = true;
let injectSamples = true;
let runtimeThrows = false;
const businessRecords: any[] = [];
const timers = new Set<ReturnType<typeof setTimeout>>();
const emit = (hex: string, deviceId = device.deviceId) => {
  const value = Uint8Array.from(Buffer.from(hex, 'hex')).buffer;
  nativeNotify?.({ deviceId, serviceId: device.serviceId, characteristicId: device.dataCharId, value });
};
const clearSampleTimers = () => {
  timers.forEach(clearTimeout);
  timers.clear();
};
(globalThis as any).uni = {
  getStorageSync: () => undefined,
  setStorageSync: () => {},
  getSystemInfoSync: () => ({ platform: 'android', uniPlatform: 'mp-weixin' }),
  // Model the strictest host: a second native listener replaces the first.
  // The new page must work without making that second registration at all.
  onBLECharacteristicValueChange: (callback: any) => {
    nativeRegisters++;
    nativeNotify = callback;
  },
  offBLECharacteristicValueChange: (callback: any) => {
    nativeRemoves++;
    if (nativeNotify === callback) nativeNotify = undefined;
  },
  closeBLEConnection: (options: any) => {
    physicalCloses++;
    options.success?.({});
  },
  writeBLECharacteristicValue: (options: any) => {
    options.success?.({});
    const frame = parseRwKeyFrame(new Uint8Array(options.value));
    if (frame?.key !== 0x0609) return;
    emit('AB11000351E6060900');
    if (frame.data[2] === 1 && injectSamples) {
      realPackets.forEach((hex, index) => {
        const timer = setTimeout(
          () => {
            timers.delete(timer);
            emit(hex);
          },
          25 + index * 25
        );
        timers.add(timer);
      });
    }
    if (frame.data[2] === 0) clearSampleTimers();
  }
};
const adapter = createRwRingAdapter(
  { devices: ref([]), isScanning: ref(false) },
  {
    getDeviceInfo: () => device,
    onParsedData: (record) => {
      if (runtimeThrows) throw new Error('mock business delivery failure');
      businessRecords.push(record);
    }
  }
);
adapter.setupDataListener();
const sdkListener = nativeNotify;
const snapshot = () => ({
  ...device,
  connected: live,
  namedRw: true,
  declaredProtocol: 'rw',
  boundProtocol: 'rw',
  resolvedProtocol: 'rw',
  adapterProtocol: 'rw',
  compatAdapterProtocol: 'rw'
});
let locks = 0;
const events: any[] = [];
const capture: RwDebugDependencies['capture'] = (handlers) =>
  subscribeRwDiagnostics(adapter, (event) => {
    if (event.type === 'tx') handlers.tx(event.packet);
    else if (event.type === 'rx') handlers.rx(event.packet);
    else if (event.type === 'parsed') handlers.parsed(event.record);
    else if (event.type === 'unavailable') handlers.disconnected();
    else handlers.error(event.stage, event.message);
  });
const diagnostic = createRwMeasurementDiagnostic({
  snapshot,
  capture,
  acquire: () => {
    assert.equal(locks, 0);
    locks++;
    return () => {
      locks--;
    };
  },
  control: (metric, enabled) => adapter.controlRwHealthData!(metric, enabled),
  read: (metric) => adapter.readRwHealthData!(metric),
  existing: async () => {
    throw new Error('not used');
  },
  event: (event, details) => events.push({ event, ...details }),
  progress: () => {}
});
const timing = { durationMs: 120, readAt: [], commandMs: 100, drainMs: 5 };

// Raw notifications are parsed once by the real SDK; both SDK consumers receive them.
for (let run = 0; run < 2; run++) {
  const startIndex = businessRecords.length;
  const report = await diagnostic.run('blood_oxygen', 'window', timing);
  assert.equal(report.passed, true, JSON.stringify(report));
  assert.equal(report.captureSource, 'rw-sdk-pipeline');
  assert.equal(report.sampleCount, 3);
  assert.equal(report.lastValue, 97);
  assert.deepEqual(
    report.samples.map((sample: any) => sample.value),
    [99, 98, 97]
  );
  assert.equal(report.stopAck, true);
  assert.equal(report.txCount, 2);
  assert.equal(report.rxCount, 5);
  assert(report.parsedCount >= 5);
  assert.deepEqual(
    businessRecords
      .slice(startIndex)
      .filter((record) => record.type === 'rw_health_data')
      .map((record) => record.value),
    [99, 98, 97]
  );
  assert.equal(locks, 0);
  assert.equal(nativeRegisters, 1);
  assert.equal(nativeRemoves, 0);
  assert.equal(nativeNotify, sdkListener);
  assert.equal(physicalCloses, 0);
}
console.log('Real D9 packets 99/98/97 reach SDK + report; repeat test keeps one native listener: PASS');

// No report callbacks remain after completion, while the business SDK still receives.
const oldEventCount = events.length;
const businessCount = businessRecords.length;
emit(realPackets[0]);
assert.equal(events.length, oldEventCount);
assert.equal(businessRecords.length, businessCount + 1);

// Cancellation removes only this diagnostic subscription and releases its lock.
const pending = diagnostic.run('blood_oxygen', 'window', timing);
setTimeout(() => diagnostic.stop('test cancel'), 5);
assert.equal((await pending).cancelled, true);
assert.equal(locks, 0);
assert.equal(nativeNotify, sdkListener);
assert.equal(nativeRemoves, 0);
assert.equal((await diagnostic.run('blood_oxygen', 'window', timing)).passed, true);

// Observer exceptions cannot prevent another subscriber, business delivery or waiters.
const unsubscribeBroken = subscribeRwDiagnostics(adapter, () => {
  throw new Error('mock observer failure');
});
const waiting = adapter.waitForParsedData((record) => record.type === 'rw_health_data', 100);
emit(realPackets[0]);
assert.equal((await waiting).value, 99);
unsubscribeBroken();

// Surface SDK dispatch failures; do not disguise them as a successful measurement.
runtimeThrows = true;
const rejected = await diagnostic.run('blood_oxygen', 'window', timing);
assert.equal(rejected.passed, false);
assert.equal(rejected.lastValue, 97);
assert.match(rejected.conclusion, /runtime-dispatch/);
runtimeThrows = false;
injectSamples = false;
const unavailable = diagnostic.run('blood_oxygen', 'window', timing);
setTimeout(() => {
  live = false;
  adapter.clearDataListener();
}, 5);
assert.equal((await unavailable).cancelled, true);
assert.equal(locks, 0);
assert.equal(physicalCloses, 0);
assert.throws(() => subscribeRwDiagnostics({ protocol: 'legacy' }, () => {}), /不支持/);
assert.throws(() => subscribeRwDiagnostics(adapter, () => {}), /未就绪/);
clearSampleTimers();
console.log('Unsubscribe/cancel/observer error/dispatch error/connection cleanup and L19 guard: PASS');
