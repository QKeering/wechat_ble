import { getScannedDeviceMergeKeys } from './adapter';
import { createLegacyRingAdapter } from './adapter';

const sy03FirstKeys = getScannedDeviceMergeKeys({
  deviceId: 'ios-random-1',
  name: 'SY03',
  protocol: 'rw',
  advertisData: 'D60602008100523E000000051B8043443330336530303031'
});

const sy03SecondKeys = getScannedDeviceMergeKeys({
  deviceId: 'ios-random-2',
  localName: 'SY03',
  protocol: 'rw',
  advertisData: 'D60602008100523E000000051B8043443330336530303031'
});

if (!sy03FirstKeys.some((key) => sy03SecondKeys.includes(key))) {
  throw new Error(`SY03 scan records with changing deviceId should merge by advertis identity: ${JSON.stringify({ sy03FirstKeys, sy03SecondKeys })}`);
}

const bh3Keys = getScannedDeviceMergeKeys({
  deviceId: 'bh3-1',
  name: 'BH3',
  protocol: 'rw',
  advertisData: 'D6060200810052351000001191804344433303353130303030'
});

if (sy03FirstKeys.some((key) => bh3Keys.includes(key))) {
  throw new Error(`Different RW devices should not share scan merge keys: ${JSON.stringify({ sy03FirstKeys, bh3Keys })}`);
}

const qkeerFirstKeys = getScannedDeviceMergeKeys({
  deviceId: 'qkeer-random-1',
  name: 'QKeeRingL19',
  protocol: 'legacy',
  advertisServiceUUIDs: ['0000BAE8-0000-1000-8000-00805F9B34FB']
});

const qkeerSecondKeys = getScannedDeviceMergeKeys({
  deviceId: 'qkeer-random-2',
  localName: 'QKeeRingL19',
  protocol: 'legacy',
  advertisServiceUUIDs: ['0000BAE8-0000-1000-8000-00805F9B34FB']
});

if (qkeerFirstKeys.some((key) => qkeerSecondKeys.includes(key))) {
  throw new Error(`Legacy rings with different deviceId should not merge only by name and service: ${JSON.stringify({ qkeerFirstKeys, qkeerSecondKeys })}`);
}

const discoveredCallbacks: Array<(result: { devices: any[] }) => void> = [];
const adapterStateCallbacks: Array<(result: { available: boolean; discovering: boolean }) => void> = [];
let mtuFailureCount = 0;
let mtuRequestCount = 0;
let mtuShouldFail = true;
let currentMtu = 23;
let systemPlatform = 'android';
let systemName = 'Android 14';
let writeFailure: unknown = null;
let bluetoothAdapterAvailable = true;
let bluetoothAdapterOpenCount = 0;
let bluetoothAdapterOpenFailure: unknown = null;
const serviceCache: Record<string, string> = {};
(globalThis as any).uni = {
  getSystemInfoSync: () => ({ platform: systemPlatform, system: systemName, uniPlatform: 'mp-weixin' }),
  getBluetoothAdapterState: ({ success }: { success: (result: unknown) => void }) =>
    success({ available: bluetoothAdapterAvailable, discovering: false }),
  openBluetoothAdapter: ({ success, fail }: { success: (result: unknown) => void; fail: (error: unknown) => void }) => {
    bluetoothAdapterOpenCount += 1;
    if (bluetoothAdapterOpenFailure) {
      const error = bluetoothAdapterOpenFailure;
      bluetoothAdapterOpenFailure = null;
      fail(error);
      return;
    }
    bluetoothAdapterAvailable = true;
    success({});
  },
  offBLEConnectionStateChange: () => undefined,
  onBLEConnectionStateChange: () => undefined,
  offBluetoothAdapterStateChange: () => {
    adapterStateCallbacks.length = 0;
  },
  onBluetoothAdapterStateChange: (callback: (result: { available: boolean; discovering: boolean }) => void) => {
    adapterStateCallbacks.push(callback);
  },
  offBLECharacteristicValueChange: () => undefined,
  offBluetoothDeviceFound: () => undefined,
  onBluetoothDeviceFound: (callback: (result: { devices: any[] }) => void) => {
    discoveredCallbacks.push(callback);
  },
  startBluetoothDevicesDiscovery: ({ success }: { success: (result: unknown) => void }) => {
    if (!discoveredCallbacks.length) throw new Error('Discovery listener must be installed before native scan starts.');
    success({});
  },
  stopBluetoothDevicesDiscovery: ({ success }: { success: (result: unknown) => void }) => success({}),
  getBluetoothDevices: () => undefined,
  createBLEConnection: ({ success }: { success: (result: unknown) => void }) => success({}),
  setBLEMTU: ({ mtu, success, fail }: { mtu: number; success: (result: unknown) => void; fail: (error: unknown) => void }) => {
    mtuRequestCount += 1;
    if (mtuShouldFail) {
      mtuFailureCount += 1;
      fail({ errMsg: 'setBLEMTU:fail:internal' });
      return;
    }
    currentMtu = mtu;
    success({ mtu, errMsg: 'setBLEMTU:ok' });
  },
  getBLEMTU: ({ success }: { success: (result: unknown) => void }) => success({ mtu: currentMtu, errMsg: 'getBLEMTU:ok' }),
  getBLEDeviceServices: ({ success }: { success: (result: unknown) => void }) =>
    success({
      services: [{ uuid: '0000BAE8-4F05-4503-8E65-3AF1F7329D1F' }]
    }),
  getBLEDeviceCharacteristics: ({ success }: { success: (result: unknown) => void }) =>
    success({
      characteristics: [
        { uuid: 'legacy-write-char', properties: { write: true } },
        { uuid: 'legacy-notify-char', properties: { notify: true } }
      ]
    }),
  notifyBLECharacteristicValueChange: ({ success }: { success: (result: unknown) => void }) => success({}),
  writeBLECharacteristicValue: ({ success, fail }: { success: (result: unknown) => void; fail: (error: unknown) => void }) => {
    if (writeFailure) {
      fail(writeFailure);
      return;
    }
    success({ errMsg: 'writeBLECharacteristicValue:ok' });
  },
  getStorageSync: (key: string) => serviceCache[key] || {},
  setStorageSync: (key: string, value: unknown) => {
    serviceCache[key] = value as any;
  }
};

