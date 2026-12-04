<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { useAppearancePage } from '@/appearance/useAppearance';
const { isV13 } = useAppearancePage();
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useRingBLE } from '@/composables/useRingBLE';
import { useRingBleStoreSdk } from '@/composables/useRingBleStoreSdk';
import { useRingStore, useUserStore } from '@/stores';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { tryClaimLegacyBleCommandSession } from '@/sdk/ring-ble/legacy/commandSession';
import {
  buildLegacyCommandBytes,
  buildLegacyBloodOxygenPpgWaveformProbePayload,
  LEGACY_BLOOD_OXYGEN_PPG_PROBE_DURATION_SECONDS,
  LEGACY_BLOOD_OXYGEN_PPG_PROBE_SAMPLE_RATE_HZ
} from '@/sdk/ring-ble/legacy/protocol';
import { buildRwQkeerV2LastDataCommand, buildRwReadRingWearHandCommand, RwKey } from '@/sdk/ring-ble/rw/protocol';
import { appendRingDiagnosticLog } from '@/utils/ringDiagnosticLog';

type AnyRecord = Record<string, any>;
type DebugStatus = 'info' | 'success' | 'error';
type CommandKey =
  | 'oxygen'
  | 'heart'
  | 'temperature'
  | 'battery'
  | 'deviceTime'
  | 'firmware'
  | 'software'
  | 'historyAll'
  | 'rwWearProbe'
  | 'l19PpgProbe'
  | 'otaPreflight'
  | 'factoryReset';

type DebugLog = {
  id: number;
  time: string;
  title: string;
  status: DebugStatus;
  detail: string;
};

type CommandConfig = {
  key: CommandKey;
  label: string;
  desc: string;
  timeoutMs: number;
  run: () => Promise<unknown>;
  matcher?: (record: AnyRecord) => boolean;
  timeoutText?: string;
  skipWait?: boolean;
  formatResult?: (result: unknown) => unknown;
};

type OtaPreflightService = {
  uuid: string;
  label: string;
  characteristics: Array<{ uuid: string; properties: string[] }>;
  error?: string;
};

type OtaPreflightReport = {
  checkedAt: string;
  deviceId: string;
  deviceName: string;
  mtu: number | null;
  mtuError: string;
  services: OtaPreflightService[];
  knownOtaServices: string[];
  checks: string[];
  conclusion: string;
};

type RwWearProbeStep = {
  command: string;
  status: 'response' | 'timeout' | 'send_failed';
  elapsedMs: number;
  response?: AnyRecord;
  error?: string;
};

type RwWearProbeReport = {
  testedAt: string;
  device: {
    deviceId: string;
    mac: string;
    protocol: string;
  };
  lastData: RwWearProbeStep & {
    isWorn: boolean | null;
    recordsCount: number;
    rawHex: string;
  };
  wearHand: RwWearProbeStep & {
    key: number | null;
    flag: number | null;
    data: number[];
    dataHex: string;
    rawHex: string;
    handPosition: 'left' | 'right' | 'unknown';
    handPositionText: string;
  };
  conclusion: string;
};

type L19PpgProbeFrame = {
  receivedAt: number;
  raw: number[];
  rawHex: string;
  signature: string;
};

type L19BloodOxygenPpgSample = {
  sequence: number;
  index: number;
  red: number;
  infrared: number;
  accelerationX: number;
  accelerationY: number;
  accelerationZ: number;
};

type L19PpgProbeReport = {
  testedAt: string;
  finishedAt: string;
  device: {
    deviceId: string;
    name: string;
    protocol: string;
    serviceId: string;
    notifyCharacteristicId: string;
  };
  request: {
    command: string;
    rawHex: string;
    durationSeconds: number;
    requestedSampleRateHz: number;
    waveformUploadRequested: boolean;
    progressUploadRequested: boolean;
    rrIntervalUploadRequested: boolean;
  };
  notifications: {
    receivedFrames: number;
    retainedFrames: number;
    droppedFrames: number;
    waveformCandidateFrames: number;
    waveformSampleRecords: number;
    requestedSampleRecords: number;
    requestedRateCoveragePercent: number;
    observedDurationMs: number;
    observedSampleRateHz: number | null;
    activeMeasureFrames: number;
    progressFrames: number;
    progressPercent: number;
    measurementCompleted: boolean;
    activeMeasureStatuses: number[];
    endedByUnwornStatus: boolean;
    signatures: Array<{ signature: string; count: number }>;
    decodedSamplePreview: L19BloodOxygenPpgSample[];
    sampleFrames: Array<{ receivedAt: string; signature: string; rawHex: string }>;
  };
  conclusion: string;
  error?: string;
};

const ringStore = useRingStore();
const userStore = useUserStore();
const ble = useRingBLE() as any;
const liveSdk = useRingBleStoreSdk();

const logs = ref<DebugLog[]>([]);
const runningKey = ref<CommandKey | ''>('');
const logSeq = ref(0);
const pendingTimers = new Set<ReturnType<typeof setTimeout>>();
const rwWearProbeReport = ref<RwWearProbeReport | null>(null);
const l19PpgProbeReport = ref<L19PpgProbeReport | null>(null);
const l19PpgProbeStartedAt = ref(0);
const l19PpgProbeCommandHex = ref('');
const l19PpgProbeFrames = ref<L19PpgProbeFrame[]>([]);
const l19PpgProbeFrameCount = ref(0);
const l19PpgProbeDroppedFrameCount = ref(0);
const l19PpgProbeError = ref('');
const L19_PPG_PROBE_MAX_CAPTURED_FRAMES = 2400;
const L19_PPG_PROBE_FINISH_GRACE_MS = 5000;
let stopL19PpgRawSubscription: (() => void) | null = null;
let l19PpgProbeTimer: ReturnType<typeof setTimeout> | null = null;
let releaseL19PpgCommandSession: (() => void) | null = null;

const unwrap = <T = unknown>(value: any): T => {
  if (value && typeof value === 'object' && 'value' in value) return value.value as T;
  return value as T;
};

const formatClock = (timestamp = Date.now()) => {
  const date = new Date(timestamp);
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
};

const stringify = (value: unknown) => {
  if (value === undefined) return '-';
  if (typeof value === 'string') return value;
  if (value instanceof Error) {
    const details: Record<string, unknown> = {
      name: value.name,
      message: value.message,
      stack: value.stack
    };
    Object.getOwnPropertyNames(value).forEach((key) => {
      if (!(key in details)) details[key] = (value as unknown as Record<string, unknown>)[key];
    });
    return JSON.stringify(details, null, 2);
  }
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
};

const toByteArray = (value: unknown) =>
  Array.isArray(value)
    ? value
        .map((item) => Number(item))
        .filter((item) => Number.isFinite(item))
        .map((item) => item & 0xff)
    : [];

const toHex = (value: unknown) =>
  toByteArray(value)
    .map((item) => item.toString(16).padStart(2, '0').toUpperCase())
    .join('');

const normalizeText = (value: unknown) => String(value ?? '').toLowerCase();

const readArray = (value: unknown): AnyRecord[] => {
  const unwrapped = unwrap<unknown>(value);
  return Array.isArray(unwrapped) ? (unwrapped.filter(Boolean) as AnyRecord[]) : [];
};

const getRecordTimestamp = (record: AnyRecord) => {
  const candidates = [record.timestamp, record.time, record.recordTime, record.record_time, record.createdAt, record.create_time];
  for (const item of candidates) {
    if (typeof item === 'number' && Number.isFinite(item)) return item;
    if (typeof item === 'string') {
      const parsed = Date.parse(item);
      if (Number.isFinite(parsed)) return parsed;
    }
  }
  return 0;
};

const getRecordKey = (record: AnyRecord, index: number) => {
  const raw = Array.isArray(record.raw) ? record.raw.join(',') : stringify(record.raw ?? record.payloadHex ?? record.hex ?? '');
  return [
    record.type || record.name || record.event || 'record',
    record.frameId ?? record.frame_id ?? '',
    getRecordTimestamp(record),
    raw,
    index
  ].join('|');
};

const mergedRecords = computed(() => {
  const records = [
    ...readArray(ringStore.receivedData),
    ...readArray(userStore.receivedData),
    ...readArray((ringStore as any).normalizedData),
    ...readArray((userStore as any).normalizedData)
  ];
  const dedup = new Map<string, AnyRecord>();
  records.forEach((record, index) => {
    dedup.set(getRecordKey(record, index), record);
  });
  return Array.from(dedup.values())
    .sort((a, b) => getRecordTimestamp(b) - getRecordTimestamp(a))
    .slice(0, 30);
});

const latestRecordViews = computed(() =>
  mergedRecords.value.map((record, index) => ({
    key: getRecordKey(record, index),
    title: String(record.type || record.name || record.event || '未知回执'),
    time: getRecordTimestamp(record) ? formatClock(getRecordTimestamp(record)) : '-',
    json: stringify(record)
  }))
);

