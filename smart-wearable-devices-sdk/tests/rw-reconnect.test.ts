import assert from 'node:assert/strict';
import { createPinia, setActivePinia } from 'pinia';
import { parseRwKeyFrame } from '../src/sdk/ring-ble/rw/protocol';
import { subscribeRwDiagnostics } from '../src/sdk/ring-ble/rw/diagnostics';

const MAC = '46:00:00:00:12:D9';
const SERVICE = '0000A00A-0000-1000-8000-00805F9B34FB';
const WRITE = '0000B002-0000-1000-8000-00805F9B34FB';
const NOTIFY = '0000B003-0000-1000-8000-00805F9B34FB';
const storage = new Map<string, any>([['userInfo', { id: 6 }]]);
let platform = 'android';
let foundCallbacks: any[] = [];
let scans: any[] = [];
const connections: string[] = [];
const notifications: any[] = [];
const valueCallbacks: any[] = [];
const monitoringReads: number[] = [];
let monitoringMode: 'verified' | 'silent' | 'write-failed' = 'verified';
let closedConnections = 0;
const genericBinding: any = { mac: MAC, uniMacId: MAC, name: '轻刻智能戒指', deviceName: '轻刻智能戒指', protocol: 'legacy' };
let remoteBinding: any = { ...genericBinding };
const ok = (options: any = {}) => { options.success?.({}); return Promise.resolve({}); };
(globalThis as any).uni = {
  getSystemInfoSync: () => ({ platform, system: 'Android 14', uniPlatform: 'mp-weixin' }),
  getStorageSync: (key: string) => storage.get(key),
  setStorageSync: (key: string, value: any) => storage.set(key, value),
  removeStorageSync: (key: string) => storage.delete(key),
  getSetting: ({ success }: any) => success({ authSetting: { 'scope.userLocation': true } }),
  getLocation: ok,
  openBluetoothAdapter: ok,
  closeBluetoothAdapter: ok,
  getBluetoothAdapterState: ({ success }: any) => success({ available: true, discovering: false }),
  startBluetoothDevicesDiscovery: (options: any) => {
    ok(options);
    setTimeout(() => foundCallbacks.forEach(callback => callback({ devices: scans })), 0);
  },
  stopBluetoothDevicesDiscovery: ok,
  onBluetoothDeviceFound: (callback: any) => foundCallbacks.push(callback),
  offBluetoothDeviceFound: () => { foundCallbacks = []; },
  getBluetoothDevices: ({ success }: any) => success({ devices: scans }),
  createBLEConnection: (options: any) => { connections.push(options.deviceId); return ok(options); },
  closeBLEConnection: (options: any) => { closedConnections += 1; return ok(options); },
  onBLEConnectionStateChange: () => {},
  offBLEConnectionStateChange: () => {},
  onBluetoothAdapterStateChange: () => {},
  offBluetoothAdapterStateChange: () => {},
  onBLECharacteristicValueChange: (callback: any) => valueCallbacks.push(callback),
  offBLECharacteristicValueChange: (callback: any) => { const index = valueCallbacks.indexOf(callback); if (index >= 0) valueCallbacks.splice(index, 1); },
  setBLEMTU: ({ success }: any) => success({ mtu: 247 }),
  getBLEDeviceServices: ({ success }: any) => success({ services: [{ uuid: SERVICE }] }),
  getBLEDeviceCharacteristics: ({ success }: any) => success({ characteristics: [
    { uuid: WRITE, properties: { write: true, writeNoResponse: true } },
    { uuid: NOTIFY, properties: { notify: true } }
  ] }),
  notifyBLECharacteristicValueChange: (options: any) => { notifications.push(options); return ok(options); },
  writeBLECharacteristicValue: (options: any) => {
    const frame = parseRwKeyFrame(new Uint8Array(options.value));
    if (frame && [0x0201, 0x0202, 0x020e].includes(frame.key) && frame.flag === 0) {
      ok(options);
      const value = Uint8Array.from([0xab, 0x11, 0, 3, 0, 0, frame.key >> 8, frame.key & 255, 0]).buffer;
      valueCallbacks.forEach(callback => callback({ deviceId: options.deviceId, serviceId: SERVICE, characteristicId: NOTIFY, value }));
      return;
    }
    if (!frame || ![0x0216, 0x0225, 0x026a, 0x026b].includes(frame.key)) return ok(options);
    if (monitoringMode === 'write-failed') { options.fail?.({ errMsg: 'mock configuration write failed' }); return; }
    ok(options);
    if (monitoringMode === 'silent') return;
    assert(notifications.length > 0, 'Monitoring cannot start before notify initialization');
    const data = frame.flag === 0x10 ? [1, 0, 0, 23, 59, 60] : [];
    if (frame.flag === 0x10) monitoringReads.push(frame.key);
    const value = Uint8Array.from([0xab, 0x11, 0, data.length + 3, 0, 0, frame.key >> 8, frame.key & 255, frame.flag, ...data]).buffer;
    valueCallbacks.forEach(callback => callback({ deviceId: options.deviceId, serviceId: SERVICE, characteristicId: NOTIFY, value }));
  },
  readBLECharacteristicValue: ok,
  $uv: { http: { get: async (url: string) => {
    assert.equal(url, '/app/device/current');
    return { code: 200, data: remoteBinding };
  } } }
};
setActivePinia(createPinia());
const { useRingBleSdk, findReconnectScanCandidate } = await import('../src/composables/useRingBleSdk');
const { resolveRingProtocol } = await import('../src/sdk/ring-ble/protocolRegistry');
const cache = await import('../src/utils/deviceIdentityCache');
const { getBindInfo } = await import('../src/common/api/device');
const scan: any = { deviceId: MAC, name: 'SY15-A', localName: 'SY15-A', protocol: 'rw', RSSI: -48,
  advertisData: 'D60602008100524600000012D98043443330343630303032', advertisServiceUUIDs: [SERVICE] };