const state = {
  devices: { value: [] as any[] },
  isScanning: { value: false }
};
const adapter = createLegacyRingAdapter(state as any);
await adapter.initBluetooth();
if (bluetoothAdapterOpenCount !== 1) {
  throw new Error(`Legacy initBluetooth should open before reading adapter state: ${bluetoothAdapterOpenCount}`);
}
bluetoothAdapterAvailable = false;
const coldAdapter = createLegacyRingAdapter({ devices: { value: [] }, isScanning: { value: false } } as any);
await coldAdapter.initBluetooth();
if (Number(bluetoothAdapterOpenCount) !== 2 || !bluetoothAdapterAvailable) {
  throw new Error(
    `Legacy initBluetooth should open before state check on every initialization: ${JSON.stringify({ bluetoothAdapterOpenCount, bluetoothAdapterAvailable })}`
  );
}
bluetoothAdapterAvailable = true;
bluetoothAdapterOpenFailure = { errMsg: 'openBluetoothAdapter:fail already opened' };
let alreadyOpenReadyEvents = 0;
const alreadyOpenAdapter = createLegacyRingAdapter(
  { devices: { value: [] }, isScanning: { value: false } } as any,
  { onBluetoothReadyChange: (available: boolean) => { if (available) alreadyOpenReadyEvents += 1; } } as any
);
await alreadyOpenAdapter.initBluetooth();
if (alreadyOpenReadyEvents < 1 || !bluetoothAdapterAvailable) {
  throw new Error('Legacy adapter should treat an already-open Bluetooth adapter response as ready.');
}
adapterStateCallbacks.length = 0;
await adapter.startScan({ includeUnknown: true, timeoutMs: 1000 });
discoveredCallbacks[0]?.({
  devices: [
    {
      deviceId: 'scan-seen',
      name: 'SY03',
      advertisData: new Uint8Array([0xd6, 0x06, 0x02, 0x00, 0x81, 0x00, 0x52, 0x3e, 0, 0, 0, 0x05, 0x1b]).buffer
    },
    {
      deviceId: '46:00:00:00:12:D9',
      name: 'SY15-A',
      advertisData: ''
    },
    {
      deviceId: 'ios-random-device-id',
      name: 'SY15-A',
      advertisData: ''
    }
  ]
});
await adapter.stopScan();

if (typeof state.devices.value[0]?.lastSeenAt !== 'number') {
  throw new Error(`Scanned devices should keep lastSeenAt for business-list freshness: ${JSON.stringify(state.devices.value[0])}`);
}

if (state.devices.value[0]?.protocol !== 'rw' || state.devices.value[0]?.advertis?.macInfo !== '3E:00:00:00:05:1B' || state.devices.value[0]?.mac !== '3E:00:00:00:05:1B') {
  throw new Error(`Default legacy scan path should keep RW stable advertis identity: ${JSON.stringify(state.devices.value[0])}`);
}

const rwAndroidMacOnlyDevice = state.devices.value.find((device) => device.deviceId === '46:00:00:00:12:D9');
if (
  rwAndroidMacOnlyDevice?.protocol !== 'rw' ||
  rwAndroidMacOnlyDevice?.uniMacId !== '46:00:00:00:12:D9' ||
  rwAndroidMacOnlyDevice?.mac !== '46:00:00:00:12:D9'
) {
  throw new Error(`RW Android scan without advertisData should use the complete deviceId MAC: ${JSON.stringify(rwAndroidMacOnlyDevice)}`);
}