const currentDevice = computed<AnyRecord>(() => {
  const ringDevice = unwrap<AnyRecord>(ringStore.deviceInfo) || {};
  const userDevice = unwrap<AnyRecord>(userStore.deviceInfo) || {};
  return { ...userDevice, ...ringDevice };
});

const latestMetrics = computed<AnyRecord>(() => {
  const ringMetrics = unwrap<AnyRecord>(ringStore.latestMetrics) || {};
  const userMetrics = unwrap<AnyRecord>(userStore.latestMetrics) || {};
  return { ...userMetrics, ...ringMetrics };
});

const connectedText = computed(() => {
  const isConnected = Boolean(unwrap(ringStore.isConnected) || unwrap(userStore.isConnected));
  return isConnected ? '已连接' : '未连接';
});

const batteryText = computed(() => {
  const value =
    currentDevice.value?.metrics?.battery ??
    currentDevice.value?.battery ??
    currentDevice.value?.batteryValue ??
    latestMetrics.value?.battery ??
    unwrap<any>(ringStore.healthData)?.battery ??
    unwrap<any>(userStore.healthData)?.battery;
  if (value === undefined || value === null || value === '') return '-';
  return `${value}%`;
});

const deviceRows = computed(() => [
  ['连接状态', connectedText.value],
  ['产品名称', currentDevice.value.modelName || currentDevice.value.productName || currentDevice.value.deviceName || '轻刻智能戒指'],
  [
    'BLE 名称',
    currentDevice.value.bleName || currentDevice.value.localName || currentDevice.value.bluetoothName || currentDevice.value.name || '-'
  ],
  ['通信 deviceId', currentDevice.value.deviceId || '-'],
  ['MAC', currentDevice.value.mac || currentDevice.value.uniMacId || currentDevice.value.advertis?.macInfo || '-'],
  ['协议', currentDevice.value.protocol || '-'],
  ['电量', batteryText.value],
  ['Service', currentDevice.value.serviceId || '-'],
  ['CMD Char', currentDevice.value.cmdCharId || '-'],
  ['DATA Char', currentDevice.value.dataCharId || '-']
]);

const OTA_SERVICE_LABELS: Record<string, string> = {
  '5833FF019B8B5191614222A4536EF123': '升级服务（5833FF01）',
  '0000FF0100001000800000805F9B34FB': '应用升级服务（FF01）',
  '0000FEB300001000800000805F9B34FB': 'SLB 服务（FEB3）'
};
const OTA_TEST_PACKAGE = {
  sourceUrl: 'https://sh.qkeering.com/uploads/ota/BCL603S1L_2.8.8.6.hex16',
  downloadUrl: 'https://sh.qkeering.com/api/uploads/ota/BCL603S1L_2.8.8.6.hex16',
  version: '2.8.8.6'
};
const otaPreflightBusy = ref(false);
const otaPreflightProgress = ref('尚未执行检查。连接目标戒指后开始。');
const otaPreflightReport = ref<OtaPreflightReport | null>(null);
let otaPreflightToken = 0;
const otaPreflightPending = new Set<(error: Error) => void>();

const normalizeBleUuid = (value: unknown) => String(value || '').replace(/-/g, '').toUpperCase();
const otaServiceLabel = (uuid: string) => OTA_SERVICE_LABELS[normalizeBleUuid(uuid)] || '普通 GATT 服务';

const assertOtaPreflightActive = (token: number) => {
  if (token !== otaPreflightToken) throw new Error('检查已停止');
};

const invokeOtaRead = <T = AnyRecord>(method: string, args: AnyRecord, token: number) =>
  new Promise<T>((resolve, reject) => {
    let settled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const finish = (error?: Error, result?: T) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      otaPreflightPending.delete(cancel);
      error ? reject(error) : resolve(result as T);
    };
    const cancel = (error: Error) => finish(error);
    otaPreflightPending.add(cancel);
    timer = setTimeout(() => finish(new Error(`${method} 超时`)), 5000);
    try {
      assertOtaPreflightActive(token);
      const api = (uni as any)[method];
      if (typeof api !== 'function') throw new Error(`当前环境不支持 ${method}`);
      api({
        ...args,
        success: (result: T) => {
          try {
            assertOtaPreflightActive(token);
            finish(undefined, result);
          } catch (error) {
            finish(error instanceof Error ? error : new Error(String(error)));
          }
        },
        fail: (error: AnyRecord) => finish(new Error(error?.errMsg || `${method} 失败`))
      });
    } catch (error) {
      finish(error instanceof Error ? error : new Error(String(error)));
    }
  });

const stopOtaPreflight = () => {
  if (!otaPreflightBusy.value) return;
  otaPreflightToken++;
  otaPreflightPending.forEach((cancel) => cancel(new Error('检查已停止')));
  otaPreflightPending.clear();
  otaPreflightBusy.value = false;
  if (runningKey.value === 'otaPreflight') runningKey.value = '';
  otaPreflightProgress.value = '检查已停止，未对设备写入任何数据。';
};

const runOtaPreflight = async () => {
  if (otaPreflightBusy.value || runningKey.value) return;
  const device = currentDevice.value;
  const deviceId = String(device.deviceId || '').trim();
  if (!deviceId) {
    otaPreflightProgress.value = '未取得当前设备 deviceId，请先通过 BLE 页面完成连接。';
    return;
  }

  const token = ++otaPreflightToken;
  otaPreflightBusy.value = true;
  runningKey.value = 'otaPreflight';
  otaPreflightReport.value = null;
  otaPreflightProgress.value = '正在确认系统蓝牙连接…';
  try {
    const connected = await invokeOtaRead<{ devices?: Array<{ deviceId?: string }> }>('getConnectedBluetoothDevices', { services: [] }, token);
    assertOtaPreflightActive(token);
    if (!connected.devices?.some((item) => item.deviceId === deviceId)) {
      throw new Error('系统蓝牙连接列表中未发现当前设备，请重新连接后再检查');
    }

    otaPreflightProgress.value = '正在读取 GATT 服务和特征…';
    const serviceResult = await invokeOtaRead<{ services?: Array<{ uuid?: string }> }>('getBLEDeviceServices', { deviceId }, token);
    const sourceServices = serviceResult.services || [];
    const serviceLimit = 16;
    const services: OtaPreflightService[] = [];
    for (const service of sourceServices.slice(0, serviceLimit)) {
      assertOtaPreflightActive(token);
      const uuid = String(service.uuid || '');
      const serviceView: OtaPreflightService = { uuid, label: otaServiceLabel(uuid), characteristics: [] };
      try {
        const characteristicResult = await invokeOtaRead<{ characteristics?: Array<{ uuid?: string; properties?: AnyRecord }> }>(
          'getBLEDeviceCharacteristics',
          { deviceId, serviceId: uuid },
          token
        );
        serviceView.characteristics = (characteristicResult.characteristics || []).map((item) => ({
          uuid: String(item.uuid || ''),
          properties: Object.entries(item.properties || {}).filter(([, enabled]) => Boolean(enabled)).map(([name]) => name)
        }));
      } catch (error) {
        serviceView.error = error instanceof Error ? error.message : String(error);
      }
      services.push(serviceView);
    }

    otaPreflightProgress.value = '正在读取当前协商 MTU…';
    let mtu: number | null = null;
    let mtuError = '';
    try {
      const mtuResult = await invokeOtaRead<{ mtu?: number }>('getBLEMTU', { deviceId, writeType: 'writeNoResponse' }, token);
      mtu = Number.isFinite(Number(mtuResult.mtu)) ? Number(mtuResult.mtu) : null;
    } catch (error) {
      mtuError = error instanceof Error ? error.message : String(error);
    }
    assertOtaPreflightActive(token);

    const knownOtaServices = services.filter((item) => OTA_SERVICE_LABELS[normalizeBleUuid(item.uuid)]).map((item) => item.label);
    const checks = [
      '已验证系统蓝牙连接列表包含当前设备',
      `已读取 ${services.length}${sourceServices.length > serviceLimit ? ` / ${sourceServices.length}` : ''} 个 GATT 服务及可读特征`,
      mtu ? `当前协商 MTU 为 ${mtu}，ATT 有效载荷上限为 ${Math.max(0, mtu - 3)} 字节` : '未能读取当前协商 MTU'
    ];
    if (!knownOtaServices.length) checks.push('未识别已知升级服务：收到固件后需按厂商协议确认升级入口');
    if (sourceServices.length > serviceLimit) checks.push(`服务数量超过 ${serviceLimit}，本次仅展开前 ${serviceLimit} 个服务`);
    if (mtu && mtu < 23) checks.push('MTU 小于标准 BLE 最小值，禁止进入升级流程');
    const report: OtaPreflightReport = {
      checkedAt: new Date().toISOString(),
      deviceId,
      deviceName: String(device.bleName || device.localName || device.name || device.deviceName || ''),
      mtu,
      mtuError,
      services,
      knownOtaServices,
      checks,
      conclusion: '前置只读检查完成。尚未下载固件、未写入任何 BLE 特征、未切换设备模式；收到升级文件地址后再核对型号、版本、文件格式和升级协议。'
    };
    otaPreflightReport.value = report;
    otaPreflightProgress.value = report.conclusion;
    pushLog('OTA 升级前检查 - 完成', 'success', report);
  } catch (error) {
    if (token !== otaPreflightToken) return;
    const message = error instanceof Error ? error.message : String(error);
    otaPreflightProgress.value = `检查未完成：${message}`;
    pushLog('OTA 升级前检查 - 失败', 'error', { deviceId, error: message });
  } finally {
    if (token === otaPreflightToken) {
      otaPreflightBusy.value = false;
      if (runningKey.value === 'otaPreflight') runningKey.value = '';
    }
  }
};