// Strict physical identity and protocol isolation (including shared L19 GATT).
assert.equal(findReconnectScanCandidate(genericBinding, [scan]), scan);
assert.equal(findReconnectScanCandidate({ ...genericBinding, mac: '46:00:00:00:13:D9', uniMacId: '' }, [scan]), null);
assert.equal(findReconnectScanCandidate({ ...genericBinding, name: 'QKeeRingL19' }, [scan]), null);
assert.equal(findReconnectScanCandidate({ ...genericBinding, protocol: 'qkeer-v2' }, [scan]), null);
assert.equal(findReconnectScanCandidate(genericBinding, [{ ...scan, advertisData: undefined, deviceId: 'unverified-ios-id', advertis: { macInfo: MAC } }]), null);
const l19: any = { deviceId: 'l19-platform-id', name: 'QKeeRingL19', protocol: 'legacy',
  advertisData: '0000FF010203040506', advertisServiceUUIDs: [SERVICE] };
assert.equal(resolveRingProtocol(l19), 'legacy');
assert.equal(findReconnectScanCandidate({ name: 'QKeeRingL19', protocol: 'legacy', mac: '06:05:04:03:02:01' }, [l19]), l19);
console.log('Strict MAC matching and L19 protocol isolation: PASS');

// Exercise real SDK scan -> adapter switch -> GATT -> notify readiness.
scans = [scan];
const first = useRingBleSdk({ getBoundDevice: async () => ({ ...genericBinding }), rwReconnectScanTimeoutMs: 100, rwReconnectCandidateTimeoutMs: 1000 });
try {
  assert.equal(await first.autoConnectLastDevice(), true, JSON.stringify(first.deviceInfo.value));
  assert.equal(first.adapter.protocol, 'rw');
  assert.equal(first.deviceInfo.value.protocol, 'rw');
  assert.equal(first.deviceInfo.value.mac, MAC);
  assert.equal(first.deviceInfo.value.notifyEnabled, true);
  assert.equal(first.deviceInfo.value.cmdCharId, WRITE);
  assert.equal(first.deviceInfo.value.dataCharId, NOTIFY);
  assert.equal(first.deviceInfo.value.rwMonitoringSetup?.verified, true, 'Ready must include verified monitoring configuration');
  assert.deepEqual(monitoringReads, [0x0216, 0x0225, 0x026a, 0x026b]);
  assert.deepEqual(connections, [MAC]);
  assert(notifications.some(value => value.serviceId === SERVICE && value.characteristicId === NOTIFY));
  assert.equal(cache.readDeviceIdentityCache({ mac: MAC })?.name, 'SY15-A');
  const observed: any[] = [];
  const listenerCount = valueCallbacks.length;
  const unsubscribe = subscribeRwDiagnostics(first.adapter, event => {
    if (event.type === 'parsed' && event.record.type === 'rw_health_data') observed.push(event.record);
  });
  for (const hex of ['AB110009390D024E0001502EAB6300', 'AB11000968BD024E0001502EAC6200', 'AB1100099EDD024E0001502EB26100']) {
    const value = Uint8Array.from(Buffer.from(hex, 'hex')).buffer;
    valueCallbacks.forEach(callback => callback({ deviceId: MAC, serviceId: SERVICE, characteristicId: NOTIFY, value }));
  }
  assert.deepEqual(observed.map(item => item.value), [99, 98, 97], 'SDK subscription receives real packets immediately');
  unsubscribe();
  assert.equal(valueCallbacks.length, listenerCount, 'Diagnostic unsubscribe must preserve SDK native listener');
  await new Promise(resolve => setTimeout(resolve, 600));
  assert.deepEqual(first.receivedData.value.filter(item => item.type === 'rw_health_data' && item.key === 0x024e).map(item => item.value), [99, 98, 97],
    'Actual SDK/store bridge must still receive all three values after batched flush');
  console.log('Real SDK + store bridge and immediate diagnostic subscription both receive 99/98/97: PASS');
} finally { await first.cleanup(); }
console.log('First reconnect from generic legacy binding reaches RW notify-ready: PASS');