const rwIosRandomOnlyDevice = state.devices.value.find((device) => device.deviceId === 'ios-random-device-id');
if (rwIosRandomOnlyDevice?.uniMacId || rwIosRandomOnlyDevice?.mac) {
  throw new Error(`RW scan without advertisData must not promote a random platform id to MAC: ${JSON.stringify(rwIosRandomOnlyDevice)}`);
}

let bluetoothReady: boolean | null = null;
let disconnectedReason = '';
const adapterWithStateListener = createLegacyRingAdapter(
  {
    devices: { value: [] as any[] },
    isScanning: { value: true }
  } as any,
  {
    getDeviceInfo: () => ({ deviceId: 'sy03-id', serviceId: 'service', cmdCharId: 'write' }),
    onBluetoothReadyChange: (ready) => {
      bluetoothReady = ready;
    },
    onDisconnected: (reason) => {
      disconnectedReason = `${(reason as any)?.reason || ''}`;
    }
  }
);
adapterWithStateListener.registerConnectionStateListener();
adapterStateCallbacks[0]?.({ available: false, discovering: true });
await new Promise((resolve) => setTimeout(resolve, 0));

if (bluetoothReady !== false || disconnectedReason !== 'bluetooth_adapter_unavailable') {
  throw new Error(
    `Bluetooth adapter unavailable should notify runtime and stop business connection: ${JSON.stringify({
      bluetoothReady,
      disconnectedReason
    })}`
  );
}

let commandFailureDisconnectedCount = 0;
const commandFailureAdapter = createLegacyRingAdapter(
  {
    devices: { value: [] as any[] },
    isScanning: { value: false }
  } as any,
  {
    getDeviceInfo: () => ({ deviceId: 'command-fail-id', serviceId: 'service', cmdCharId: 'write' }),
    onDisconnected: () => {
      commandFailureDisconnectedCount += 1;
    }
  }
);
writeFailure = { errMsg: 'writeBLECharacteristicValue:fail:system error' };
await commandFailureAdapter.sendBatteryCommand().catch(() => undefined);
writeFailure = null;

if (commandFailureDisconnectedCount !== 0) {
  throw new Error('A command write failure must not be treated as a physical BLE disconnection.');
}

const mtuFailureAdapter = createLegacyRingAdapter({
  devices: { value: [] as any[] },
  isScanning: { value: false }
} as any);
const connectedAfterMtuFailure = await mtuFailureAdapter.connectAndDiscover('mtu-fail-id', 'QKeeRingL19');

if (
  mtuFailureCount !== 1 ||
  connectedAfterMtuFailure.deviceId !== 'mtu-fail-id' ||
  connectedAfterMtuFailure.serviceId !== '0000BAE8-4F05-4503-8E65-3AF1F7329D1F' ||
  connectedAfterMtuFailure.cmdCharId !== 'legacy-write-char' ||
  connectedAfterMtuFailure.dataCharId !== 'legacy-notify-char' ||
  connectedAfterMtuFailure.notifyEnabled !== true
) {
  throw new Error(`Legacy/RW connect should continue after Android MTU negotiation fails: ${JSON.stringify(connectedAfterMtuFailure)}`);
}

const connectedFromGattCache = await mtuFailureAdapter.connectAndDiscover('mtu-fail-id', 'QKeeRingL19');
if (connectedFromGattCache.notifyEnabled !== true) {
  throw new Error(`Legacy GATT cache restore should retain live Notify readiness: ${JSON.stringify(connectedFromGattCache)}`);
}

systemPlatform = 'ohos';
systemName = 'OpenHarmonyOS 6.1.0';
mtuShouldFail = false;
currentMtu = 23;
const mtuRequestsBeforeOhosConnect = mtuRequestCount;
const ohosAdapter = createLegacyRingAdapter({
  devices: { value: [] as any[] },
  isScanning: { value: false }
} as any);
const connectedOnOhos = await ohosAdapter.connectAndDiscover('ohos-mtu-id', 'QKeeRingL19');
if (
  mtuRequestCount !== mtuRequestsBeforeOhosConnect + 1 ||
  currentMtu !== 247 ||
  connectedOnOhos.deviceId !== 'ohos-mtu-id' ||
  connectedOnOhos.notifyEnabled !== true
) {
  throw new Error(`Legacy/L19 connect should negotiate and verify MTU on OpenHarmony: ${JSON.stringify({
    mtuRequestCount,
    mtuRequestsBeforeOhosConnect,
    currentMtu,
    connectedOnOhos
  })}`);
}

export const legacyAdapterParityPassed = true;