const copyOtaPreflightReport = () => {
  if (!otaPreflightReport.value) return;
  uni.setClipboardData({ data: JSON.stringify(otaPreflightReport.value, null, 2) });
};

const pushLog = (title: string, status: DebugStatus, detail: unknown) => {
  logs.value.unshift({
    id: ++logSeq.value,
    time: formatClock(),
    title,
    status,
    detail: stringify(detail)
  });
  logs.value = logs.value.slice(0, 80);
};

const getRwLastDataWearFlag = (response?: AnyRecord) => {
  const record = Array.isArray(response?.records) ? response.records[0] : null;
  return typeof record?.isWorn === 'boolean' ? record.isWorn : null;
};

const resolveRwWearHandPosition = (data: number[]) => {
  const value = data[0];
  if (value === 0) return { handPosition: 'left' as const, handPositionText: '左手' };
  if (value === 1) return { handPosition: 'right' as const, handPositionText: '右手' };
  return { handPosition: 'unknown' as const, handPositionText: value == null ? '未返回' : `未知值（${value}）` };
};

const runRwWearProbeStep = async (
  command: string,
  bytes: Uint8Array,
  matcher: (parsed: AnyRecord) => boolean,
  timeoutMs = 7000
): Promise<RwWearProbeStep> => {
  const startedAt = Date.now();
  let commandWritten = false;
  const pendingReply = liveSdk.waitForParsedData(matcher, timeoutMs, { replayRecent: false });
  // The waiter is registered before the write because RW can reply in the same
  // BLE event loop. Attach a handler now so a write failure never leaves an
  // unhandled timeout rejection behind.
  pendingReply.catch(() => undefined);

  try {
    await liveSdk.sendBytes(bytes, `debug/rw-wear-probe/${command}`);
    commandWritten = true;
    const response = (await pendingReply) as AnyRecord;
    return {
      command,
      status: 'response',
      elapsedMs: Date.now() - startedAt,
      response
    };
  } catch (error) {
    return {
      command,
      status: commandWritten ? 'timeout' : 'send_failed',
      elapsedMs: Date.now() - startedAt,
      error: stringify(error)
    };
  }
};

const buildRwWearProbeConclusion = (lastData: RwWearProbeReport['lastData'], wearHand: RwWearProbeReport['wearHand']) => {
  const lastDataConclusion =
    lastData.status !== 'response'
      ? '0x70 未获得可用回包'
      : lastData.isWorn === true
        ? '0x70 解析到 isWorn=true'
        : lastData.isWorn === false
          ? '0x70 解析到 isWorn=false'
          : '0x70 有回包但未解析出 isWorn';
  const handConclusion =
    wearHand.status === 'response'
      ? `0x0268 读取到佩戴位置：${wearHand.handPositionText}（原始 data=${wearHand.dataHex || '空'}）`
      : '0x0268 未获得可用回包';
  return `${lastDataConclusion}；${handConclusion}。佩戴位置是设备设置项，不表示戒指当前是否戴在手上。`;
};

const runRwWearProbe = async () => {
  if (runningKey.value) return;

  const device: AnyRecord = {
    ...currentDevice.value,
    advertis: currentDevice.value.advertis ? { ...currentDevice.value.advertis } : undefined
  };
  const deviceId = String(device.deviceId || '').trim();
  const protocol = resolveRingProtocol(device as any);
  if (!deviceId) {
    uni.showToast({ title: '请先连接 RW 戒指', icon: 'none' });
    return;
  }
  if (protocol !== 'rw') {
    uni.showToast({ title: '当前连接的不是 RW 设备', icon: 'none' });
    return;
  }

  const releaseCommandSession = tryClaimLegacyBleCommandSession(18_000, {
    reason: 'ble-command-debug:rw-wear-probe',
    caller: 'bleCommandDebug.runRwWearProbe',
    deviceId: deviceId || device.mac || device.uniMacId || ''
  });
  if (!releaseCommandSession) {
    uni.showToast({ title: '设备正在同步，请稍后重试', icon: 'none' });
    return;
  }

  runningKey.value = 'rwWearProbe';
  rwWearProbeReport.value = null;
  pushLog('RW 佩戴识别测试 - 开始', 'info', {
    deviceId,
    mac: device.mac || device.advertis?.macInfo || device.uniMacId || '-',
    protocol,
    commands: ['QKeer V2 LastData (0x70)', 'AppRingWearHand 读取 (0x0268)'],
    writeOperation: false,
    note: '本测试只发送读取命令，不启动实时测量、不修改左右手设置。'
  });

  try {
    const ready = await ble.ensureCommunicationReady?.();
    if (!ready) throw new Error('设备通信未就绪，请重新连接后再试');

    const lastDataStep = await runRwWearProbeStep(
      'qkeer-v2-last-data-0x70',
      buildRwQkeerV2LastDataCommand(),
      (parsed) =>
        parsed.type === 'qkeer_v2_last_data' && parsed.protocol === 'rw' && Number(parsed.qkeerCommand) === 0x70
    );

    const lastDataResponse = lastDataStep.response;
    const lastDataRecords = Array.isArray(lastDataResponse?.records) ? lastDataResponse.records : [];
    const lastData = {
      ...lastDataStep,
      isWorn: getRwLastDataWearFlag(lastDataResponse),
      recordsCount: lastDataRecords.length,
      rawHex: toHex(lastDataResponse?.raw)
    };

    const wearHandStep = await runRwWearProbeStep(
      'rw-key-read-0x0268',
      buildRwReadRingWearHandCommand(),
      (parsed) => parsed.type === 'rw_key' && parsed.protocol === 'rw' && Number(parsed.key) === RwKey.AppRingWearHand
    );
    const wearHandResponse = wearHandStep.response;
    const wearHandData = toByteArray(wearHandResponse?.data);
    const wearHand = {
      ...wearHandStep,
      key: Number.isFinite(Number(wearHandResponse?.key)) ? Number(wearHandResponse?.key) : null,
      flag: Number.isFinite(Number(wearHandResponse?.flag)) ? Number(wearHandResponse?.flag) : null,
      data: wearHandData,
      dataHex: toHex(wearHandResponse?.data),
      rawHex: toHex(wearHandResponse?.raw),
      ...resolveRwWearHandPosition(wearHandData)
    };

    const report: RwWearProbeReport = {
      testedAt: new Date().toISOString(),
      device: {
        deviceId,
        mac: String(device.mac || device.advertis?.macInfo || device.uniMacId || ''),
        protocol
      },
      lastData,
      wearHand,
      conclusion: buildRwWearProbeConclusion(lastData, wearHand)
    };
    rwWearProbeReport.value = report;
    const status: DebugStatus =
      lastData.status === 'response' || wearHand.status === 'response' ? 'success' : 'error';
    pushLog('RW 佩戴识别测试 - 报告', status, report);
    appendRingDiagnosticLog('BLE COMMAND DEBUG', 'rw-wear-probe-result', report);
    uni.showToast({ title: status === 'success' ? '测试完成，请复制报告' : '未收到回包，请复制报告', icon: 'none', duration: 2200 });
  } catch (error) {
    const report = {
      testedAt: new Date().toISOString(),
      device: {
        deviceId,
        mac: String(device.mac || device.advertis?.macInfo || device.uniMacId || ''),
        protocol
      },
      conclusion: '测试未完成，请查看错误信息并重新连接设备后重试。',
      error: stringify(error)
    };
    pushLog('RW 佩戴识别测试 - 失败', 'error', report);
    appendRingDiagnosticLog('BLE COMMAND DEBUG', 'rw-wear-probe-failed', report);
    uni.showToast({ title: '测试失败', icon: 'none' });
  } finally {
    releaseCommandSession();
    runningKey.value = '';
  }
};

const copyRwWearProbeReport = () => {
  if (!rwWearProbeReport.value) {
    uni.showToast({ title: '请先执行测试', icon: 'none' });
    return;
  }
  uni.setClipboardData({
    data: JSON.stringify(rwWearProbeReport.value, null, 2),
    success: () => uni.showToast({ title: '佩戴识别报告已复制', icon: 'success' })
  });
};

const isL19LegacyDevice = computed(() => {
  const device = currentDevice.value;
  const name = [device.modelName, device.productName, device.bleName, device.localName, device.name, device.deviceName]
    .filter(Boolean)
    .join(' ');
  return resolveRingProtocol(device as any) === 'legacy' && /L19/i.test(name);
});