// Cold page/app restore: generic remote metadata must not erase verified SY name.
cache.markDeviceIdentityCacheConnected({ mac: MAC, deviceId: MAC, name: '轻刻智能戒指', source: 'connect-verified' });
assert.equal(cache.readDeviceIdentityCache({ mac: MAC })?.name, 'SY15-A');
const rebound = await getBindInfo({ refresh: true });
assert.equal(rebound?.bleName, 'SY15-A');
assert.equal(rebound?.protocol, 'rw');
assert.equal(rebound?.name, '轻刻智能戒指');
assert.equal(resolveRingProtocol(rebound as any), 'rw');
assert.equal(cache.restoreDeviceProtocolFromIdentityCache({ ...genericBinding, name: 'QKeeRingL19' }).protocol, 'legacy');
assert.equal(cache.restoreDeviceProtocolFromIdentityCache({ ...genericBinding, mac: '46:00:00:00:13:D9', uniMacId: '' }).protocol, 'legacy');
platform = 'ios';
assert.equal(cache.restoreDeviceProtocolFromIdentityCache(genericBinding).protocol, 'legacy');
platform = 'android';
storage.set('userInfo', { id: 7 });
assert.equal(cache.restoreDeviceProtocolFromIdentityCache(genericBinding).protocol, 'legacy');
storage.set('userInfo', { id: 6 });
const cold = useRingBleSdk({ getBoundDevice: async () => ({ ...genericBinding }), rwReconnectScanTimeoutMs: 100, rwReconnectCandidateTimeoutMs: 1000 });
try {
  assert.equal(await cold.autoConnectLastDevice(), true);
  assert.equal(cold.adapter.protocol, 'rw');
  assert.equal(cold.deviceInfo.value.protocol, 'rw');
  assert.equal(cold.deviceInfo.value.notifyEnabled, true);
} finally { await cold.cleanup(); }
// Monitoring readback/write failure is not a physical BLE disconnection.
for (const mode of ['silent', 'write-failed'] as const) {
  monitoringMode = mode;
  const degraded = useRingBleSdk({ getBoundDevice: async () => ({ ...genericBinding }), rwReconnectScanTimeoutMs: 100, rwReconnectCandidateTimeoutMs: 1000 });
  const closesBefore = closedConnections;
  const startedAt = Date.now();
  try {
    assert.equal(await degraded.autoConnectLastDevice(), true, mode);
    assert.equal(degraded.deviceInfo.value.notifyEnabled, true, mode);
    assert.equal(degraded.deviceInfo.value.rwMonitoringSetup?.status, 'unconfirmed', mode);
    assert.equal(degraded.deviceInfo.value.rwMonitoringSetup?.verified, false, mode);
    assert.equal(closedConnections, closesBefore, `${mode} must not close the connection`);
    assert(Date.now() - startedAt < 3000, `${mode} must have a bounded initialization`);
  } finally { await degraded.cleanup(); }
}
monitoringMode = 'verified';
console.log('Monitoring write/readback failures keep BLE connected and readiness bounded: PASS');
for (let n = 0; n < 3; n++) cache.markDeviceIdentityCacheFailed({ mac: MAC });
assert.equal(cache.restoreDeviceProtocolFromIdentityCache(genericBinding).protocol, 'legacy');
console.log('Cold reconnect, cache invalidation, device/user/platform isolation: PASS');
// Background preflight/telemetry timers are outside this mocked connection test.
process.exit(0);