const getL19PpgFrameSignature = (raw: number[]) => {
  const byte = (index: number) => (raw[index] == null ? '--' : raw[index].toString(16).padStart(2, '0').toUpperCase());
  return `${byte(0)}:${byte(2)}:${byte(3)} len=${raw.length}`;
};

// The documented L19 0x32/0x01 waveform frame has a six-byte header followed
// by N fourteen-byte records: red PPG, infrared PPG, and X/Y/Z acceleration.
const getL19WaveformSampleRecordCount = (raw: number[]) => {
  if (raw[2] !== 0x32 || raw[3] !== 0x01 || raw.length < 6) return 0;
  const count = raw[5] || 0;
  const payloadLength = raw.length - 6;
  return count > 0 && payloadLength === count * 14 ? count : 0;
};

const readSignedInt16LE = (raw: number[], offset: number) => {
  const value = (raw[offset] || 0) | ((raw[offset + 1] || 0) << 8);
  return value & 0x8000 ? value - 0x10000 : value;
};

const readSignedInt32LE = (raw: number[], offset: number) => {
  const value =
    (raw[offset] || 0) +
    ((raw[offset + 1] || 0) << 8) +
    ((raw[offset + 2] || 0) << 16) +
    ((raw[offset + 3] || 0) * 0x1000000);
  return value >= 0x80000000 ? value - 0x100000000 : value;
};

const decodeL19BloodOxygenPpgFrame = (raw: number[]): L19BloodOxygenPpgSample[] => {
  const count = getL19WaveformSampleRecordCount(raw);
  if (!count) return [];
  const sequence = raw[4] || 0;
  return Array.from({ length: count }, (_, index) => {
    const offset = 6 + index * 14;
    return {
      sequence,
      index,
      red: readSignedInt32LE(raw, offset),
      infrared: readSignedInt32LE(raw, offset + 4),
      accelerationX: readSignedInt16LE(raw, offset + 8),
      accelerationY: readSignedInt16LE(raw, offset + 10),
      accelerationZ: readSignedInt16LE(raw, offset + 12)
    };
  });
};

const stopL19PpgProbe = () => {
  if (l19PpgProbeTimer) {
    clearTimeout(l19PpgProbeTimer);
    l19PpgProbeTimer = null;
  }
  stopL19PpgRawSubscription?.();
  stopL19PpgRawSubscription = null;
  releaseL19PpgCommandSession?.();
  releaseL19PpgCommandSession = null;
  if (runningKey.value === 'l19PpgProbe') runningKey.value = '';
};

const buildL19PpgProbeReport = (): L19PpgProbeReport => {
  const frames = l19PpgProbeFrames.value;
  const summaries = new Map<string, number>();
  for (const frame of frames) summaries.set(frame.signature, (summaries.get(frame.signature) || 0) + 1);
  const candidateFrames = frames.filter((frame) => frame.raw[2] === 0x32 && frame.raw[3] === 0x01);
  const activeMeasureFrames = frames.filter((frame) => frame.raw[2] === 0x32 && frame.raw[3] === 0x00);
  const progressFrames = frames.filter((frame) => frame.raw[2] === 0x32 && frame.raw[3] === 0xff);
  const waveformSampleRecords = candidateFrames.reduce(
    (total, frame) => total + getL19WaveformSampleRecordCount(frame.raw),
    0
  );
  const requestedSampleRecords =
    LEGACY_BLOOD_OXYGEN_PPG_PROBE_DURATION_SECONDS * LEGACY_BLOOD_OXYGEN_PPG_PROBE_SAMPLE_RATE_HZ;
  const requestedRateCoveragePercent = requestedSampleRecords
    ? Math.min(100, Math.round((waveformSampleRecords / requestedSampleRecords) * 1000) / 10)
    : 0;
  const waveformFrames = candidateFrames.filter((frame) => getL19WaveformSampleRecordCount(frame.raw) > 0);
  const firstWaveformFrame = waveformFrames.at(0);
  const lastWaveformFrame = waveformFrames.at(-1);
  const observedDurationMs =
    firstWaveformFrame && lastWaveformFrame ? Math.max(0, lastWaveformFrame.receivedAt - firstWaveformFrame.receivedAt) : 0;
  const observedSampleRateHz =
    waveformSampleRecords > 0 && observedDurationMs > 0
      ? Math.round((waveformSampleRecords * 1000 * 10) / observedDurationMs) / 10
      : null;
  const progressPercent = progressFrames.reduce((maximum, frame) => Math.max(maximum, Number(frame.raw[4]) || 0), 0);
  const measurementCompleted = progressPercent >= 100;
  const decodedSamplePreview = waveformFrames.flatMap((frame) => decodeL19BloodOxygenPpgFrame(frame.raw)).slice(0, 20);
  const activeMeasureStatuses = activeMeasureFrames
    .map((frame) => frame.raw[4])
    .filter((status): status is number => Number.isFinite(status));
  const endedByUnwornStatus = activeMeasureStatuses.at(-1) === 0x00;
  const sampleFrames = [...frames.slice(0, 12), ...frames.slice(12).slice(-12)].map((frame) => ({
    receivedAt: new Date(frame.receivedAt).toISOString(),
    signature: frame.signature,
    rawHex: frame.rawHex
  }));
  const error = l19PpgProbeError.value || undefined;
  const conclusion = error
    ? `PPG 探测未完成：${error}`
    : candidateFrames.length > 0 && endedByUnwornStatus
      ? `收到 ${waveformSampleRecords} 组 0x32/0x01 原始采样记录；设备随后回报“未佩戴”，波形流提前结束。请贴紧皮肤并保持静止后重试。`
      : candidateFrames.length > 0 && measurementCompleted
        ? `60 秒采集完成：收到 ${waveformSampleRecords} 组 0x32/0x01 原始采样记录，设备实际回传约 ${observedSampleRateHz ?? '-'} Hz。`
        : candidateFrames.length > 0
          ? `收到 ${waveformSampleRecords} 组 0x32/0x01 原始采样记录；当前进度 ${progressPercent}%，请保持佩戴直至采集结束。`
      : activeMeasureFrames.length > 10
        ? '收到大量 0x32/0x00 测量状态帧，但尚未收到文档定义的 0x32/0x01 波形帧。'
        : frames.length > 0
          ? '只收到常规测量或进度通知，当前这次探测尚未证明存在原始 PPG 波形流。'
          : '未收到蓝牙通知；请确认戒指佩戴、连接和通知特征均正常后重试。';
  const device = currentDevice.value;
  return {
    testedAt: new Date(l19PpgProbeStartedAt.value || Date.now()).toISOString(),
    finishedAt: new Date().toISOString(),
    device: {
      deviceId: String(device.deviceId || ''),
      name: String(device.bleName || device.localName || device.name || device.deviceName || ''),
      protocol: resolveRingProtocol(device as any),
      serviceId: String(device.serviceId || ''),
      notifyCharacteristicId: String(device.dataCharId || '')
    },
    request: {
      command: 'legacy-0x32-0x00',
      rawHex: l19PpgProbeCommandHex.value,
      durationSeconds: LEGACY_BLOOD_OXYGEN_PPG_PROBE_DURATION_SECONDS,
      requestedSampleRateHz: LEGACY_BLOOD_OXYGEN_PPG_PROBE_SAMPLE_RATE_HZ,
      waveformUploadRequested: true,
      progressUploadRequested: true,
      rrIntervalUploadRequested: false
    },
    notifications: {
      receivedFrames: l19PpgProbeFrameCount.value,
      retainedFrames: frames.length,
      droppedFrames: l19PpgProbeDroppedFrameCount.value,
      waveformCandidateFrames: candidateFrames.length,
      waveformSampleRecords,
      requestedSampleRecords,
      requestedRateCoveragePercent,
      observedDurationMs,
      observedSampleRateHz,
      activeMeasureFrames: activeMeasureFrames.length,
      progressFrames: progressFrames.length,
      progressPercent,
      measurementCompleted,
      activeMeasureStatuses,
      endedByUnwornStatus,
      signatures: [...summaries.entries()]
        .map(([signature, count]) => ({ signature, count }))
        .sort((left, right) => right.count - left.count || left.signature.localeCompare(right.signature)),
      decodedSamplePreview,
      sampleFrames
    },
    conclusion,
    ...(error ? { error } : {})
  };
};

const finishL19PpgProbe = () => {
  if (!l19PpgProbeStartedAt.value) return;
  stopL19PpgProbe();
  l19PpgProbeReport.value = buildL19PpgProbeReport();
  pushLog('L19 PPG 波形测试 - 报告', l19PpgProbeError.value ? 'error' : 'success', l19PpgProbeReport.value);
  uni.showToast({ title: l19PpgProbeError.value ? 'PPG 测试失败' : '测试完成，请复制报告', icon: 'none', duration: 2200 });
};

const clearL19PpgProbe = () => {
  stopL19PpgProbe();
  l19PpgProbeReport.value = null;
  l19PpgProbeStartedAt.value = 0;
  l19PpgProbeCommandHex.value = '';
  l19PpgProbeFrames.value = [];
  l19PpgProbeFrameCount.value = 0;
  l19PpgProbeDroppedFrameCount.value = 0;
  l19PpgProbeError.value = '';
};

const runL19PpgProbe = async () => {
  if (runningKey.value) return;
  if (!isL19LegacyDevice.value) {
    uni.showToast({ title: '请先连接 L19 戒指', icon: 'none' });
    return;
  }

  const device = { ...currentDevice.value } as AnyRecord;
  const deviceId = String(device.deviceId || '').trim();
  const releaseCommandSession = tryClaimLegacyBleCommandSession(
    (LEGACY_BLOOD_OXYGEN_PPG_PROBE_DURATION_SECONDS * 1000) + L19_PPG_PROBE_FINISH_GRACE_MS + 3000,
    {
      reason: 'ble-command-debug:l19-ppg-probe',
      caller: 'bleCommandDebug.runL19PpgProbe',
      deviceId: deviceId || String(device.mac || device.uniMacId || '')
    }
  );
  if (!releaseCommandSession) {
    uni.showToast({ title: '设备正在同步，请稍后重试', icon: 'none' });
    return;
  }

  try {
    const ready = await ble.ensureCommunicationReady?.();
    if (!ready) throw new Error('设备通信未就绪，请重新连接后再试');
  } catch (error) {
    releaseCommandSession();
    const message = error instanceof Error ? error.message : String(error);
    pushLog('L19 PPG 波形测试 - 失败', 'error', { deviceId, error: message });
    uni.showToast({ title: message, icon: 'none' });
    return;
  }

  clearL19PpgProbe();
  releaseL19PpgCommandSession = releaseCommandSession;
  runningKey.value = 'l19PpgProbe';
  l19PpgProbeStartedAt.value = Date.now();
  const command = buildLegacyCommandBytes(0x32, 0x00, { payload: buildLegacyBloodOxygenPpgWaveformProbePayload() });
  l19PpgProbeCommandHex.value = toHex(Array.from(command));
  stopL19PpgRawSubscription = liveSdk.subscribeRawNotifications((notification) => {
    if (notification.protocol !== 'legacy' || notification.receivedAt < l19PpgProbeStartedAt.value) return;
    if (deviceId && notification.deviceId && notification.deviceId !== deviceId) return;

    l19PpgProbeFrameCount.value += 1;
    if (l19PpgProbeFrames.value.length >= L19_PPG_PROBE_MAX_CAPTURED_FRAMES) {
      l19PpgProbeDroppedFrameCount.value += 1;
      return;
    }
    const raw = [...notification.raw];
    l19PpgProbeFrames.value.push({
      receivedAt: notification.receivedAt,
      raw,
      rawHex: toHex(raw),
      signature: getL19PpgFrameSignature(raw)
    });
  });

  pushLog('L19 PPG 波形测试 - 开始', 'info', {
    deviceId,
    protocol: resolveRingProtocol(device as any),
    command: '0x32/0x00',
    rawHex: l19PpgProbeCommandHex.value,
    durationSeconds: LEGACY_BLOOD_OXYGEN_PPG_PROBE_DURATION_SECONDS,
    requestedSampleRateHz: LEGACY_BLOOD_OXYGEN_PPG_PROBE_SAMPLE_RATE_HZ,
    note: '仅本地保留原始蓝牙通知用于协议验证，不上传、不写入健康数据。'
  });
  try {
    await liveSdk.sendBytes(command, 'debug/l19-ppg-probe');
  l19PpgProbeTimer = setTimeout(
    finishL19PpgProbe,
    (LEGACY_BLOOD_OXYGEN_PPG_PROBE_DURATION_SECONDS * 1000) + L19_PPG_PROBE_FINISH_GRACE_MS
  );
    uni.showToast({ title: '开始采集，请保持佩戴', icon: 'none' });
  } catch (error) {
    l19PpgProbeError.value = error instanceof Error ? error.message : String(error);
    finishL19PpgProbe();
  }
};

const copyL19PpgProbeReport = () => {
  if (!l19PpgProbeReport.value) {
    uni.showToast({ title: '请先完成测试', icon: 'none' });
    return;
  }
  uni.setClipboardData({
    data: JSON.stringify(l19PpgProbeReport.value, null, 2),
    success: () => uni.showToast({ title: 'PPG 测试报告已复制', icon: 'success' })
  });
};

const waitForReply = (matcher: (record: AnyRecord) => boolean, timeoutMs: number) =>
  new Promise<AnyRecord | null>((resolve) => {
    const startedAt = Date.now() - 1000;
    let settled = false;
    let stopWatch: (() => void) | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;

    const finish = (record: AnyRecord | null) => {
      if (settled) return;
      settled = true;
      if (timer) {
        clearTimeout(timer);
        pendingTimers.delete(timer);
      }
      if (stopWatch) stopWatch();
      resolve(record);
    };

    stopWatch = watch(
      mergedRecords,
      (records) => {
        const hit = records.find((record) => {
          const timestamp = getRecordTimestamp(record);
          return (!timestamp || timestamp >= startedAt) && matcher(record);
        });
        if (hit) finish(hit);
      },
      { immediate: true }
    );

    timer = setTimeout(() => finish(null), timeoutMs);
    pendingTimers.add(timer);
  });

const typeContains = (record: AnyRecord, patterns: string[]) => {
  const target = [
    record.type,
    record.name,
    record.event,
    record.command,
    record.cmd,
    record.measureType,
    record.metricType,
    record.payloadType
  ]
    .map(normalizeText)
    .join('|');
  return patterns.some((pattern) => target.includes(pattern));
};

const normalizeTimestampMs = (value: unknown) => {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value > 0 && value < 100000000000 ? value * 1000 : value;
  }
  if (typeof value === 'string') {
    const parsed = Date.parse(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  return 0;
};

const formatDateTime = (timestamp: unknown) => {
  const value = normalizeTimestampMs(timestamp);
  if (!value) return '-';
  const date = new Date(value);
  const pad = (item: number) => String(item).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
};

const readHistoryRecords = (result: unknown): AnyRecord[] => {
  const item = unwrap<AnyRecord>(result);
  const candidates = [
    item?.records,
    item?.parsed?.records,
    item?.data?.records,
    item?.data?.parsed?.records,
    item?.result?.records,
    item?.result?.parsed?.records
  ];
  for (const candidate of candidates) {
    if (Array.isArray(candidate)) return candidate.filter(Boolean) as AnyRecord[];
  }
  return [];
};

const getLastNightSleepWindow = () => {
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, 21, 0, 0, 0);
  const end = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 11, 0, 0, 0);
  return { start: start.getTime(), end: end.getTime() };
};

const summarizeHistoryResult = (result: unknown) => {
  const item = unwrap<AnyRecord>(result) || {};
  const records = readHistoryRecords(item);
  const timestamps = records
    .map((record) => normalizeTimestampMs(getRecordTimestamp(record)))
    .filter((value) => value > 0);
  const lastNightWindow = getLastNightSleepWindow();
  const lastNightRecords = records.filter((record) => {
    const timestamp = normalizeTimestampMs(getRecordTimestamp(record));
    return timestamp >= lastNightWindow.start && timestamp <= lastNightWindow.end;
  });
  const typeCount = records.reduce<Record<string, number>>((acc, record) => {
    const type = String(record.type || record.name || record.event || record.dataType || 'unknown');
    acc[type] = (acc[type] || 0) + 1;
    return acc;
  }, {});
  const sleepSamples = records
    .filter((record) => record.sleepState !== undefined || record.sleep_state !== undefined || typeContains(record, ['sleep']))
    .slice(0, 30);
  return {
    status: item.status ?? item.data?.status ?? '-',
    uploaded: item.uploaded ?? item.data?.uploaded ?? false,
    deleted: item.deleted ?? item.data?.deleted ?? false,
    recordCount: records.length,
    minTime: timestamps.length ? formatDateTime(Math.min(...timestamps)) : '-',
    maxTime: timestamps.length ? formatDateTime(Math.max(...timestamps)) : '-',
    lastNightWindow: `${formatDateTime(lastNightWindow.start)} ~ ${formatDateTime(lastNightWindow.end)}`,
    lastNightRecordCount: lastNightRecords.length,
    lastNightSleepRecordCount: lastNightRecords.filter(
      (record) => record.sleepState !== undefined || record.sleep_state !== undefined || typeContains(record, ['sleep'])
    ).length,
    typeCount,
    sleepSampleCount: sleepSamples.length,
    sleepSamples
  };
};

const commandConfigs: CommandConfig[] = [
  {
    key: 'oxygen',
    label: '血氧测量',
    desc: '期待 active_OxyGenMeasure 回执',
    timeoutMs: 30000,
    run: () => Promise.resolve(ble.sendOxyGenCommand?.()),
    matcher: (record) =>
      typeContains(record, ['oxygen', 'oxygenmeasure', 'oxygen_measure', 'oxygenmeasure', 'active_oxygen', 'active_oxygenmeasure', 'oxygen']) ||
      typeContains(record, ['oxygen', 'oxygenmeasure', 'oxygen_measure', 'oxygenmeasure', 'oxygen']) ||
      typeContains(record, ['oxygen', 'oxygenmeasure', 'oxygen_measure', 'oxygenmeasure', 'oxygen', 'oxygen']) ||
      typeContains(record, ['oxygen', 'oxy']) ||
      record.type === 'active_OxyGenMeasure',
    timeoutText: '30秒内未收到 active_OxyGenMeasure / 血氧回执'
  },
  {
    key: 'heart',
    label: '心率/HRV测量',
    desc: '期待心率或 HRV 测量回执',
    timeoutMs: 30000,
    run: () => Promise.resolve(ble.sendActiveMeasureCommand?.()),
    matcher: (record) => typeContains(record, ['heartrate', 'heart_rate', 'hrv', 'active_heart']) || record.type === 'active_HeartRateMeasure',
    timeoutText: '30秒内未收到心率/HRV回执'
  },
  {
    key: 'temperature',
    label: '皮肤温度',
    desc: '期待温度测量回执',
    timeoutMs: 30000,
    run: () => Promise.resolve(ble.sendBodyTemperatureCommand?.()),
    matcher: (record) => typeContains(record, ['temperature', 'bodytemperature', 'temp']),
    timeoutText: '30秒内未收到皮肤温度回执'
  },
  {
    key: 'battery',
    label: '读取电量',
    desc: '读取电量/充电状态',
    timeoutMs: 12000,
    run: () => Promise.resolve(ble.readBattery?.() ?? ble.sendBatteryCommand?.()),
    matcher: (record) => typeContains(record, ['battery']) || record.battery !== undefined || record.valueName === 'battery',
    timeoutText: '12秒内未收到电量回执'
  },
  {
    key: 'deviceTime',
    label: '读取设备时间',
    desc: '确认设备时间命令是否有回包',
    timeoutMs: 12000,
    run: () => Promise.resolve(ble.readDeviceTime?.()),
    matcher: (record) => typeContains(record, ['time', 'devicetime', 'device_time']),
    timeoutText: '12秒内未收到设备时间回执'
  },
  {
    key: 'firmware',
    label: '固件版本',
    desc: '读取固件版本',
    timeoutMs: 12000,
    run: () => Promise.resolve(ble.readFirmwareVersion?.() ?? ble.sendFirmwareVersion?.()),
    matcher: (record) => typeContains(record, ['firmware', 'hardwareversion', 'version']),
    timeoutText: '12秒内未收到固件版本回执'
  },
  {
    key: 'software',
    label: '软件版本',
    desc: '读取软件版本',
    timeoutMs: 12000,
    run: () => Promise.resolve(ble.readSoftwareVersion?.() ?? ble.sendSoftwareVersion?.()),
    matcher: (record) => typeContains(record, ['software', 'softwareversion', 'version']),
    timeoutText: '12秒内未收到软件版本回执'
  },
  {
    key: 'historyAll',
    label: '全量历史',
    desc: '读取设备全部历史数据，skipUpload=true，仅用于排查设备是否返回昨晚数据',
    timeoutMs: 90000,
    run: async () => {
      const result = await ble.readLocalData?.(true, '', undefined, {
        timeoutMs: 90000,
        skipUpload: true,
        silentUploadStatus: true
      });
      return summarizeHistoryResult(result);
    },
    skipWait: true
  }
];

const commandRows = computed(() =>
  commandConfigs.map((item) => ({
    ...item,
    disabled: Boolean(runningKey.value) && runningKey.value !== item.key,
    running: runningKey.value === item.key
  }))
);

const runCommand = async (config: CommandConfig) => {
  if (runningKey.value) return;
  // Keep an immutable identity for the whole command. A physical disconnect
  // clears the stores, so recovery must not read its target from page state.
  const commandTarget: AnyRecord = {
    ...currentDevice.value,
    advertis: currentDevice.value.advertis ? { ...currentDevice.value.advertis } : undefined
  };
  // readLocalData owns its history lease; pre-claiming here makes runWithReady wait on itself.
  const releaseCommandSession = config.key === 'historyAll' ? () => undefined : tryClaimLegacyBleCommandSession(config.timeoutMs, {
    reason: `ble-command-debug:${config.key}`,
    caller: 'bleCommandDebug.runCommand',
    deviceId: commandTarget.deviceId || commandTarget.mac || commandTarget.uniMacId || ''
  });
  if (!releaseCommandSession) {
    uni.showToast({ title: '设备正在同步，请稍后重试', icon: 'none' });
    return;
  }
  runningKey.value = config.key;
  pushLog(`${config.label} - 发送`, 'info', {
    deviceId: commandTarget.deviceId || '-',
    mac: commandTarget.mac || commandTarget.uniMacId || '-',
    expect: config.desc
  });

  let shouldRecoverHistoryChannel = false;
  try {
    const commandResult = await config.run();
    pushLog(`${config.label} - 命令返回`, 'success', commandResult ?? '命令已发出，等待设备通知回执');
  } catch (error) {
    const errorText = stringify(error);
    pushLog(`${config.label} - 命令失败`, 'error', {
      error: errorText,
      device: {
        deviceId: commandTarget.deviceId || '-',
        mac: commandTarget.mac || commandTarget.uniMacId || '-',
        serviceId: commandTarget.serviceId || '-',
        dataCharId: commandTarget.dataCharId || '-',
        connected: connectedText.value
      }
    });
    shouldRecoverHistoryChannel =
      config.key === 'historyAll' &&
      /Ring data listener was cleared|physical-disconnect|disconnected|not connected|未连接/i.test(errorText);
  }

  if (shouldRecoverHistoryChannel) {
    releaseCommandSession();
    try {
      const ready = await ble.recoverCommunicationForDevice?.(commandTarget);
      pushLog(`${config.label} - 连接恢复`, ready ? 'success' : 'error', {
        ready: Boolean(ready),
        deviceId: commandTarget.deviceId || '-',
        mac: commandTarget.mac || commandTarget.uniMacId || '-'
      });
      if (ready) {
        const releaseRetrySession = config.key === 'historyAll' ? () => undefined : tryClaimLegacyBleCommandSession(config.timeoutMs, {
          reason: `ble-command-debug:${config.key}:disconnect-retry`,
          caller: 'bleCommandDebug.runCommand.retry',
          deviceId: commandTarget.deviceId || commandTarget.mac || commandTarget.uniMacId || ''
        });
        if (releaseRetrySession) {
          try {
            const retryResult = await config.run();
            pushLog(`${config.label} - 断连重试返回`, 'success', retryResult ?? '命令已重新发出');
          } catch (retryError) {
            pushLog(`${config.label} - 断连重试失败`, 'error', stringify(retryError));
          } finally {
            releaseRetrySession();
          }
        }
      }
    } catch (recoveryError) {
      pushLog(`${config.label} - 连接恢复失败`, 'error', stringify(recoveryError));
    }
    runningKey.value = '';
    return;
  }

  if (config.skipWait) {
    releaseCommandSession();
    runningKey.value = '';
    return;
  }
  if (!config.matcher) {
    pushLog(`${config.label} - 配置错误`, 'error', '当前命令缺少回执匹配规则');
    releaseCommandSession();
    runningKey.value = '';
    return;
  }
  const reply = await waitForReply(config.matcher, config.timeoutMs);
  if (reply) {
    pushLog(`${config.label} - 收到回执`, 'success', reply);
  } else {
    pushLog(`${config.label} - 等待超时`, 'error', config.timeoutText);
  }
  releaseCommandSession();
  runningKey.value = '';
};

const clearLogs = () => {
  logs.value = [];
};

const jumpOtaUpgrade = (useTestPackage = false) => {
  const query = useTestPackage
    ? `?otaTest=1&version=${encodeURIComponent(OTA_TEST_PACKAGE.version)}&source=ble-preflight`
    : '';
  uni.navigateTo({ url: `/pagesA/mines/otaUpgrade${query}` });
};

// 升级中断时戒指可能只广播 PPlusOTA，无法完成常规 GATT 连接和前置检查。
// 此入口只打开恢复升级页；真正开始传输仍需测试人员在下一页主动确认。
const jumpOtaBootRecovery = () => {
  if (runningKey.value) return;
  const query = [
    'otaTest=1',
    'otaRecovery=1',
    `version=${encodeURIComponent(OTA_TEST_PACKAGE.version)}`,
    'source=ble-boot-recovery'
  ].join('&');
  uni.navigateTo({ url: `/pagesA/mines/otaUpgrade?${query}` });
};

const executeFactoryReset = async () => {
  if (runningKey.value) return;
  runningKey.value = 'factoryReset';
  pushLog('恢复出厂设置 - 开始', 'info', {
    deviceId: currentDevice.value.deviceId || '-',
    mac: currentDevice.value.mac || currentDevice.value.uniMacId || '-'
  });
  try {
    const ready = await ble.ensureCommunicationReady?.();
    if (!ready) throw new Error('设备未连接，请重新连接后再试');
    if (typeof ble.sendFactoryResetWithTimeCommand !== 'function') {
      throw new Error('当前设备不支持恢复出厂设置');
    }
    await ble.sendFactoryResetWithTimeCommand();
    pushLog('恢复出厂设置 - 命令已发送', 'success', '设备将清除数据并重新启动');
    uni.showToast({ title: '恢复命令已发送', icon: 'success' });
  } catch (error) {
    pushLog('恢复出厂设置 - 失败', 'error', error);
    uni.showToast({ title: '恢复出厂失败', icon: 'none' });
  } finally {
    runningKey.value = '';
  }
};

const handleFactoryReset = () => {
  if (runningKey.value) return;
  uni.showModal({
    title: '恢复出厂设置',
    content: '此操作会清除戒指内的数据，确定继续吗？',
    confirmText: '确定恢复',
    confirmColor: '#ef4444',
    success: (result) => {
      if (result.confirm) void executeFactoryReset();
    }
  });
};

onBeforeUnmount(() => {
  stopL19PpgProbe();
  stopOtaPreflight();
  pendingTimers.forEach((timer) => clearTimeout(timer));
  pendingTimers.clear();
});
</script>

<template>
  <view class="debug-page" :class="{ 'v13-page v13-subpage v13-mine-detail': isV13 }">
    <view class="debug-card">
      <view class="section-head">
        <view class="section-title">当前设备</view>
        <view class="section-status" :class="{ connected: connectedText === '已连接' }">{{ connectedText }}</view>
      </view>
      <view v-for="row in deviceRows" :key="row[0]" class="kv-row">
        <text class="kv-label">{{ row[0] }}</text>
        <text class="kv-value" selectable>{{ row[1] }}</text>
      </view>
    </view>

    <view class="debug-card">
      <view class="section-head">
        <view class="section-title">OTA 升级前检查</view>
        <view class="section-status" :class="{ connected: otaPreflightReport }">{{ otaPreflightBusy ? '检查中' : otaPreflightReport ? '已完成' : '待检查' }}</view>
      </view>
      <view class="battery-test-guide">
        本检查只读取当前戒指的系统连接状态、GATT 服务/特征和已协商 MTU，用于确认后续升级条件。
        不下载固件、不写入任何特征、不切换 BOOT/升级模式、不重启或断开设备。
      </view>
      <view class="battery-test-grid">
        <button class="period-test-btn" :disabled="Boolean(runningKey)" @click="runOtaPreflight">{{ otaPreflightBusy ? '检查中…' : '开始前置检查' }}</button>
        <button class="period-test-btn danger" :disabled="!otaPreflightBusy" @click="stopOtaPreflight">停止检查</button>
        <button class="period-test-btn secondary" :disabled="!otaPreflightReport || otaPreflightBusy" @click="copyOtaPreflightReport">复制检查报告</button>
        <button class="period-test-btn secondary" :disabled="!otaPreflightReport || otaPreflightBusy || Boolean(runningKey)" @click="jumpOtaUpgrade(true)">进入 2.8.8.6 测试升级</button>
      </view>
      <view class="battery-test-guide">{{ otaPreflightProgress }}</view>
      <view v-if="!currentDevice.deviceId" class="ota-recovery-panel">
        <view class="ota-recovery-title">升级失败恢复</view>
        <view class="hint recovery-hint">若设备名称已变为 PPlusOTA，无需先完成常规连接；请保持附近仅有待恢复设备，然后进入恢复升级。</view>
        <button class="period-test-btn ota-recovery-button" :disabled="Boolean(runningKey)" @click="jumpOtaBootRecovery">恢复 PPlusOTA 升级</button>
      </view>
      <view class="hint">升级前请保持戒指电量充足、手机蓝牙开启、设备在近距离且应用保持前台。拿到升级文件后，将按此报告核对目标型号、当前版本、文件格式和服务协议。</view>
      <view v-if="otaPreflightReport" class="history-report">
        <view class="period-test-title">{{ otaPreflightReport.deviceName || '当前设备' }} · {{ otaPreflightReport.deviceId }}</view>
        <view class="hint">检查时间：{{ otaPreflightReport.checkedAt }}；MTU：{{ otaPreflightReport.mtu || '未读取' }}{{ otaPreflightReport.mtuError ? `（${otaPreflightReport.mtuError}）` : '' }}</view>
        <view v-for="(check, index) in otaPreflightReport.checks" :key="index" class="history-check-row">
          <view class="history-check-result">{{ check }}</view>
        </view>
        <view v-for="service in otaPreflightReport.services" :key="service.uuid" class="history-check-row">
          <view class="history-check-label">{{ service.label }} · {{ service.uuid }}</view>
          <view v-if="service.error" class="history-check-warning">特征读取失败：{{ service.error }}</view>
          <view v-else-if="!service.characteristics.length" class="hint">未返回特征</view>
          <view v-for="characteristic in service.characteristics" :key="characteristic.uuid" class="hint">特征 {{ characteristic.uuid }} · {{ characteristic.properties.join(' / ') || '无属性' }}</view>
        </view>
      </view>
    </view>

    <view class="debug-card">
      <view class="section-head">
        <view class="section-title">RW 佩戴位置与状态测试</view>
        <view class="section-status" :class="{ connected: rwWearProbeReport }">
          {{ runningKey === 'rwWearProbe' ? '测试中' : rwWearProbeReport ? '已完成' : '待测试' }}
        </view>
      </view>
      <view class="battery-test-guide">
        只读取两条协议回包：QKeer V2 LastData（0x70）及 AppRingWearHand（0x0268）。不会启动心率/血氧测量，也不会写入左右手设置或修改戒指数据。
      </view>
      <view class="hint">
        0x0268 读取设备设置的佩戴位置：0=左手、1=右手；它不能表示戒指当前是否戴在手上。0x70 用于验证是否存在独立的佩戴状态回包。
      </view>
      <view class="battery-test-grid">
        <button
          class="period-test-btn"
          :class="{ running: runningKey === 'rwWearProbe' }"
          :disabled="Boolean(runningKey)"
          @click="runRwWearProbe"
        >
          {{ runningKey === 'rwWearProbe' ? '读取中（约14秒）...' : '开始佩戴识别测试' }}
        </button>
        <button class="period-test-btn secondary" :disabled="!rwWearProbeReport || Boolean(runningKey)" @click="copyRwWearProbeReport">
          复制佩戴识别报告
        </button>
      </view>
      <view v-if="rwWearProbeReport" class="history-report">
        <view class="period-test-title">{{ rwWearProbeReport.conclusion }}</view>
        <view class="history-check-row">
          <view class="history-check-label">0x70 · LastData</view>
          <view class="history-check-result">
            {{ rwWearProbeReport.lastData.status }}；isWorn：{{ rwWearProbeReport.lastData.isWorn === null ? '未解析' : rwWearProbeReport.lastData.isWorn ? 'true' : 'false' }}；回包记录数：{{ rwWearProbeReport.lastData.recordsCount }}；耗时：{{ rwWearProbeReport.lastData.elapsedMs }} ms
          </view>
        </view>
        <view class="history-check-row">
          <view class="history-check-label">0x0268 · AppRingWearHand</view>
          <view class="history-check-result">
            {{ rwWearProbeReport.wearHand.status }}；佩戴位置：{{ rwWearProbeReport.wearHand.handPositionText }}；flag：{{ rwWearProbeReport.wearHand.flag ?? '-' }}；data：{{ rwWearProbeReport.wearHand.dataHex || '空' }}；耗时：{{ rwWearProbeReport.wearHand.elapsedMs }} ms
          </view>
        </view>
      </view>
    </view>

    <view class="debug-card">
      <view class="section-head">
        <view class="section-title">L19 PPG 原始波形测试</view>
        <view class="section-status" :class="{ connected: l19PpgProbeReport }">
          {{ runningKey === 'l19PpgProbe' ? '采集中' : l19PpgProbeReport ? '已完成' : '待测试' }}
        </view>
      </view>
      <view class="battery-test-guide">
        仅对已连接的 L19 戒指发送 60 秒 0x32 血氧波形请求，记录红光、红外与三轴加速度原始帧。
      </view>
      <view class="hint">
        按协议请求 50 Hz；报告会显示设备实际回传频率。每条波形记录为红光、红外、X/Y/Z 加速度。原始帧只保留在本次测试报告中，不上传后台、不写入健康数据。
      </view>
      <view class="battery-test-grid">
        <button
          class="period-test-btn"
          :class="{ running: runningKey === 'l19PpgProbe' }"
          :disabled="Boolean(runningKey) || !isL19LegacyDevice"
          @click="runL19PpgProbe"
        >
          {{ runningKey === 'l19PpgProbe' ? '采集中（约65秒）...' : '开始 60 秒 PPG 波形测试' }}
        </button>
        <button class="period-test-btn secondary" :disabled="!l19PpgProbeReport || Boolean(runningKey)" @click="copyL19PpgProbeReport">
          复制 PPG 测试报告
        </button>
        <button class="period-test-btn secondary" :disabled="Boolean(runningKey)" @click="clearL19PpgProbe">清空测试结果</button>
      </view>
      <view v-if="!isL19LegacyDevice" class="hint">请先连接名称含 L19 的 Legacy 戒指后再测试。</view>
      <view v-if="l19PpgProbeReport" class="history-report">
        <view class="period-test-title">{{ l19PpgProbeReport.conclusion }}</view>
        <view class="history-check-row">
          <view class="history-check-label">采集结果</view>
          <view class="history-check-result">
            收到 {{ l19PpgProbeReport.notifications.receivedFrames }} 帧；保留 {{ l19PpgProbeReport.notifications.retainedFrames }} 帧；
            波形帧 {{ l19PpgProbeReport.notifications.waveformCandidateFrames }}；
            原始采样 {{ l19PpgProbeReport.notifications.waveformSampleRecords }} 组；
            实测约 {{ l19PpgProbeReport.notifications.observedSampleRateHz || '-' }} Hz；
            进度 {{ l19PpgProbeReport.notifications.progressPercent }}%；
            0x32/0x00 帧 {{ l19PpgProbeReport.notifications.activeMeasureFrames }}。
          </view>
        </view>
        <view v-if="l19PpgProbeReport.error" class="history-check-row">
          <view class="history-check-warning">{{ l19PpgProbeReport.error }}</view>
        </view>
      </view>
    </view>

    <view class="debug-card">
      <view class="section-head">
        <view class="section-title">命令按钮集合</view>
        <button class="clear-btn" size="mini" @click="clearLogs">清空日志</button>
      </view>
      <view class="button-grid">
        <button
          v-for="item in commandRows"
          :key="item.key"
          class="cmd-btn"
          :class="{ running: item.running }"
          :disabled="item.disabled || item.running"
          @click="runCommand(item)"
        >
          {{ item.running ? '等待回执...' : item.label }}
        </button>
      </view>
      <view class="hint">用于临时验证 D7 等设备命令回执。血氧会等待 30 秒，超时会明确记录“未收到回执”。</view>

      <view class="period-test">
        <view class="period-test-head">
          <view>
            <view class="period-test-title">设备维护</view>
            <view class="period-test-desc">仅供测试人员执行 OTA 或恢复出厂设置</view>
          </view>
        </view>
        <view class="maintenance-button-grid">
          <button class="period-test-btn" :disabled="Boolean(runningKey)" @click="jumpOtaUpgrade()">OTA 升级</button>
          <button
            class="period-test-btn danger"
            :class="{ running: runningKey === 'factoryReset' }"
            :disabled="Boolean(runningKey)"
            @click="handleFactoryReset"
          >
            {{ runningKey === 'factoryReset' ? '恢复中...' : '恢复出厂设置' }}
          </button>
        </view>
      </view>
    </view>

    <view class="debug-card">
      <view class="section-title">命令日志</view>
      <view v-if="!logs.length" class="empty">暂无命令日志</view>
      <view v-for="log in logs" :key="log.id" class="log-item" :class="`log-${log.status}`">
        <view class="log-title">
          <text>{{ log.title }}</text>
          <text class="log-time">{{ log.time }}</text>
        </view>
        <text class="log-detail" selectable>{{ log.detail }}</text>
      </view>
    </view>

    <view class="debug-card">
      <view class="section-title">最近回执 / 解析数据</view>
      <view v-if="!latestRecordViews.length" class="empty">暂无回执数据</view>
      <view v-for="record in latestRecordViews" :key="record.key" class="record-item">
        <view class="record-title">
          <text>{{ record.title }}</text>
          <text class="record-time">{{ record.time }}</text>
        </view>
        <text class="record-json" selectable>{{ record.json }}</text>
      </view>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.history-report { margin-top: 24rpx; padding-top: 20rpx; border-top: 1px solid #e5e7eb; }
.history-check-row { padding: 16rpx 0; border-bottom: 1px solid #f1f5f9; }
.history-check-label { font-size: 26rpx; color: #1f2937; }
.history-check-result { margin-top: 8rpx; font-size: 24rpx; line-height: 1.6; color: #2563eb; word-break: break-all; }
.history-check-warning { color: #b45309; }
.debug-page {
  min-height: 100vh;
  padding: 28rpx;
  box-sizing: border-box;
  background: #f1f3f6;
}

.debug-card {
  margin-bottom: 24rpx;
  padding: 28rpx;
  border-radius: 28rpx;
  background: #fff;
}

.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 18rpx;
}

.section-title {
  color: #111827;
  font-size: 32rpx;
  font-weight: 700;
}

.section-status {
  padding: 8rpx 18rpx;
  border-radius: 999rpx;
  color: #ef4444;
  background: #fee2e2;
  font-size: 22rpx;
}

.section-status.connected {
  color: #2563eb;
  background: #dbeafe;
}

.kv-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24rpx;
  padding: 14rpx 0;
  border-bottom: 1rpx solid #f1f3f6;
}

.kv-row:last-child {
  border-bottom: 0;
}

.kv-label {
  flex: 0 0 170rpx;
  color: #6b7280;
  font-size: 24rpx;
}

.kv-value {
  flex: 1;
  color: #111827;
  font-size: 24rpx;
  line-height: 1.35;
  text-align: right;
  word-break: break-all;
}

.button-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18rpx;
}

.cmd-btn,
.clear-btn {
  margin: 0;
  border: 0;
  border-radius: 20rpx;
  color: #fff;
  background: #3478f6;
  font-size: 26rpx;
  line-height: 76rpx;
}

.cmd-btn.running {
  background: #94a3b8;
}

.cmd-btn[disabled] {
  color: #fff;
  background: #cbd5e1;
}

.clear-btn {
  padding: 0 22rpx;
  background: #eef2ff;
  color: #3478f6;
  font-size: 22rpx;
  line-height: 52rpx;
}

.hint {
  margin-top: 18rpx;
  color: #6b7280;
  font-size: 22rpx;
  line-height: 1.5;
}

.period-test {
  margin-top: 28rpx;
  padding-top: 26rpx;
  border-top: 1rpx solid #e5e7eb;
}

.period-test-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24rpx;
}

.period-test-title {
  color: #111827;
  font-size: 28rpx;
  font-weight: 700;
}

.period-test-desc {
  margin-top: 8rpx;
  color: #6b7280;
  font-size: 21rpx;
  line-height: 1.4;
}

.period-button-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14rpx;
  margin-top: 22rpx;
}

.battery-test-guide {
  margin-top: 18rpx;
  padding: 18rpx 20rpx;
  border-radius: 16rpx;
  color: #475569;
  background: #f8fafc;
  font-size: 22rpx;
  line-height: 1.55;
}

.battery-test-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14rpx;
  margin-top: 22rpx;
}

.ota-recovery-panel {
  margin-top: 20rpx;
  padding: 20rpx;
  border: 1rpx solid #bfdbfe;
  border-radius: 18rpx;
  background: #eff6ff;
}

.ota-recovery-title {
  color: #1d4ed8;
  font-size: 25rpx;
  font-weight: 700;
}

.recovery-hint {
  margin-top: 10rpx;
}

.ota-recovery-button {
  margin-top: 16rpx;
}

.maintenance-button-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14rpx;
  margin-top: 22rpx;
}

.period-test-btn {
  width: 100%;
  margin: 0;
  border: 0;
  border-radius: 20rpx;
  color: #fff;
  background: #3478f6;
  font-size: 26rpx;
  line-height: 78rpx;
}

.period-test-btn.running,
.period-test-btn[disabled] {
  color: #fff;
  background: #94a3b8;
}

.period-test-btn.danger {
  background: #ef4444;
}

.period-test-btn.stop {
  grid-column: 1 / -1;
  background: #f59e0b;
}

.empty {
  padding: 32rpx 0;
  color: #9aa1ae;
  font-size: 24rpx;
  text-align: center;
}

.log-item,
.record-item {
  margin-top: 18rpx;
  padding: 18rpx;
  border-radius: 18rpx;
  background: #f8fafc;
}

.log-success {
  background: #ecfdf5;
}

.log-error {
  background: #fef2f2;
}

.log-info {
  background: #eff6ff;
}

.log-title,
.record-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
  color: #111827;
  font-size: 24rpx;
  font-weight: 700;
}

.log-time,
.record-time {
  color: #9aa1ae;
  font-size: 20rpx;
  font-weight: 400;
}

.log-detail,
.record-json {
  display: block;
  margin-top: 12rpx;
  color: #374151;
  font-family: Consolas, Monaco, monospace;
  font-size: 20rpx;
  line-height: 1.45;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
