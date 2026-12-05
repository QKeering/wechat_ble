import { bleConnectionTraceContext } from '@/utils/bleConnectionTrace';
import { rememberScanIdentityPair, matchesScanIdentityPair, restoreCompactScanIdentityPair } from '@/utils/scanIdentityCompatibility';
import { computed, ref, shallowRef } from 'vue';
import { reportReceivedBatteryLog } from '@/utils/deviceBatteryLog';
import {
  autoReconnectLegacyRing,
  canRestoreRwProtocolName,
  cleanupLegacyRing,
  connectLegacyRing,
  createRingBleFacade,
  createRingBleAdapterByProtocolAsync,
  disconnectLegacyRing,
  ensureLegacyBluetoothReady,
  handleRingParsedData,
  parseRwAdvertisInfo,
  resolveRingProtocol,
  resetRingRuntimeState,
  refreshLegacyBusinessMetrics,
  syncLegacyHistory,
  unbindLegacyRing,
  type LegacyRingAdapter,
  type RingBleRuntime,
  type RingBleRawNotification,
  type RingDeviceInfo,
  type RingHistoricalRecord,
  type RingParsedData,
  type RingProtocolKind,
  type RingReconnectStatus,
  type RingStoreBridgeTarget,
  type RingUploadingStatus
} from '@/sdk/ring-ble';
import type { RwHealthDataName, RwHistoryDataName, RwMonitoringName } from '@/sdk/ring-ble/legacy/adapter';
import { getLegacyBleHistoryExclusiveSnapshot, onLegacyBleCommandSessionIdle } from '@/sdk/ring-ble/legacy/commandSession';
import type { RwHealthMonitoringConfig, RwUserProfile } from '@/sdk/ring-ble/rw/protocol';
import {
  applyDeviceIdentityCacheToDevice,
  getDeviceIdentityCacheMacFromDevice,
  hasVerifiedDeviceIdentityCacheDeviceId,
  markDeviceIdentityCacheConnected,
  markDeviceIdentityCacheFailed
} from '@/utils/deviceIdentityCache';
import { isBluetoothPrivacyError, isWechatBluetoothPrivacyScopeBlocked } from '@/utils/wechatBluetoothPrivacy';
import { hasRingCommunicationReady } from '@/utils/ringConnectionStatus';
import { getRingBackgroundCriticalTasks, RING_BACKGROUND_TASK_OTA } from '@/utils/ringBackgroundTasks';
import { appendRingDiagnosticLog } from '@/utils/ringDiagnosticLog';
import { writeBatteryDisplayCache } from '@/utils/batteryCache';

type CompatRwHealthDataName =
  | RwHealthDataName
  | 'heartRate'
  | 'heart-rate'
  | 'heartrate'
  | 'hr'
  | 'bloodOxygen'
  | 'blood-oxygen'
  | 'oxygen'
  | 'spO2'
  | 'SpO2'
  | 'SPO2'
  | 'temperature'
  | 'bodyTemperature'
  | 'body-temperature'
  | 'bodyTemp'
  | 'body-temp'
  | 'skinTemperature'
  | 'skin-temperature'
  | 'skinTemp'
  | 'skin-temp'
  | 'bloodSugar'
  | 'blood-sugar'
  | 'glucose'
  | 'bloodPressure'
  | 'blood-pressure'
  | 'bp';
type CompatRwHistoryDataName = RwHistoryDataName;

const RW_RECONNECT_SCAN_TIMEOUT_MS = 12000;
const RW_RECONNECT_CANDIDATE_TIMEOUT_MS = 12000;
const RW_RECONNECT_BOUND_CANDIDATE_TIMEOUT_MS = 30000;
const RW_RECONNECT_SCAN_ROUND_GAP_MS = 300;
const RW_DIRECT_RECONNECT_MAX_DEVICE_AGE_MS = 30000;
const RW_UPLOAD_DISCONNECT_RECOVERY_DELAY_MS = 250;
const RW_UPLOAD_DISCONNECT_RECOVERY_MAX_ATTEMPTS = 3;
const RW_UPLOAD_SUCCESS_DISCONNECT_GRACE_MS = 5000;
// RW history sync deliberately avoids the device-info command group. Read the
// battery once after the link is ready so a successful history upload does not
// leave the battery-log endpoint without a real device value.
const RW_READY_BATTERY_READ_DELAY_MS = 400;
const RW_READY_BATTERY_READ_TIMEOUT_MS = 4000;
const RW_READY_BATTERY_READ_DEDUP_MS = 30 * 1000;
const RW_READY_BATTERY_HISTORY_IDLE_GRACE_MS = 2000;
const BOUND_SCAN_RAW_DIAGNOSTIC_PAUSE = false;
const BOUND_SCAN_RAW_DIAGNOSTIC_TIMEOUT_MS = 8000;
const RING_PARSED_DATA_FLUSH_INTERVAL_MS = 500;

export interface UseRingBleSdkOptions {
  getBoundDevice?: RingBleRuntime['getBoundDevice'];
  bindDevice?: RingBleRuntime['bindDevice'];
  unbindDevice?: RingBleRuntime['unbindDevice'];
  uploadHistoricalRecords?: (records: RingHistoricalRecord[], parsed: RingParsedData) => Promise<unknown>;
  rwReconnectScanTimeoutMs?: number;
  rwReconnectCandidateTimeoutMs?: number;
}

export interface ConnectRingDeviceOptions {
  allowScanIdentityFallback?: boolean;
  deviceId: string;
  deviceName: string;
  uniMacId?: string;
  fromScan?: boolean;
  bindAfterConnected?: boolean;
  replaceBinding?: boolean;
  protocol?: RingProtocolKind;
  sourceDevice?: RingDeviceInfo;
}

type StartScanOptions = Parameters<LegacyRingAdapter['startScan']>[0];

const normalizeRwHealthDataName = (name: CompatRwHealthDataName): RwHealthDataName => {
  const normalized = `${name}`.trim().replace(/-/g, '_').toLowerCase();
  if (normalized === 'heartrate' || normalized === 'heart_rate' || normalized === 'hr') return 'heart_rate';
  if (normalized === 'bloodoxygen' || normalized === 'blood_oxygen' || normalized === 'oxygen' || normalized === 'spo2') {
    return 'blood_oxygen';
  }
  if (
    normalized === 'bodytemperature' ||
    normalized === 'body_temperature' ||
    normalized === 'bodytemp' ||
    normalized === 'body_temp' ||
    normalized === 'skintemperature' ||
    normalized === 'skin_temperature' ||
    normalized === 'skintemp' ||
    normalized === 'skin_temp' ||
    normalized === 'temperature'
  ) {
    return 'temperature';
  }
  if (normalized === 'bloodsugar' || normalized === 'blood_sugar' || normalized === 'glucose') return 'blood_sugar';
  if (normalized === 'bloodpressure' || normalized === 'blood_pressure' || normalized === 'bp') return 'blood_pressure';
  if (normalized === 'hrv') return 'hrv';
  if (normalized === 'stress') return 'stress';
  return name as RwHealthDataName;
};

const normalizeRwHistoryDataName = (name: CompatRwHistoryDataName): string => {
  const normalized = `${name}`.trim().replace(/-/g, '_').toLowerCase();
  const compact = normalized.replace(/[_\s]/g, '');
  if (compact === 'sleep' || compact === 'sleepdata' || compact === 'sleepdetail' || compact === 'sleepdetails') return 'sleep';
  if (compact === 'step' || compact === 'steps' || compact === 'stepcount' || compact === 'sport' || compact === 'activity' || compact === 'dailyactivity') {
    return 'step';
  }
  return normalizeRwHealthDataName(name as CompatRwHealthDataName);
};

export const getRingDeviceStableIdentity = (device: RingDeviceInfo) => {
  const deviceIdKey = normalizeRingIdentity(device.deviceId || device.platformDeviceId);
  const preferredMac = device.advertis?.macInfo || (isColonSeparatedBleMac(device.uniMacId) ? device.uniMacId : '');
  const macKey = normalizeRingIdentity(device.mac);
  const stableMac = preferredMac || (macKey && (!deviceIdKey || macKey !== deviceIdKey) ? device.mac : '');
  if (stableMac) return stableMac;

  if (resolveRingProtocol(device) === 'rw') {
    if (isColonSeparatedBleMac(device.uniMacId)) return device.uniMacId;
    const androidDeviceIdMac = normalizeFullBleMacText(device.deviceId || device.platformDeviceId);
    if (androidDeviceIdMac) return androidDeviceIdMac;
    return '';
  }

  // iOS 的 deviceId 是平台随机 UUID，不能当作稳定业务身份（MAC）使用。
  // 只有形如 MAC 的 deviceId（Android/微信）才允许作为兜底。
  return device.uniMacId || normalizeFullBleMacText(device.deviceId || device.platformDeviceId) || '';
};

export const getRingDeviceMatchIds = (device: RingDeviceInfo) =>
  [device.deviceId, device.platformDeviceId, device.uniMacId, device.platformUniMacId, device.mac, device.advertis?.macInfo].filter(Boolean);

const normalizeRingIdentity = (value?: unknown) =>
  String(value || '')
    .replace(/[^a-fA-F0-9]/g, '')
    .toUpperCase();

const isColonSeparatedBleMac = (value?: unknown) => /^[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){2,5}$/.test(String(value || '').trim());

const isFullColonBleMac = (value?: unknown) => /^[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}$/.test(String(value || '').trim());

const normalizeFullBleMacKey = (value?: unknown) => {
  if (!isFullColonBleMac(value)) return '';
  const normalized = normalizeRingIdentity(value);
  return normalized.length === 12 ? normalized : '';
};

const normalizeFullBleMacText = (value?: unknown) => {
  if (!isFullColonBleMac(value)) return '';
  return String(value || '')
    .trim()
    .toUpperCase();
};

const SCAN_MATCH_CONTEXT_TTL_MS = 2 * 60 * 1000;

const normalizeHexText = (value?: unknown) =>
  String(value || '')
    .replace(/[^a-fA-F0-9]/g, '')
    .toUpperCase();

const bytesToColonMac = (bytes: string[]) => {
  if (bytes.length !== 6) return '';
  const normalizedBytes = bytes.map((byte) => byte.toUpperCase());
  if (normalizedBytes.every((byte) => byte === '00')) return '';
  return normalizedBytes.join(':');
};

const reverseHexMacBytes = (macHex: string) => {
  const bytes = macHex.match(/[0-9A-F]{2}/g) || [];
  return bytesToColonMac(bytes.reverse());
};

const hexFromBinaryLike = (value?: unknown) => {
  if (!value) return '';
  if (typeof value === 'string') return normalizeHexText(value);
  if (value instanceof ArrayBuffer) {
    return Array.from(new Uint8Array(value))
      .map((byte) => byte.toString(16).padStart(2, '0'))
      .join('')
      .toUpperCase();
  }
  if (ArrayBuffer.isView(value as ArrayBufferView)) {
    const view = value as ArrayBufferView;
    return Array.from(new Uint8Array(view.buffer, view.byteOffset, view.byteLength))
      .map((byte) => byte.toString(16).padStart(2, '0'))
      .join('')
      .toUpperCase();
  }
  return '';
};

const parseLegacyMacFromAdvertisHex = (hex?: unknown) => {
  const normalizedHex = hexFromBinaryLike(hex);
  if (!normalizedHex) return '';

  let manufacturerIndex = normalizedHex.indexOf('FF');
  while (manufacturerIndex >= 0) {
    const macHex = normalizedHex.slice(manufacturerIndex + 2, manufacturerIndex + 14);
    if (macHex.length === 12) {
      const mac = reverseHexMacBytes(macHex);
      if (mac) return mac;
    }
    manufacturerIndex = normalizedHex.indexOf('FF', manufacturerIndex + 2);
  }

  if (normalizedHex.length >= 12) {
    const mac = reverseHexMacBytes(normalizedHex.slice(-12));
    if (mac) return mac;
  }

  return '';
};

const getRawScannedAdvertisedMac = (device?: RingDeviceInfo | null) => {
  const rawCandidates = [
    device?.advertisHex,
    device?.advertisData,
    (device as Record<string, unknown> | undefined)?.advertis_data,
    (device as Record<string, unknown> | undefined)?.advertisServiceData,
    (device as Record<string, unknown> | undefined)?.manufacturerData,
    device?.serviceData
  ];

  if (resolveRingProtocol(device || undefined) === 'rw') {
    for (const candidate of rawCandidates) {
      if (!candidate) continue;
      const parsed = parseRwAdvertisInfo({
        ...(device || {}),
        advertisData: candidate
      } as RingDeviceInfo);
      const mac = normalizeFullBleMacText(parsed?.macInfo);
      if (mac) return mac;
    }

    // RW 广播尾部包含序列号文本，不能套用旧协议的“末 6 字节倒序”规则，
    // 否则会把 CD30460002 之类的 ASCII 内容误判成设备 MAC。
    // Android/WeChat occasionally omits advertisData but keeps the real BLE MAC
    // in deviceId. Only a complete colon-separated MAC is safe here; iOS UUIDs
    // and arbitrary platform ids remain rejected.
    return normalizeFullBleMacText(device?.deviceId || device?.platformDeviceId);
  }

  for (const candidate of rawCandidates) {
    const mac = normalizeFullBleMacText(parseLegacyMacFromAdvertisHex(candidate));
    if (mac) return mac;
  }
  return '';
};

const markRuntimeScanMatchedDevice = (device: RingDeviceInfo, stableMac?: string) => {
  const runtimeDevice = device as RingDeviceInfo & Record<string, unknown>;
  const mac = normalizeFullBleMacText(stableMac);
  if (mac) runtimeDevice.__scanMatchedMac = mac;
  runtimeDevice.__scanMatchedAt = Date.now();
  return device;
};

const getFreshRuntimeScanMatchedMac = (device?: RingDeviceInfo | null) => {
  const scanMatchedAt = Number((device as Record<string, unknown> | undefined)?.__scanMatchedAt || 0);
  if (!scanMatchedAt || Date.now() - scanMatchedAt > SCAN_MATCH_CONTEXT_TTL_MS) return '';
  return normalizeFullBleMacText((device as Record<string, unknown> | undefined)?.__scanMatchedMac);
};

const hasRwNotifyDiscoverySnapshot = (device: RingDeviceInfo) => Array.isArray(device.notifyCandidates) && device.notifyCandidates.length > 0;

const isCommunicationReadyDevice = (device: RingDeviceInfo) => hasRingCommunicationReady(device);

const getRwStableConnectionIdentity = (device?: RingDeviceInfo | null, fallback?: unknown) => {
  if (device?.mac) return device.mac;
  if (device?.advertis?.macInfo) return device.advertis.macInfo;
  if (isColonSeparatedBleMac(device?.uniMacId)) return device?.uniMacId;
  if (isColonSeparatedBleMac(fallback)) return String(fallback || '').trim();
  return '';
};

const getLegacyStableConnectionIdentity = (device?: RingDeviceInfo | null, fallback?: unknown) => {
  if (!device) return isColonSeparatedBleMac(fallback) ? String(fallback || '').trim() : '';
  const deviceIdKey = normalizeRingIdentity(device.deviceId || device.platformDeviceId);
  const preferred =
    device.advertis?.macInfo ||
    device.advertis?.mac ||
    device.advertis?.macAddress ||
    device.advertis?.deviceMac ||
    (isColonSeparatedBleMac(device.uniMacId) ? device.uniMacId : '') ||
    (isColonSeparatedBleMac(fallback) ? String(fallback || '').trim() : '');
  if (preferred) return String(preferred || '').trim();

  const macKey = normalizeRingIdentity(device.mac);
  if (macKey && (!deviceIdKey || macKey !== deviceIdKey)) return String(device.mac || '').trim();
  return '';
};

const getExplicitMacFromDevice = (device?: RingDeviceInfo | null, fallback?: unknown) => {
  const candidates = [
    device?.advertis?.macInfo,
    device?.advertis?.mac,
    device?.advertis?.macAddress,
    device?.advertis?.deviceMac,
    device?.mac,
    (device as Record<string, unknown> | undefined)?.macAddress,
    (device as Record<string, unknown> | undefined)?.deviceMac,
    (device as Record<string, unknown> | undefined)?.device_mac,
    device?.uniMacId,
    fallback
  ];

  for (const candidate of candidates) {
    const mac = normalizeFullBleMacText(candidate);
    if (mac) return mac;
  }
  return '';
};

const getBoundReconnectMac = (device?: RingDeviceInfo | null) => getExplicitMacFromDevice(device);

const hasRawScanAdvertisEvidence = (device?: RingDeviceInfo | null) =>
  Boolean(device?.advertisData || device?.advertisHex || device?.advertisServiceUUIDs || device?.advertisServiceUUIDsList || device?.serviceData);

const hasScanDeviceEvidence = (device?: RingDeviceInfo | null) =>
  Boolean(hasRawScanAdvertisEvidence(device) || (device as Record<string, unknown> | undefined)?.fromScan || device?.lastSeenAt);

const getScannedAdvertisedMac = (device?: RingDeviceInfo | null) => {
  // A cached object may contain `lastSeenAt/fromScan` plus an injected `advertis.macInfo`.
  // That is not enough to prove the current platform `deviceId` belongs to the bound MAC.
  // For strict reconnect/binding we only trust a fresh scan record that contains raw
  // broadcast evidence, then use the MAC parsed from that record.
  const rwDeviceIdMac = resolveRingProtocol(device || undefined) === 'rw' ? normalizeFullBleMacText(device?.deviceId || device?.platformDeviceId) : '';
  if (!hasRawScanAdvertisEvidence(device) && !rwDeviceIdMac) return '';
  const rawMac = getRawScannedAdvertisedMac(device);
  if (rawMac) return rawMac;
  const runtimeMatchedMac = getFreshRuntimeScanMatchedMac(device);
  if (runtimeMatchedMac) return runtimeMatchedMac;
  return getExplicitMacFromDevice(device);
};

const getTrustedScannedAdvertisedMac = (device?: RingDeviceInfo | null) => {
  const rawMac = getRawScannedAdvertisedMac(device);
  if (matchesScanIdentityPair(device?.deviceId, getExplicitMacFromDevice(device), rawMac)) return getExplicitMacFromDevice(device);
  if (rawMac) return rawMac;
  return getFreshRuntimeScanMatchedMac(device);
};

const isStrictBoundScanCandidate = (target: RingDeviceInfo, candidate?: RingDeviceInfo | null) => {
  if (!candidate?.deviceId) return false;
  if (hasConflictingProtocols(target, candidate) && !canRecoverBoundRwScanProtocol(target, candidate)) return false;

  const targetMacKey = normalizeFullBleMacKey(getBoundReconnectMac(target));
  if (resolveRingProtocol(target) === 'legacy' && resolveRingProtocol(candidate) === 'legacy') {
    const restored = restoreCompactScanIdentityPair(
      candidate.deviceId,
      targetMacKey,
      getExplicitMacFromDevice(candidate),
      getRawScannedAdvertisedMac(candidate),
      candidate.advertisHex,
      Number(candidate.lastSeenAt || 0),
      Date.now(),
      SCAN_MATCH_CONTEXT_TTL_MS
    );
    if (restored && !(candidate as Record<string, unknown>).__compactIdentityReported) {
      (candidate as Record<string, unknown>).__compactIdentityReported = true;
      appendRingDiagnosticLog('RW CONNECT', 'reconnect-compact-scan-identity-restored', {
        deviceId: candidate.deviceId,
        boundMac: getBoundReconnectMac(target)
      });
    }
  }
  const candidateMacKey = normalizeFullBleMacKey(getTrustedScannedAdvertisedMac(candidate));
  // Protocol recovery still requires the exact stable MAC from scan evidence.
  return Boolean(targetMacKey && candidateMacKey && targetMacKey === candidateMacKey);
};

const isFreshStrictBoundRuntimeScanDevice = (target: RingDeviceInfo, candidate?: RingDeviceInfo | null) => {
  if (!candidate?.deviceId) return false;
  if (hasConflictingProtocols(target, candidate) && !canRecoverBoundRwScanProtocol(target, candidate)) return false;

  const targetMacKey = normalizeFullBleMacKey(getBoundReconnectMac(target));
  if (!targetMacKey) return false;

  const runtimeMatchedKey = normalizeFullBleMacKey(getFreshRuntimeScanMatchedMac(candidate));
  if (runtimeMatchedKey) return runtimeMatchedKey === targetMacKey;

  const rawMacKey = normalizeFullBleMacKey(getTrustedScannedAdvertisedMac(candidate));
  const lastSeenAt = Number(candidate.lastSeenAt || 0);
  const rawScanIsFresh = Boolean(lastSeenAt && Date.now() - lastSeenAt <= SCAN_MATCH_CONTEXT_TTL_MS);
  return Boolean(rawScanIsFresh && rawMacKey && rawMacKey === targetMacKey);
};

const findStrictBoundReconnectScanCandidate = (target: RingDeviceInfo, scannedDevices: RingDeviceInfo[]) =>
  scannedDevices.find((device) => isStrictBoundScanCandidate(target, device)) || null;

const getStrictConnectTargetMac = (payload: ConnectRingDeviceOptions, sourceDevice?: RingDeviceInfo | null, stableIdentity?: string) =>
  normalizeFullBleMacText(stableIdentity) || normalizeFullBleMacText(payload.uniMacId) || getScannedAdvertisedMac(sourceDevice) || normalizeFullBleMacText(payload.deviceId);

const getRingCommunicationDeviceId = (device?: RingDeviceInfo | null, fallback?: unknown) => {
  const deviceId = String(device?.deviceId || '').trim();
  if (deviceId) return deviceId;

  const platformDeviceId = String(device?.platformDeviceId || '').trim();
  if (platformDeviceId) return platformDeviceId;

  return String(fallback || '').trim();
};

const getExplicitRwStableIdentityIds = (device: RingDeviceInfo) =>
  [device.mac, device.advertis?.macInfo, isColonSeparatedBleMac(device.uniMacId) ? device.uniMacId : ''].filter(Boolean);

const getRingDeviceTailMatchIds = (device: RingDeviceInfo) =>
  [
    resolveRingProtocol(device) !== 'rw' || isColonSeparatedBleMac(device.uniMacId) ? device.uniMacId : '',
    device.mac,
    device.advertis?.macInfo,
    resolveRingProtocol(device) !== 'rw' && isColonSeparatedBleMac(device.deviceId) ? device.deviceId : ''
  ].filter(Boolean);

const normalizeRingName = (device: RingDeviceInfo) =>
  String(device.name || device.deviceName || '')
    .trim()
    .toUpperCase();

const normalizeRingUuid = (value?: unknown) =>
  String(value || '')
    .trim()
    .toLowerCase();

const hasMatchingIdentityTail = (left: RingDeviceInfo, right: RingDeviceInfo) => {
  const leftIds = getRingDeviceTailMatchIds(left)
    .map(normalizeRingIdentity)
    .filter((value) => value.length >= 6);
  const rightIds = getRingDeviceTailMatchIds(right)
    .map(normalizeRingIdentity)
    .filter((value) => value.length >= 6);

  return leftIds.some((leftId) => rightIds.some((rightId) => leftId.endsWith(rightId.slice(-6)) || rightId.endsWith(leftId.slice(-6))));
};

const hasConflictingProtocols = (left: RingDeviceInfo, right: RingDeviceInfo) => Boolean(left.protocol && right.protocol && left.protocol !== right.protocol);

const canRecoverBoundRwScanProtocol = (target: RingDeviceInfo, candidate: RingDeviceInfo) =>
  resolveRingProtocol(candidate) === 'rw' && [candidate.localName, candidate.bleName, candidate.name, candidate.deviceName].some((name) => canRestoreRwProtocolName(target, name));

const getStableSwitchingIdentityIds = (device: RingDeviceInfo) => {
  if (resolveRingProtocol(device) === 'rw') {
    return getExplicitRwStableIdentityIds(device);
  }

  return getRingDeviceMatchIds(device);
};

const hasMatchingSwitchingIdentity = (leftIds: unknown[], rightIds: unknown[]) => {
  if (leftIds.some((id) => rightIds.includes(id))) return true;

  const normalizedLeftIds = leftIds.map(normalizeRingIdentity).filter((value) => value.length >= 6);
  const normalizedRightIds = rightIds.map(normalizeRingIdentity).filter((value) => value.length >= 6);
  return normalizedLeftIds.some((leftId) => normalizedRightIds.some((rightId) => leftId.endsWith(rightId.slice(-6)) || rightId.endsWith(leftId.slice(-6))));
};

const isSameSwitchingRingDevice = (left: RingDeviceInfo, right: RingDeviceInfo) => {
  if (hasConflictingProtocols(left, right)) return false;

  const isRwSwitchingScope = resolveRingProtocol(left) === 'rw' || resolveRingProtocol(right) === 'rw';
  if (!isRwSwitchingScope) return isSameRingDevice(left, right);

  const leftStableIds = getStableSwitchingIdentityIds(left);
  const rightStableIds = getStableSwitchingIdentityIds(right);
  if (leftStableIds.length > 0 && rightStableIds.length > 0) {
    return hasMatchingSwitchingIdentity(leftStableIds, rightStableIds);
  }
  if (leftStableIds.length > 0 || rightStableIds.length > 0) return false;
  return false;
};

const hasSamePlatformDeviceId = (left: RingDeviceInfo, right: RingDeviceInfo) => Boolean(left.deviceId && right.deviceId && left.deviceId === right.deviceId);

export const isSameRingDevice = (left: RingDeviceInfo, right: RingDeviceInfo) => {
  if (hasConflictingProtocols(left, right)) return false;

  const isRwScope = resolveRingProtocol(left) === 'rw' || resolveRingProtocol(right) === 'rw';
  if (isRwScope) {
    const leftStableIds = getStableSwitchingIdentityIds(left);
    const rightStableIds = getStableSwitchingIdentityIds(right);
    if (leftStableIds.length > 0 && rightStableIds.length > 0) {
      return hasMatchingSwitchingIdentity(leftStableIds, rightStableIds);
    }
    if (leftStableIds.length > 0 || rightStableIds.length > 0) return false;
    return false;
  }

  const leftIds = getRingDeviceMatchIds(left);
  const rightIds = getRingDeviceMatchIds(right);
  return (leftIds.length > 0 && rightIds.length > 0 && leftIds.some((id) => rightIds.includes(id))) || hasMatchingIdentityTail(left, right);
};

export const findReconnectScanCandidate = (target: RingDeviceInfo, scannedDevices: RingDeviceInfo[]) => {
  if (getBoundReconnectMac(target)) {
    // Exact MAC evidence from this scan is stronger than a protocol fallback on
    // an old backend binding record. This does not relax name-only matching.
    return findStrictBoundReconnectScanCandidate(target, scannedDevices);
  }

  const protocolCandidates = scannedDevices.filter((device) => !target.protocol || !device.protocol || device.protocol === target.protocol);

  if (resolveRingProtocol(target) === 'rw') {
    const targetStableIds = getStableSwitchingIdentityIds(target);
    if (targetStableIds.length > 0) {
      return (
        protocolCandidates.find((device) => {
          const deviceStableIds = getStableSwitchingIdentityIds(device);
          return deviceStableIds.length > 0 && hasMatchingSwitchingIdentity(targetStableIds, deviceStableIds);
        }) || null
      );
    }
  }

  const identityMatch = protocolCandidates.find((device) => isSameRingDevice(target, device));
  if (identityMatch) return identityMatch;

  const targetName = normalizeRingName(target);
  if (!targetName) return null;

  const nameMatches = protocolCandidates.filter((device) => normalizeRingName(device) === targetName);
  return nameMatches.length === 1 ? nameMatches[0] : null;
};

export const shouldReconnectByScanningFirst = (target?: RingDeviceInfo | null) => {
  if (!target) return false;
  if (hasVerifiedDeviceIdentityCacheDeviceId(target)) return false;
  // 没有已验证 deviceId 缓存时，必须通过后端 MAC 扫描匹配到本轮 deviceId，
  // 避免拿旧缓存或信号更强的其他戒指进入通信链路。
  return Boolean(getRingDeviceStableIdentity(target));
};

const getRwReconnectTargetAgeMs = (target?: RingDeviceInfo | null, now = Date.now()) => {
  if (typeof target?.lastSeenAt !== 'number') return null;
  return now - target.lastSeenAt;
};

const isFreshRwReconnectTarget = (target?: RingDeviceInfo | null, now = Date.now()) => {
  const ageMs = getRwReconnectTargetAgeMs(target, now);
  return ageMs !== null && ageMs >= 0 && ageMs <= RW_DIRECT_RECONNECT_MAX_DEVICE_AGE_MS;
};

export const shouldSkipDirectRwReconnect = (target?: RingDeviceInfo | null) => {
  if (!target || resolveRingProtocol(target) !== 'rw') return false;
  if (target.deviceId && target.serviceId && target.cmdCharId && target.dataCharId) {
    return !isFreshRwReconnectTarget(target);
  }

  const deviceId = String(target.deviceId || '').trim();
  if (!deviceId) return true;

  const normalizedDeviceId = normalizeRingIdentity(deviceId);
  const stableIds = [target.mac, target.advertis?.macInfo, target.uniMacId].map(normalizeRingIdentity).filter(Boolean);
  const looksLikeStableBleMac = /^[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}$/.test(deviceId) || normalizedDeviceId.length === 12;

  return stableIds.includes(normalizedDeviceId) || looksLikeStableBleMac;
};

const hasRingReconnectTargetIdentity = (target?: RingDeviceInfo | null) => {
  if (!target) return false;
  if (getRingDeviceStableIdentity(target)) return true;
  return false;
};

const isSameBoundReconnectDevice = (boundDevice: RingDeviceInfo, currentDevice?: RingDeviceInfo | null) => {
  if (!currentDevice?.deviceId) return false;
  const protocol = resolveRingProtocol(boundDevice);
  const boundMacKey = normalizeFullBleMacKey(getBoundReconnectMac(boundDevice));
  if (boundMacKey) {
    const currentMacKey = normalizeFullBleMacKey(getScannedAdvertisedMac(currentDevice));
    return Boolean(currentMacKey && currentMacKey === boundMacKey && !hasConflictingProtocols({ ...boundDevice, protocol }, currentDevice));
  }
  return isSameRingDevice({ ...boundDevice, protocol }, currentDevice);
};

const hasConflictingMacLikeCommunicationId = (device: RingDeviceInfo | null | undefined, boundMac?: string) => {
  const boundMacKey = normalizeFullBleMacKey(boundMac);
  const communicationMacKey = normalizeFullBleMacKey(device?.deviceId || device?.platformDeviceId);
  return Boolean(boundMacKey && communicationMacKey && communicationMacKey !== boundMacKey);
};

const buildBoundMacReconnectTarget = (device: RingDeviceInfo, boundMac: string, protocol: RingProtocolKind): RingDeviceInfo => ({
  ...device,
  deviceId: '',
  platformDeviceId: '',
  serviceId: '',
  cmdCharId: '',
  dataServiceId: '',
  dataCharId: '',
  notifyCandidates: undefined,
  notifyEnabled: undefined,
  mac: boundMac,
  uniMacId: boundMac,
  advertis: {
    ...(device.advertis || {}),
    macInfo: boundMac
  },
  lastSeenAt: undefined,
  protocol
});

const buildReconnectTargetFromBoundDevice = (boundDevice: RingDeviceInfo, currentDevice?: RingDeviceInfo | null): RingDeviceInfo => {
  const protocol = resolveRingProtocol(boundDevice);
  const boundMac = getBoundReconnectMac(boundDevice);
  if (boundMac) {
    const cachedDevice = applyDeviceIdentityCacheToDevice(
      {
        ...boundDevice,
        mac: boundDevice.mac || boundMac,
        uniMacId: isFullColonBleMac(boundDevice.uniMacId) ? boundDevice.uniMacId : boundMac,
        advertis: {
          ...(boundDevice.advertis || {}),
          macInfo: boundMac
        },
        protocol
      },
      { mac: boundMac }
    ) as RingDeviceInfo;
    if (hasVerifiedDeviceIdentityCacheDeviceId(cachedDevice)) {
      return cachedDevice;
    }

    return buildBoundMacReconnectTarget(boundDevice, boundMac, protocol);
  }

  if (!isSameBoundReconnectDevice(boundDevice, currentDevice)) {
    return { ...boundDevice, protocol };
  }

  return {
    ...(currentDevice || {}),
    ...boundDevice,
    deviceId: currentDevice?.deviceId || boundDevice.deviceId,
    mac: boundDevice.mac || currentDevice?.mac,
    uniMacId: boundDevice.uniMacId || currentDevice?.uniMacId,
    name: boundDevice.name || currentDevice?.name,
    deviceName: boundDevice.deviceName || boundDevice.name || currentDevice?.deviceName || currentDevice?.name,
    serviceId: currentDevice?.serviceId || boundDevice.serviceId,
    cmdCharId: currentDevice?.cmdCharId || boundDevice.cmdCharId,
    dataServiceId: currentDevice?.dataServiceId || boundDevice.dataServiceId,
    dataCharId: currentDevice?.dataCharId || boundDevice.dataCharId,
    notifyCandidates: currentDevice?.notifyCandidates || boundDevice.notifyCandidates,
    notifyEnabled: currentDevice?.notifyEnabled ?? boundDevice.notifyEnabled,
    advertis: boundDevice.advertis || currentDevice?.advertis,
    lastSeenAt: currentDevice?.lastSeenAt || boundDevice.lastSeenAt,
    protocol
  };
};

const buildRuntimeDeviceFromScanCandidate = (candidate: RingDeviceInfo, target: RingDeviceInfo, protocol: RingProtocolKind, stableMac?: string): RingDeviceInfo => {
  const resolvedMac = stableMac || getScannedAdvertisedMac(candidate) || target.mac || target.advertis?.macInfo || candidate.mac || candidate.uniMacId || '';
  const resolvedName = candidate.deviceName || candidate.name || candidate.localName || candidate.displayName || target.deviceName || target.name || '';

  const runtimeDevice: RingDeviceInfo = {
    ...target,
    ...candidate,
    deviceId: candidate.deviceId,
    platformDeviceId: candidate.platformDeviceId || candidate.deviceId,
    name: candidate.name || resolvedName,
    deviceName: candidate.deviceName || resolvedName,
    localName: candidate.localName || resolvedName,
    ...(protocol === 'rw' ? { bleName: candidate.bleName || candidate.localName || resolvedName } : {}),
    displayName: candidate.displayName || resolvedName,
    mac: resolvedMac || candidate.mac || target.mac,
    uniMacId: resolvedMac || candidate.uniMacId || target.uniMacId,
    advertis: {
      ...(target.advertis || {}),
      ...(candidate.advertis || {}),
      macInfo: resolvedMac || candidate.advertis?.macInfo || target.advertis?.macInfo
    },
    protocol,
    lastSeenAt: candidate.lastSeenAt || Date.now()
  };
  return markRuntimeScanMatchedDevice(runtimeDevice, resolvedMac);
};

export const isSwitchingRingDevice = (currentDevice: RingDeviceInfo, targetDevice: RingDeviceInfo) => {
  const currentIds = getRingDeviceMatchIds(currentDevice);
  const targetIds = getRingDeviceMatchIds(targetDevice);
  return currentIds.length > 0 && targetIds.length > 0 && !isSameSwitchingRingDevice(currentDevice, targetDevice);
};

export const isExpectedRingDevice = (expected: RingDeviceInfo | null, payload: RingDeviceInfo) => {
  if (!expected) return true;
  const expectedIds = getRingDeviceMatchIds(expected);
  const payloadIds = getRingDeviceMatchIds(payload);
  if (expected.protocol && payload.protocol && expected.protocol !== payload.protocol) return false;
  const expectedMacKey = normalizeFullBleMacKey(getExplicitMacFromDevice(expected));
  if (expectedMacKey) {
    const payloadMacKey = normalizeFullBleMacKey(getExplicitMacFromDevice(payload));
    if (payloadMacKey && payloadMacKey !== expectedMacKey) return false;
  }
  if (expectedIds.length === 0 || payloadIds.length === 0) return true;
  return isSameRingDevice(expected, payload);
};

const getRawParsedRingIdentityIds = (device: RingDeviceInfo) => getRingDeviceMatchIds(device);

const getStableParsedRingIdentityIds = (device: RingDeviceInfo, protocolHint?: RingProtocolKind) => {
  const protocol = protocolHint || resolveRingProtocol(device);
  if (protocol === 'rw') {
    return [device.mac, device.advertis?.macInfo, isColonSeparatedBleMac(device.uniMacId) ? device.uniMacId : ''].filter(Boolean);
  }
  return getRawParsedRingIdentityIds(device);
};

const getParsedRingIdentityScope = (device: RingDeviceInfo, protocolHint?: RingProtocolKind) => ({
  ids: getStableParsedRingIdentityIds(device, protocolHint),
  hadIdentity: getRawParsedRingIdentityIds(device).length > 0
});

const hasOnlyRawDeviceIdIdentity = (device: RingDeviceInfo) => Boolean(device.deviceId) && !device.uniMacId && !device.mac && !device.advertis?.macInfo;

const hasSameRawDeviceId = (left: RingDeviceInfo, right: RingDeviceInfo) => Boolean(left.deviceId && right.deviceId && left.deviceId === right.deviceId);

const hasMatchingParsedRingIdentity = (leftIds: unknown[], rightIds: unknown[]) => {
  const leftRaw = leftIds.map((value) => String(value || '').trim()).filter(Boolean);
  const rightRaw = rightIds.map((value) => String(value || '').trim()).filter(Boolean);
  if (leftRaw.some((left) => rightRaw.includes(left))) return true;

  const leftNormalized = leftRaw.map(normalizeRingIdentity).filter((value) => value.length >= 6);
  const rightNormalized = rightRaw.map(normalizeRingIdentity).filter((value) => value.length >= 6);
  return leftNormalized.some((left) => rightNormalized.some((right) => left.endsWith(right.slice(-6)) || right.endsWith(left.slice(-6))));
};

export const isParsedDataForCurrentRing = (currentDevice: RingDeviceInfo, parsed: RingParsedData) => {
  const currentProtocol = resolveRingProtocol(currentDevice);
  if (parsed.protocol && currentProtocol && parsed.protocol !== currentProtocol) return false;

  const parsedIdentity: RingDeviceInfo = {
    deviceId: parsed.deviceId,
    uniMacId: parsed.uniMacId,
    mac: parsed.mac,
    advertis: parsed.advertis,
    protocol: parsed.protocol
  };
  const currentScope = getParsedRingIdentityScope(currentDevice, parsed.protocol);
  const parsedScope = getParsedRingIdentityScope(parsedIdentity, currentProtocol);
  if (!currentScope.hadIdentity) return false;
  if (!parsedScope.hadIdentity) return true;

  const isRwScope = parsed.protocol === 'rw' || currentProtocol === 'rw';
  if (isRwScope) {
    if (parsedScope.ids.length === 0 || currentScope.ids.length === 0) {
      return parsedScope.ids.length === 0 && currentScope.ids.length === 0 && hasSameRawDeviceId(currentDevice, parsedIdentity) && hasOnlyRawDeviceIdIdentity(parsedIdentity);
    }
    return hasMatchingParsedRingIdentity(currentScope.ids, parsedScope.ids);
  }

  return isSameRingDevice(currentDevice, parsedIdentity);
};

export const enrichParsedDataWithCurrentRing = (currentDevice: RingDeviceInfo, parsed: RingParsedData): RingParsedData => ({
  ...parsed,
  protocol: parsed.protocol || resolveRingProtocol(currentDevice),
  deviceId: parsed.deviceId || currentDevice.deviceId,
  uniMacId: parsed.uniMacId || currentDevice.uniMacId,
  mac:
    (parsed.protocol || resolveRingProtocol(currentDevice)) === 'rw'
      ? parsed.mac || currentDevice.mac || currentDevice.advertis?.macInfo
      : getLegacyStableConnectionIdentity(parsed as RingDeviceInfo, currentDevice.mac || currentDevice.advertis?.macInfo || currentDevice.uniMacId) ||
        getLegacyStableConnectionIdentity(currentDevice),
  deviceName: parsed.deviceName || currentDevice.deviceName || currentDevice.name,
  advertis: parsed.advertis || currentDevice.advertis
});

const isRuntimeBlePacketFromCurrentRing = (currentDevice: RingDeviceInfo, parsed: RingParsedData) => {
  const currentDeviceId = `${currentDevice.deviceId || ''}`.trim();
  const parsedDeviceId = `${parsed.deviceId || ''}`.trim();
  const currentProtocol = resolveRingProtocol(currentDevice);
  if (!currentDeviceId || !parsedDeviceId || currentDeviceId !== parsedDeviceId) return false;
  if (parsed.protocol && currentProtocol && parsed.protocol !== currentProtocol) return false;
  if (parsed.protocol !== 'rw' && currentProtocol !== 'rw') return false;

  return Boolean(parsed.serviceId || parsed.characteristicId || parsed.receivedAt || parsed.parsedAt);
};

const summarizeParsedForStoreLog = (parsed: RingParsedData) => ({
  type: parsed.type,
  name: parsed.name,
  value: parsed.value,
  battery: parsed.battery,
  deviceId: parsed.deviceId,
  uniMacId: parsed.uniMacId,
  mac: parsed.mac,
  serviceId: parsed.serviceId,
  characteristicId: parsed.characteristicId
});

const isNodeRuntime = () => Boolean((globalThis as any).process?.versions?.node);

const RING_DIAGNOSTIC_LOG_STORAGE_KEY = 'qkeer:ring-diagnostic-logs';
const RING_DIAGNOSTIC_LOG_MAX_COUNT = 500;
const RING_DIAGNOSTIC_LOG_MAX_DETAILS_LENGTH = 4000;

const padDiagnosticNumber = (value: number, length: number) => `${value}`.padStart(length, '0');

const formatDiagnosticTime = (date = new Date()) =>
  `${padDiagnosticNumber(date.getHours(), 2)}:${padDiagnosticNumber(date.getMinutes(), 2)}:${padDiagnosticNumber(date.getSeconds(), 2)}.${padDiagnosticNumber(date.getMilliseconds(), 3)}`;

const normalizeDiagnosticDetails = (details: unknown) => {
  if (details == null) return '';
  let text = '';
  if (typeof details === 'string') {
    text = details;
  } else {
    try {
      text = JSON.stringify(details);
    } catch {
      text = String(details);
    }
  }
  return text.length > RING_DIAGNOSTIC_LOG_MAX_DETAILS_LENGTH ? `${text.slice(0, RING_DIAGNOSTIC_LOG_MAX_DETAILS_LENGTH)}...<truncated>` : text;
};

const writeRwStoreLog = (event: string, details: Record<string, any>) => {
  if (isNodeRuntime()) {
    if ((globalThis as any).process?.env?.RING_BLE_STORE_DEBUG === '1') {
      console.info(`[RW STORE] ${event}`, details);
    }
    return;
  }
  console.info(`[RW STORE] ${event}`, details);
  try {
    const raw = uni.getStorageSync?.(RING_DIAGNOSTIC_LOG_STORAGE_KEY);
    const logs = Array.isArray(raw) ? raw : [];
    logs.push({
      id: Date.now() * 1000 + Math.floor(Math.random() * 1000),
      time: formatDiagnosticTime(),
      source: 'RW STORE',
      event,
      details: normalizeDiagnosticDetails(details)
    });
    uni.setStorageSync?.(RING_DIAGNOSTIC_LOG_STORAGE_KEY, logs.slice(-RING_DIAGNOSTIC_LOG_MAX_COUNT));
  } catch {
    // Diagnostic logging must not affect BLE data flow.
  }
};

// The normal RW store trace stays in local storage to avoid flooding the
// diagnostic service. Battery packets are exceptional: they are the evidence
// needed to distinguish a device-read failure from a battery-log API failure.
const writeRwBatteryLog = (event: string, details: Record<string, any>) => {
  writeRwStoreLog(event, details);
  appendRingDiagnosticLog('RW BATTERY', event, details);
};

// 180F/2A19 supplies a percentage only.  Keep listening for the RW-specific
// reply so a standard Battery Service read cannot hide a charging-state frame.
const isRwProprietaryBatteryPacket = (parsed: RingParsedData) => parsed.type === 'battery' && parsed.source !== 'standard_ble_battery_service';

const cacheReceivedBatteryPacket = (parsed: RingParsedData, currentDevice: RingDeviceInfo) => {
  const battery = parsed.battery ?? parsed.batteryLevel ?? parsed.numericValue ?? parsed.value;
  if (battery == null || battery === '') return null;
  const mac = currentDevice.advertis?.macInfo || currentDevice.uniMacId || currentDevice.mac || currentDevice.deviceId || parsed.mac || parsed.uniMacId || parsed.deviceId || '';
  if (!mac) return null;

  try {
    const userInfo = uni.getStorageSync?.('userInfo') || {};
    const userId = userInfo.id || userInfo.userId || userInfo.user_id || userInfo.uid || '';
    if (!userId) return null;
    return writeBatteryDisplayCache({
      userId,
      mac,
      battery,
      status: parsed.status,
      source: `${parsed.protocol || currentDevice.protocol || 'legacy'}-battery-live-packet`,
      nowMs: Number(parsed.receivedAt || parsed.parsedAt || parsed.timestamp || Date.now())
    });
  } catch {
    // A cache update is only a UI fast path; it must never interrupt BLE data handling.
    return null;
  }
};

const summarizeRingDeviceForStoreLog = (device?: RingDeviceInfo | null) => ({
  deviceId: device?.deviceId,
  name: device?.name || device?.deviceName || device?.localName || device?.displayName,
  protocol: device?.protocol,
  uniMacId: device?.uniMacId,
  mac: device?.mac || device?.advertis?.macInfo,
  serviceId: device?.serviceId,
  cmdCharId: device?.cmdCharId,
  dataServiceId: device?.dataServiceId,
  dataCharId: device?.dataCharId,
  lastSeenAt: device?.lastSeenAt
});

const summarizeRingDeviceIdentityForStoreLog = (device?: RingDeviceInfo | null) => {
  if (!device) return null;
  return {
    ...summarizeRingDeviceForStoreLog(device),
    nameKey: normalizeRingName(device),
    stableIdentity: getRingDeviceStableIdentity(device),
    stableConnectionIdentity: getRwStableConnectionIdentity(device),
    matchIds: getRingDeviceMatchIds(device),
    tailMatchIds: getRingDeviceTailMatchIds(device)
  };
};

const shouldIgnoreRwReconnectDisconnectNoise = (device: RingDeviceInfo, expected: RingDeviceInfo | null, reconnecting: boolean) => {
  if (!reconnecting || !expected) return false;
  if (resolveRingProtocol(device) !== 'rw' && resolveRingProtocol(expected) !== 'rw') return false;
  return !isCommunicationReadyDevice(device);
};

// Re-entering a page should reuse an OS-confirmed healthy BLE link instead of
// reopening the adapter/Notify path. RSSI is still probed before reuse, so a
// stale Pinia snapshot cannot bypass reconnect recovery.
const COMMUNICATION_READY_REUSE_LEASE_MS = 30000;
export const useRingBleSdk = (options: UseRingBleSdkOptions = {}) => {
  const devices = ref<RingDeviceInfo[]>([]);
  const deviceInfo = ref<RingDeviceInfo>({});
  // History payloads can contain hundreds of nested records. They are always
  // replaced as complete arrays below, so deep Vue proxies only add main-thread
  // work while BLE notifications are arriving and can delay page taps.
  const receivedData = shallowRef<RingParsedData[]>([]);
  const normalizedData = shallowRef<any[]>([]);
  const isScanning = ref(false);
  const isBluetoothReady = ref(false);
  const reconnectStatus = ref<RingReconnectStatus>('idle');
  const reconnectResult = ref<boolean | null>(null);
  const uploadingStatus = ref<RingUploadingStatus>('idle');
  const rawNotificationListeners = new Set<(notification: RingBleRawNotification) => void>();
  let expectedConnectionDevice: RingDeviceInfo | null = null;
  let lastCommunicationReadyAt = 0;
  let connectionAttemptToken = 0;
  let connectionLifecycleToken = 0;
  let connectInFlight: Promise<RingDeviceInfo> | null = null;
  let connectInFlightKey = '';
  let connectInFlightStartedAt = 0;
  let reconnectInFlight: Promise<boolean> | null = null;
  let reconnectInFlightStartedAt = 0;
  let bluetoothUnavailableObserved = false;
  let bluetoothAvailabilityRecoveryPromise: Promise<void> | null = null;
  let scheduleBluetoothAvailabilityRecovery: () => void = () => undefined;
  let legacyDisconnectRecoveryTimer: ReturnType<typeof setTimeout> | null = null;
  let cancelLegacyDisconnectIdleWait: (() => void) | null = null;
  let legacyDisconnectRecoveryToken = 0;
  // Some L19 firmware/phone combinations briefly drop GATT when the ring is
  // placed in the charging case.  Keep that automatic recovery internal until
  // Notify is restored and a fresh battery status has been read; exposing the
  // intermediate disconnect as "reconnecting" makes a charging action look
  // like a connection failure.
  let legacySilentDisconnectRecoveryActive = false;
  let scheduleLegacyDisconnectRecovery: (target: RingDeviceInfo, reason: unknown) => void = () => undefined;
  let autoReconnectFailureCount = 0;
  let autoReconnectRetryAfter = 0;
  // App 切后台后主动暂停所有自动恢复：后台没有必须保活的 BLE 业务，
  // 继续重连只会耗电，并和另一个客户端（小程序/App）互相抢戒指。
  let runtimeRecoverySuspended = false;
  const AUTO_RECONNECT_BACKOFF_BASE_MS = 1000;
  const AUTO_RECONNECT_BACKOFF_MAX_MS = 30000;
  let rwUploadDisconnectRecoveryTimer: ReturnType<typeof setTimeout> | null = null;
  let rwUploadDisconnectRecoveryToken = 0;
  let lastUploadingStatusChangedAt = 0;
  let parsedDataFlushTimer: ReturnType<typeof setTimeout> | null = null;
  const parsedDataBuffer: RingParsedData[] = [];
  const normalizedDataBuffer: any[] = [];

  const flushBufferedRingData = () => {
    if (parsedDataFlushTimer) {
      clearTimeout(parsedDataFlushTimer);
      parsedDataFlushTimer = null;
    }
    if (parsedDataBuffer.length > 0) {
      receivedData.value = [...receivedData.value, ...parsedDataBuffer.splice(0)];
    }
    if (normalizedDataBuffer.length > 0) {
      normalizedData.value = [...normalizedData.value, ...normalizedDataBuffer.splice(0)];
    }
  };

  const scheduleBufferedRingDataFlush = () => {
    if (parsedDataFlushTimer) return;
    parsedDataFlushTimer = setTimeout(flushBufferedRingData, RING_PARSED_DATA_FLUSH_INTERVAL_MS);
  };

  const clearBufferedRingData = () => {
    if (parsedDataFlushTimer) {
      clearTimeout(parsedDataFlushTimer);
      parsedDataFlushTimer = null;
    }
    parsedDataBuffer.length = 0;
    normalizedDataBuffer.length = 0;
  };

  const applyCachedCommunicationDeviceId = <T extends RingDeviceInfo>(payload: T, source = 'device-info-assign') => {
    const stableMac =
      getBoundReconnectMac(expectedConnectionDevice || payload) ||
      getDeviceIdentityCacheMacFromDevice(expectedConnectionDevice as Record<string, any>) ||
      getDeviceIdentityCacheMacFromDevice(payload as Record<string, any>);
    if (!stableMac) return payload;
    const cachedPayload = applyDeviceIdentityCacheToDevice(payload as Record<string, any>, { mac: stableMac }) as T;
    if (cachedPayload !== payload && cachedPayload.deviceId !== payload.deviceId) {
      writeRwStoreLog('device-identity-cache-applied', {
        source,
        mac: stableMac,
        before: summarizeRingDeviceForStoreLog(payload),
        after: summarizeRingDeviceForStoreLog(cachedPayload)
      });
    }
    return cachedPayload;
  };

  const clearRwUploadDisconnectRecovery = () => {
    rwUploadDisconnectRecoveryToken += 1;
    if (!rwUploadDisconnectRecoveryTimer) return;
    clearTimeout(rwUploadDisconnectRecoveryTimer);
    rwUploadDisconnectRecoveryTimer = null;
  };

  const expirePendingConnectionAttempt = (options: { resetBackoff?: boolean; keepRecovery?: boolean } = {}) => {
    connectionLifecycleToken += 1;
    connectionAttemptToken += 1;
    expectedConnectionDevice = { deviceId: '__cancelled_connection__' };
    connectInFlight = null;
    connectInFlightKey = '';
    reconnectInFlight = null;
    // 掉线/重连失败路径必须保留退避计数，否则每次失败都把延迟清零，
    // 无法形成指数退避。只有用户主动取消/断开等干净路径才重置。
    if (options.resetBackoff !== false) {
      autoReconnectFailureCount = 0;
      autoReconnectRetryAfter = 0;
    }
    // 恢复流程自己触发的"重连失败"事件不能取消它自己的重试定时器。
    if (!options.keepRecovery) clearRwUploadDisconnectRecovery();
    lastCommunicationReadyAt = 0;
  };

  const isConnectionLifecycleCurrent = (token: number) => token === connectionLifecycleToken;

  const clearExpiredConnectionLifecycle = () => {
    lastCommunicationReadyAt = 0;
    // 生命周期已被更新的一轮流程接管。但若断连流程刚刚把状态落到 failed，
    // 要保留它：把"失败"改写成 idle/null 会让上层误以为压根没在重连，
    // 既丢掉失败原因，也可能再排一轮重连。
    if (reconnectStatus.value !== 'failed') {
      reconnectStatus.value = 'idle';
      reconnectResult.value = null;
    }
  };

  const state = {
    devices,
    isScanning
  };

  const bridgeTarget: RingStoreBridgeTarget = {
    get deviceInfo() {
      return deviceInfo.value;
    },
    get receivedData() {
      return receivedData.value;
    },
    get normalizedRingData() {
      return normalizedData.value;
    },
    handleParsedData(parsed) {
      parsedDataBuffer.push(enrichParsedDataWithCurrentRing(deviceInfo.value, parsed));
      scheduleBufferedRingDataFlush();
    },
    handleNormalizedRingData(normalized) {
      normalizedDataBuffer.push(normalized);
      scheduleBufferedRingDataFlush();
    },
    updateDeviceInfo(payload) {
      deviceInfo.value = applyCachedCommunicationDeviceId(payload, 'bridge-update-device-info');
    },
    updateReceivedData(payload) {
      clearBufferedRingData();
      receivedData.value = payload;
    },
    updateNormalizedRingData(payload) {
      clearBufferedRingData();
      normalizedData.value = payload;
    }
  };

  const subscribeRawNotifications = (listener: (notification: RingBleRawNotification) => void) => {
    rawNotificationListeners.add(listener);
    return () => rawNotificationListeners.delete(listener);
  };

  const emitRawNotification = (notification: RingBleRawNotification) => {
    for (const listener of rawNotificationListeners) {
      try {
        listener(notification);
      } catch {
        // Diagnostics observers must never interrupt the production BLE listener.
      }
    }
  };

  // Assigned after the protocol facade has been created. Keeping the callback
  // here lets runtime.onDeviceReady schedule a read without coupling the BLE
  // adapter to application-side battery-log transport.
  let scheduleRwReadyBatteryRead: (device: RingDeviceInfo, reason: string) => void = () => undefined;
  let cancelRwReadyBatteryRead: () => void = () => undefined;

  const runtime: RingBleRuntime = {
    getDeviceInfo: () => deviceInfo.value,
    onRawNotification: emitRawNotification,
    onParsedData: (parsed) => {
      const currentDevice = deviceInfo.value;
      const currentProtocol = resolveRingProtocol(currentDevice);
      const isForCurrentRing = isParsedDataForCurrentRing(currentDevice, parsed) || isRuntimeBlePacketFromCurrentRing(currentDevice, parsed);
      if (!isForCurrentRing) {
        if (parsed.protocol === 'rw' || currentProtocol === 'rw') {
          writeRwStoreLog('parsed-rejected', {
            currentDeviceId: currentDevice.deviceId,
            currentUniMacId: currentDevice.uniMacId,
            currentMac: currentDevice.mac,
            parsed: summarizeParsedForStoreLog(parsed)
          });
        }
        return;
      }
      const parsedForCurrentRing = enrichParsedDataWithCurrentRing(currentDevice, parsed);
      const isRwBatteryPacket =
        parsedForCurrentRing.protocol === 'rw' && (parsedForCurrentRing.type === 'battery' || parsedForCurrentRing.battery != null || parsedForCurrentRing.batteryLevel != null);
      if (isRwBatteryPacket) {
        const cached = cacheReceivedBatteryPacket(parsedForCurrentRing, currentDevice);
        writeRwBatteryLog('packet-received', {
          mac: currentDevice.mac || currentDevice.uniMacId || currentDevice.deviceId,
          parsedMac: parsedForCurrentRing.mac || parsedForCurrentRing.uniMacId || parsedForCurrentRing.deviceId,
          type: parsedForCurrentRing.type,
          battery: parsedForCurrentRing.battery ?? parsedForCurrentRing.batteryLevel ?? parsedForCurrentRing.numericValue ?? parsedForCurrentRing.value,
          status: parsedForCurrentRing.status,
          cachedDisplay: cached?.displayText,
          source: parsedForCurrentRing.source
        });
      }
      const batteryLogReport = reportReceivedBatteryLog(parsedForCurrentRing, currentDevice, (error) => {
        const details = {
          mac: currentDevice.mac || currentDevice.uniMacId || currentDevice.deviceId,
          protocol: currentProtocol,
          error: String((error as any)?.errMsg || (error as any)?.message || error)
        };
        writeRwStoreLog('battery-log-upload-failed', details);
        if (isRwBatteryPacket) writeRwBatteryLog('log-upload-failed', details);
      });
      if (batteryLogReport && (parsedForCurrentRing.protocol === 'rw' || currentProtocol === 'rw')) {
        void batteryLogReport.then((saved) => {
          const details = {
            saved,
            mac: currentDevice.mac || currentDevice.uniMacId || currentDevice.deviceId,
            battery: parsedForCurrentRing.battery ?? parsedForCurrentRing.batteryLevel ?? parsedForCurrentRing.numericValue ?? parsedForCurrentRing.value,
            source: parsedForCurrentRing.source || `rw-battery-${parsedForCurrentRing.type === 'qkeer_v2_last_data' ? 'embedded' : 'received'}`
          };
          writeRwStoreLog('battery-log-report-result', details);
          if (isRwBatteryPacket) writeRwBatteryLog('log-report-result', details);
        });
      } else if (isRwBatteryPacket) {
        writeRwBatteryLog('log-report-skipped', {
          mac: currentDevice.mac || currentDevice.uniMacId || currentDevice.deviceId,
          parsedMac: parsedForCurrentRing.mac || parsedForCurrentRing.uniMacId || parsedForCurrentRing.deviceId,
          battery: parsedForCurrentRing.battery ?? parsedForCurrentRing.batteryLevel ?? parsedForCurrentRing.numericValue ?? parsedForCurrentRing.value,
          hasToken: Boolean(uni.getStorageSync?.('token'))
        });
      }
      const receivedCountBefore = receivedData.value.length;
      const normalizedCountBefore = normalizedData.value.length;
      handleRingParsedData(bridgeTarget, parsedForCurrentRing);
      if (parsedForCurrentRing.protocol === 'rw' || currentProtocol === 'rw') {
        writeRwStoreLog('parsed-accepted', {
          parsed: summarizeParsedForStoreLog(parsedForCurrentRing),
          receivedCountBefore,
          receivedCountAfter: receivedData.value.length,
          normalizedCountBefore,
          normalizedCountAfter: normalizedData.value.length,
          receivedBufferCount: parsedDataBuffer.length,
          normalizedBufferCount: normalizedDataBuffer.length,
          appendedReceived: receivedData.value.length !== receivedCountBefore || parsedDataBuffer.length > 0,
          appendedNormalized: normalizedData.value.length !== normalizedCountBefore || normalizedDataBuffer.length > 0,
          latestNormalized: normalizedData.value[normalizedData.value.length - 1]
        });
      }
    },
    onDeviceReady: (payload) => {
      if (!isExpectedRingDevice(expectedConnectionDevice, payload)) return;
      if (resolveRingProtocol(payload) === 'rw' || resolveRingProtocol(expectedConnectionDevice || {}) === 'rw') {
        clearRwUploadDisconnectRecovery();
      }
      deviceInfo.value = applyCachedCommunicationDeviceId(payload, 'runtime-device-ready');
      scheduleRwReadyBatteryRead(deviceInfo.value, 'device-ready');
    },
    onDisconnected: (reason) => {
      // autoReconnectLegacyRing 重试耗尽时会带 kind 标记。它本身就是恢复流程的
      // 最后一环，不能再排一次恢复，否则失败→恢复→失败会无限循环。
      const reconnectFailedAfterRetries = (reason as Record<string, any> | undefined)?.kind === 'reconnect-failed';
      const disconnectedDeviceId = (reason as Record<string, any> | undefined)?.deviceId;
      if (disconnectedDeviceId && deviceInfo.value.deviceId && disconnectedDeviceId !== deviceInfo.value.deviceId) {
        if (resolveRingProtocol(deviceInfo.value) === 'rw' || resolveRingProtocol(expectedConnectionDevice || {}) === 'rw') {
          writeRwStoreLog('disconnected-ignored', {
            reason,
            current: summarizeRingDeviceIdentityForStoreLog(deviceInfo.value),
            expected: summarizeRingDeviceIdentityForStoreLog(expectedConnectionDevice)
          });
        }
        return;
      }
      if (shouldIgnoreRwReconnectDisconnectNoise(deviceInfo.value, expectedConnectionDevice, reconnectStatus.value === 'reconnecting')) {
        writeRwStoreLog('disconnected-ignored-during-reconnect', {
          reason,
          current: summarizeRingDeviceIdentityForStoreLog(deviceInfo.value),
          expected: summarizeRingDeviceIdentityForStoreLog(expectedConnectionDevice),
          connectInFlightKey,
          elapsedMs: connectInFlightStartedAt ? Date.now() - connectInFlightStartedAt : 0,
          lifecycleToken: connectionLifecycleToken,
          attemptToken: connectionAttemptToken
        });
        return;
      }
      if (resolveRingProtocol(deviceInfo.value) === 'rw' || resolveRingProtocol(expectedConnectionDevice || {}) === 'rw') {
        const isManualDisconnect = expectedConnectionDevice?.deviceId === '__cancelled_connection__';
        const uploadStatusAgeMs = lastUploadingStatusChangedAt ? Date.now() - lastUploadingStatusChangedAt : Number.POSITIVE_INFINITY;
        const isDuringOrJustAfterUpload =
          uploadingStatus.value === 'uploading' || (uploadingStatus.value === 'success' && uploadStatusAgeMs <= RW_UPLOAD_SUCCESS_DISCONNECT_GRACE_MS);
        const hasRecoverableTarget = Boolean(
          deviceInfo.value.deviceId ||
          deviceInfo.value.mac ||
          deviceInfo.value.uniMacId ||
          expectedConnectionDevice?.deviceId ||
          expectedConnectionDevice?.mac ||
          expectedConnectionDevice?.uniMacId
        );
        const isConnectedRuntime =
          reconnectStatus.value === 'success' ||
          reconnectResult.value === true ||
          isCommunicationReadyDevice(deviceInfo.value) ||
          Boolean(lastCommunicationReadyAt && Date.now() - lastCommunicationReadyAt <= 30000);
        const shouldRecoverRwDisconnect =
          !reconnectFailedAfterRetries && !runtimeRecoverySuspended && !isManualDisconnect && hasRecoverableTarget && (isDuringOrJustAfterUpload || isConnectedRuntime);
        if (shouldRecoverRwDisconnect) {
          const expectedBoundMac = getBoundReconnectMac(expectedConnectionDevice || deviceInfo.value);
          const runtimeDeviceConflictsBoundMac = hasConflictingMacLikeCommunicationId(deviceInfo.value, expectedBoundMac);
          const targetDevice: RingDeviceInfo =
            expectedBoundMac && runtimeDeviceConflictsBoundMac
              ? buildBoundMacReconnectTarget((expectedConnectionDevice || deviceInfo.value) as RingDeviceInfo, expectedBoundMac, 'rw')
              : {
                  ...expectedConnectionDevice,
                  ...deviceInfo.value,
                  protocol: 'rw',
                  notifyEnabled: false
                };
          const recoveryToken = (rwUploadDisconnectRecoveryToken += 1);
          expectedConnectionDevice = targetDevice;
          deviceInfo.value = targetDevice;
          reconnectStatus.value = 'reconnecting';
          reconnectResult.value = null;
          writeRwStoreLog('upload-disconnect-recovery-start', {
            reason,
            recoveryReason: isDuringOrJustAfterUpload ? 'uploading' : 'connected-runtime',
            uploadingStatus: uploadingStatus.value,
            uploadStatusAgeMs,
            reconnectStatus: reconnectStatus.value,
            reconnectResult: reconnectResult.value,
            target: summarizeRingDeviceForStoreLog(targetDevice),
            expectedBoundMac,
            runtimeDeviceConflictsBoundMac,
            elapsedMs: lastCommunicationReadyAt ? Date.now() - lastCommunicationReadyAt : null
          });
          if (rwUploadDisconnectRecoveryTimer) {
            clearTimeout(rwUploadDisconnectRecoveryTimer);
          }
          const recoveryReason = isDuringOrJustAfterUpload ? 'uploading' : 'connected-runtime';
          const attemptRwUploadRecovery = (attempt: number) => {
            rwUploadDisconnectRecoveryTimer = null;
            if (recoveryToken !== rwUploadDisconnectRecoveryToken) return;
            if (runtimeRecoverySuspended) {
              writeRwStoreLog('upload-disconnect-recovery-suspended-skip', {
                recoveryReason,
                target: summarizeRingDeviceForStoreLog(targetDevice)
              });
              return;
            }
            const retryOrFail = (error?: unknown) => {
              if (recoveryToken !== rwUploadDisconnectRecoveryToken) return;
              if (attempt >= RW_UPLOAD_DISCONNECT_RECOVERY_MAX_ATTEMPTS) {
                clearDisconnectedRuntimeState();
                return;
              }
              // 失败后按退避重新武装，而不是一次失败就彻底放弃。
              const retryDelayMs = Math.max(500, autoReconnectRetryAfter - Date.now());
              writeRwStoreLog('upload-disconnect-recovery-retry', {
                recoveryReason,
                attempt,
                maxAttempts: RW_UPLOAD_DISCONNECT_RECOVERY_MAX_ATTEMPTS,
                retryDelayMs,
                target: summarizeRingDeviceForStoreLog(targetDevice),
                message: error === undefined ? '' : error instanceof Error ? error.message : String(error)
              });
              rwUploadDisconnectRecoveryTimer = setTimeout(() => attemptRwUploadRecovery(attempt + 1), retryDelayMs);
            };
            void reconnect()
              .then((success) => {
                if (recoveryToken !== rwUploadDisconnectRecoveryToken) return;
                writeRwStoreLog('upload-disconnect-recovery-result', {
                  success,
                  recoveryReason,
                  attempt,
                  target: summarizeRingDeviceForStoreLog(targetDevice),
                  current: summarizeRingDeviceForStoreLog(deviceInfo.value)
                });
                if (!success) retryOrFail();
              })
              .catch((error) => {
                if (recoveryToken !== rwUploadDisconnectRecoveryToken) return;
                writeRwStoreLog('upload-disconnect-recovery-failed', {
                  recoveryReason,
                  attempt,
                  target: summarizeRingDeviceForStoreLog(targetDevice),
                  message: error instanceof Error ? error.message : String(error)
                });
                retryOrFail(error);
              });
          };
          rwUploadDisconnectRecoveryTimer = setTimeout(() => attemptRwUploadRecovery(1), RW_UPLOAD_DISCONNECT_RECOVERY_DELAY_MS);
          return;
        }
        writeRwStoreLog('disconnected-runtime-reset', {
          reason,
          current: summarizeRingDeviceIdentityForStoreLog(deviceInfo.value),
          expected: summarizeRingDeviceIdentityForStoreLog(expectedConnectionDevice),
          connectInFlightKey,
          elapsedMs: connectInFlightStartedAt ? Date.now() - connectInFlightStartedAt : 0,
          lifecycleTokenBefore: connectionLifecycleToken,
          attemptTokenBefore: connectionAttemptToken
        });
      }
      if (resolveRingProtocol(deviceInfo.value) === 'legacy' || resolveRingProtocol(expectedConnectionDevice || {}) === 'legacy') {
        const isManualDisconnect = expectedConnectionDevice?.deviceId === '__cancelled_connection__';
        const wasConnectedRuntime =
          reconnectStatus.value === 'success' ||
          reconnectResult.value === true ||
          isCommunicationReadyDevice(deviceInfo.value) ||
          Boolean(lastCommunicationReadyAt && Date.now() - lastCommunicationReadyAt <= 30000);
        const targetDevice = {
          ...deviceInfo.value,
          ...expectedConnectionDevice,
          protocol: 'legacy' as const,
          connected: false,
          notifyEnabled: false
        } as RingDeviceInfo;
        const hasRecoverableTarget = Boolean(targetDevice.deviceId || targetDevice.mac || targetDevice.uniMacId);
        if (!reconnectFailedAfterRetries && !runtimeRecoverySuspended && !isManualDisconnect && hasRecoverableTarget) {
          const exclusive = getLegacyBleHistoryExclusiveSnapshot(targetDevice);
          legacySilentDisconnectRecoveryActive = wasConnectedRuntime;
          expectedConnectionDevice = targetDevice;
          deviceInfo.value = targetDevice;
          lastCommunicationReadyAt = 0;
          if (!legacySilentDisconnectRecoveryActive) {
            reconnectStatus.value = 'reconnecting';
            reconnectResult.value = null;
          }
          writeRwStoreLog('legacy-physical-disconnect-recovery-scheduled', {
            reason,
            exclusive,
            uploadingStatus: uploadingStatus.value,
            silent: legacySilentDisconnectRecoveryActive,
            target: summarizeRingDeviceForStoreLog(targetDevice)
          });
          scheduleLegacyDisconnectRecovery(targetDevice, reason);
          return;
        }
      }
      expirePendingConnectionAttempt({ resetBackoff: false, keepRecovery: reconnectFailedAfterRetries });
      resetRingRuntimeState(bridgeTarget);
      expectedConnectionDevice = null;
      uploadingStatus.value = 'idle';
      reconnectStatus.value = 'failed';
      reconnectResult.value = false;
    },
    onBluetoothReadyChange: (ready) => {
      isBluetoothReady.value = ready;
      if (!ready) {
        bluetoothUnavailableObserved = true;
        return;
      }
      if (!bluetoothUnavailableObserved) return;

      bluetoothUnavailableObserved = false;
      scheduleBluetoothAvailabilityRecovery();
    },
    onReconnectStatusChange: (status) => {
      if (legacySilentDisconnectRecoveryActive && (status === 'reconnecting' || status === 'failed')) {
        writeRwStoreLog('legacy-silent-disconnect-recovery-status-suppressed', {
          status,
          current: summarizeRingDeviceForStoreLog(deviceInfo.value)
        });
        return;
      }
      reconnectStatus.value = status;
    },
    onReconnectResultChange: (success) => {
      if (legacySilentDisconnectRecoveryActive && success !== true) {
        writeRwStoreLog('legacy-silent-disconnect-recovery-result-suppressed', {
          success,
          current: summarizeRingDeviceForStoreLog(deviceInfo.value)
        });
        return;
      }
      reconnectResult.value = success;
    },
    onUploadingStatusChange: (status) => {
      uploadingStatus.value = status;
      lastUploadingStatusChangedAt = Date.now();
    },
    getBoundDevice: options.getBoundDevice,
    bindDevice: options.bindDevice,
    unbindDevice: options.unbindDevice,
    uploadHistoricalRecords: options.uploadHistoricalRecords
  };

  let adapter: LegacyRingAdapter = createRingBleFacade(state, runtime);
  let bluetoothInitPromise: Promise<unknown> | null = null;
  let bluetoothInitProtocol: RingProtocolKind | null = null;
  let rwReadyBatteryReadTimer: ReturnType<typeof setTimeout> | null = null;
  let cancelRwReadyBatteryIdleWait: (() => void) | null = null;
  let rwReadyBatteryReadPromise: Promise<void> | null = null;
  let rwReadyBatteryReadKey = '';
  let rwReadyBatteryReadAt = 0;

  cancelRwReadyBatteryRead = () => {
    if (rwReadyBatteryReadTimer) {
      clearTimeout(rwReadyBatteryReadTimer);
      rwReadyBatteryReadTimer = null;
    }
    cancelRwReadyBatteryIdleWait?.();
    cancelRwReadyBatteryIdleWait = null;
  };

  scheduleRwReadyBatteryRead = (device, reason) => {
    if (resolveRingProtocol(device) !== 'rw' || !device.deviceId) return;
    const stableIdentity = getRingDeviceStableIdentity(device) || device.deviceId;
    if (!stableIdentity) return;
    const now = Date.now();
    if (rwReadyBatteryReadKey === stableIdentity && now - rwReadyBatteryReadAt < RW_READY_BATTERY_READ_DEDUP_MS) {
      writeRwBatteryLog('read-skip', {
        reason,
        skipReason: rwReadyBatteryReadPromise ? 'in-flight' : 'dedup',
        mac: stableIdentity,
        elapsedMs: now - rwReadyBatteryReadAt
      });
      return;
    }

    cancelRwReadyBatteryRead();
    const scheduleAttempt = (delayMs: number, attemptReason: string) => {
      rwReadyBatteryReadTimer = setTimeout(
        () => {
          rwReadyBatteryReadTimer = null;
          const current = deviceInfo.value;
          if (
            resolveRingProtocol(current) !== 'rw' ||
            !isCommunicationReadyDevice(current) ||
            current.deviceId !== device.deviceId ||
            getRingDeviceStableIdentity(current) !== stableIdentity
          ) {
            writeRwBatteryLog('read-skip', {
              reason: attemptReason,
              skipReason: 'device-changed',
              mac: stableIdentity,
              current: summarizeRingDeviceForStoreLog(current)
            });
            return;
          }

          const exclusive = getLegacyBleHistoryExclusiveSnapshot(current);
          if (exclusive.active) {
            writeRwBatteryLog('read-wait-history', {
              reason: attemptReason,
              mac: stableIdentity,
              exclusive
            });
            cancelRwReadyBatteryIdleWait = onLegacyBleCommandSessionIdle(() => {
              cancelRwReadyBatteryIdleWait?.();
              cancelRwReadyBatteryIdleWait = null;
              // RW history can begin a short continuation immediately after the
              // first receive lease is released. Give that continuation time to
              // claim the lease before sending the automatic battery probe.
              scheduleAttempt(RW_READY_BATTERY_HISTORY_IDLE_GRACE_MS, `${attemptReason}:history-idle`);
            }, current);
            // The history session may complete between the snapshot and listener registration.
            if (!getLegacyBleHistoryExclusiveSnapshot(current).active) {
              cancelRwReadyBatteryIdleWait?.();
              cancelRwReadyBatteryIdleWait = null;
              scheduleAttempt(RW_READY_BATTERY_HISTORY_IDLE_GRACE_MS, `${attemptReason}:history-idle-race`);
            }
            return;
          }

          rwReadyBatteryReadKey = stableIdentity;
          rwReadyBatteryReadAt = Date.now();
          const targetAdapter = adapter;
          const readTask = (async () => {
            const pendingBattery = targetAdapter.waitForParsedData(isRwProprietaryBatteryPacket, RW_READY_BATTERY_READ_TIMEOUT_MS);
            pendingBattery.catch(() => undefined);
            writeRwBatteryLog('read-start', {
              reason: attemptReason,
              mac: stableIdentity,
              deviceId: current.deviceId,
              timeoutMs: RW_READY_BATTERY_READ_TIMEOUT_MS
            });
            await targetAdapter.sendBatteryCommand();
            const parsed = await pendingBattery;
            writeRwBatteryLog('read-result', {
              reason: attemptReason,
              mac: stableIdentity,
              battery: parsed.battery ?? parsed.batteryLevel ?? parsed.numericValue ?? parsed.value,
              status: parsed.status,
              chargingStatus: parsed.chargingStatus,
              chargingStatusText: parsed.chargingStatusText,
              rawBattery: parsed.batteryRawValue,
              source: parsed.source,
              type: parsed.type
            });
          })()
            .catch((error) => {
              writeRwBatteryLog('read-failed', {
                reason: attemptReason,
                mac: stableIdentity,
                message: error instanceof Error ? error.message : String((error as any)?.errMsg || error)
              });
            })
            .finally(() => {
              if (rwReadyBatteryReadPromise === readTask) {
                rwReadyBatteryReadPromise = null;
              }
            });
          rwReadyBatteryReadPromise = readTask;
        },
        Math.max(0, delayMs)
      );
    };

    scheduleAttempt(RW_READY_BATTERY_READ_DELAY_MS, reason);
  };

  const switchAdapter = async (protocol: RingProtocolKind) => {
    if (adapter.protocol === protocol) return adapter;
    await adapter.cleanup();
    adapter = await createRingBleAdapterByProtocolAsync(protocol, state, runtime);
    return adapter;
  };

  const isConnected = computed(() => isCommunicationReadyDevice(deviceInfo.value));

  const initBluetoothForProtocol = async (protocol: RingProtocolKind) => {
    if (adapter.protocol === protocol && isBluetoothReady.value) {
      writeRwStoreLog('bluetooth-init-ready-reused', {
        protocol,
        reason: 'adapter-already-ready'
      });
      return true;
    }

    if (bluetoothInitPromise) {
      if (bluetoothInitProtocol === protocol) {
        writeRwStoreLog('bluetooth-init-inflight-reused', {
          protocol,
          reason: 'same-protocol-init-running'
        });
        return bluetoothInitPromise;
      }
      await bluetoothInitPromise.catch(() => undefined);
      if (adapter.protocol === protocol && isBluetoothReady.value) return true;
    }

    const initTask = (async () => {
      const targetAdapter = await switchAdapter(protocol);
      return ensureLegacyBluetoothReady(targetAdapter, runtime);
    })();
    bluetoothInitPromise = initTask;
    bluetoothInitProtocol = protocol;
    try {
      return await initTask;
    } finally {
      if (bluetoothInitPromise === initTask) {
        bluetoothInitPromise = null;
        bluetoothInitProtocol = null;
      }
    }
  };

  const initBluetooth = async () => {
    const currentDevice = deviceInfo.value as RingDeviceInfo;
    const protocol = resolveRingProtocol(currentDevice);
    return initBluetoothForProtocol(protocol);
  };

  const normalizeScanOptions = (input?: string[] | StartScanOptions): StartScanOptions => {
    if (Array.isArray(input)) return { prefixes: input };
    return input || {};
  };

  const findKnownDevice = (...ids: Array<string | undefined>) => {
    const targets = ids.filter(Boolean) as string[];
    if (targets.length === 0) return null;
    const fullMacTargetKeys = targets.map(normalizeFullBleMacKey).filter(Boolean);
    return (
      devices.value.find((device) => {
        if (fullMacTargetKeys.length > 0) {
          const trustedScanMacKey = normalizeFullBleMacKey(getTrustedScannedAdvertisedMac(device));
          return Boolean(trustedScanMacKey && fullMacTargetKeys.includes(trustedScanMacKey));
        }
        const deviceIds = getRingDeviceMatchIds(device);
        const stableIds = getStableSwitchingIdentityIds(device)
          .map(normalizeRingIdentity)
          .filter((value) => value.length >= 6);
        return targets.some((id) => {
          if (deviceIds.includes(id)) return true;

          const normalizedTarget = normalizeRingIdentity(id);
          if (
            normalizedTarget.length >= 6 &&
            stableIds.some((stableId) => stableId === normalizedTarget || stableId.endsWith(normalizedTarget.slice(-6)) || normalizedTarget.endsWith(stableId.slice(-6)))
          ) {
            return true;
          }

          return isSameRingDevice(device, {
            deviceId: id,
            ...(isColonSeparatedBleMac(id) ? { mac: id, uniMacId: id } : {})
          } as RingDeviceInfo);
        });
      }) || null
    );
  };

  const startScanWithProtocol = async (protocol: RingProtocolKind, input?: string[] | StartScanOptions) => {
    await initBluetoothForProtocol(protocol);
    return adapter.startScan(normalizeScanOptions(input));
  };

  const startScan = async (input?: string[] | StartScanOptions) => {
    if (!deviceInfo.value.deviceId) {
      return startScanWithProtocol('legacy', input);
    }
    await initBluetooth();
    return adapter.startScan(normalizeScanOptions(input));
  };

  const stopScan = () => adapter.stopScan();

  const connectDevice = async (payload: ConnectRingDeviceOptions) => {
    const sourceDevice = payload.sourceDevice || findKnownDevice(payload.deviceId, payload.uniMacId);
    const protocol = resolveRingProtocol(sourceDevice || payload);
    const currentDevice = deviceInfo.value;
    const sourceStableIdentity =
      protocol === 'rw' ? getRwStableConnectionIdentity(sourceDevice, payload.uniMacId) : getLegacyStableConnectionIdentity(sourceDevice, payload.uniMacId);
    const strictTargetMac = getStrictConnectTargetMac(payload, sourceDevice, sourceStableIdentity);
    if (strictTargetMac) {
      const strictTarget = {
        ...payload,
        mac: strictTargetMac,
        uniMacId: strictTargetMac,
        protocol
      } as RingDeviceInfo;
      const sourceScanMac = getScannedAdvertisedMac(sourceDevice);
      const sourceIsStrictScanMatch = payload.fromScan ? isStrictBoundScanCandidate(strictTarget, sourceDevice) : isFreshStrictBoundRuntimeScanDevice(strictTarget, sourceDevice);
      const fallbackMac = getRawScannedAdvertisedMac(sourceDevice);
      const scanAge = Date.now() - Number(sourceDevice?.lastSeenAt || 0);
      const scanIdentityFallback =
        !sourceIsStrictScanMatch &&
        payload.allowScanIdentityFallback === true &&
        payload.fromScan === true &&
        protocol === 'legacy' &&
        sourceDevice?.deviceId === payload.deviceId &&
        scanAge >= 0 &&
        scanAge <= SCAN_MATCH_CONTEXT_TTL_MS &&
        Boolean(fallbackMac && normalizeFullBleMacKey(fallbackMac) === normalizeFullBleMacKey(payload.deviceId)) &&
        !hasConflictingProtocols(strictTarget, sourceDevice);
      if (scanIdentityFallback) rememberScanIdentityPair(payload.deviceId, strictTargetMac);
      if (scanIdentityFallback)
        appendRingDiagnosticLog('RW CONNECT', 'connect-scan-identity-fallback', {
          deviceId: payload.deviceId,
          targetMac: strictTargetMac,
          rawMac: fallbackMac,
          scanAge
        });
      if (!sourceIsStrictScanMatch && !scanIdentityFallback) {
        // Compact, explicitly uploaded evidence: store-only logs do not reach backend.
        appendRingDiagnosticLog('RW CONNECT', 'connect-block-no-scan-mac-match', {
          diagnosticVersion: 'identity-gate-v1',
          deviceId: payload.deviceId,
          targetMac: strictTargetMac,
          protocol,
          fromScan: Boolean(payload.fromScan),
          sourceId: sourceDevice?.deviceId || '',
          rawMac: getRawScannedAdvertisedMac(sourceDevice),
          scanMac: sourceScanMac,
          runtimeMac: getFreshRuntimeScanMatchedMac(sourceDevice),
          explicitMac: getExplicitMacFromDevice(sourceDevice),
          lastSeenAt: sourceDevice?.lastSeenAt || 0,
          ageMs: sourceDevice?.lastSeenAt ? Date.now() - Number(sourceDevice.lastSeenAt) : null,
          rawEvidence: hasRawScanAdvertisEvidence(sourceDevice),
          protocolConflict: Boolean(sourceDevice && hasConflictingProtocols(strictTarget, sourceDevice)),
          knownCount: devices.value.length,
          sourcePresent: Boolean(sourceDevice)
        });
        writeRwStoreLog('connect-block-no-scan-mac-match', {
          targetMac: strictTargetMac,
          sourceScanMac,
          sourceRuntimeScanMac: getFreshRuntimeScanMatchedMac(sourceDevice),
          payload: {
            deviceId: payload.deviceId,
            deviceName: payload.deviceName,
            uniMacId: payload.uniMacId,
            fromScan: payload.fromScan,
            bindAfterConnected: payload.bindAfterConnected
          },
          sourceDevice: summarizeRingDeviceForStoreLog(sourceDevice),
          knownDeviceCount: devices.value.length,
          scanCandidates: devices.value.slice(0, 12).map((device) => ({
            deviceId: device.deviceId,
            name: device.name || device.deviceName,
            mac: device.mac,
            uniMacId: device.uniMacId,
            scanMac: getScannedAdvertisedMac(device),
            rawScanMac: getRawScannedAdvertisedMac(device),
            runtimeScanMac: getFreshRuntimeScanMatchedMac(device),
            fromScan: (device as Record<string, unknown>).fromScan,
            lastSeenAt: device.lastSeenAt
          }))
        });
        throw new Error('未扫描到绑定设备，请靠近戒指后重新搜索');
      }
    }
    const stableBusinessMac =
      strictTargetMac ||
      normalizeFullBleMacText(sourceStableIdentity) ||
      normalizeFullBleMacText(sourceDevice?.mac) ||
      normalizeFullBleMacText(sourceDevice?.advertis?.macInfo) ||
      normalizeFullBleMacText(payload.uniMacId);
    const communicationDeviceId = getRingCommunicationDeviceId(sourceDevice, payload.deviceId);
    let targetDevice: RingDeviceInfo = {
      ...sourceDevice,
      deviceId: communicationDeviceId,
      platformDeviceId: communicationDeviceId || sourceDevice?.platformDeviceId || sourceDevice?.deviceId,
      uniMacId:
        stableBusinessMac ||
        (protocol === 'rw' ? sourceDevice?.uniMacId || sourceStableIdentity || payload.uniMacId : payload.uniMacId || sourceDevice?.uniMacId || sourceStableIdentity),
      mac: stableBusinessMac || sourceStableIdentity || sourceDevice?.mac,
      advertis: stableBusinessMac
        ? {
            ...(sourceDevice?.advertis || {}),
            macInfo: stableBusinessMac
          }
        : sourceDevice?.advertis,
      protocol
    };
    if (stableBusinessMac && communicationDeviceId) {
      const cacheRecord = markDeviceIdentityCacheConnected({
        mac: stableBusinessMac,
        deviceId: communicationDeviceId,
        name: targetDevice.name || targetDevice.deviceName || payload.deviceName,
        source: payload.bindAfterConnected ? 'first-bind' : payload.fromScan ? 'scan-match' : 'connect-verified'
      });
      writeRwStoreLog('device-identity-cache-preconnect-updated', {
        source: cacheRecord?.source,
        mac: cacheRecord?.mac,
        deviceId: cacheRecord?.deviceId,
        platform: cacheRecord?.platform,
        userId: cacheRecord?.userId,
        target: summarizeRingDeviceForStoreLog(targetDevice)
      });
    }
    if (stableBusinessMac) {
      targetDevice = applyCachedCommunicationDeviceId(targetDevice, 'connect-target');
    }
    const connectKey = [protocol, targetDevice.deviceId || payload.deviceId || '', sourceStableIdentity || targetDevice.uniMacId || targetDevice.mac || ''].join('|');
    if (connectInFlight && connectInFlightKey === connectKey) {
      if (protocol === 'rw') {
        writeRwStoreLog('connect-reuse-inflight', {
          connectKey,
          elapsedMs: connectInFlightStartedAt ? Date.now() - connectInFlightStartedAt : 0,
          target: summarizeRingDeviceForStoreLog(targetDevice)
        });
      }
      return connectInFlight;
    }
    if (connectInFlight) {
      if (protocol === 'rw') {
        writeRwStoreLog('connect-wait-other-inflight', {
          connectKey,
          pendingKey: connectInFlightKey,
          elapsedMs: connectInFlightStartedAt ? Date.now() - connectInFlightStartedAt : 0,
          target: summarizeRingDeviceForStoreLog(targetDevice)
        });
      }
      const pendingConnect = connectInFlight;
      const pendingConnectedDevice = await pendingConnect.catch(() => null);
      if (pendingConnectedDevice && isSameSwitchingRingDevice(pendingConnectedDevice, targetDevice)) {
        if (protocol === 'rw') {
          writeRwStoreLog('connect-other-inflight-matched', {
            connectKey,
            connected: summarizeRingDeviceForStoreLog(pendingConnectedDevice)
          });
        }
        return pendingConnectedDevice;
      }
    }

    const runConnect = async () => {
      const switchingDevice = isSwitchingRingDevice(currentDevice, targetDevice);

      if (switchingDevice) {
        if (protocol === 'rw') {
          writeRwStoreLog('connect-switch-device', {
            current: summarizeRingDeviceForStoreLog(currentDevice),
            target: summarizeRingDeviceForStoreLog(targetDevice)
          });
        }
        await disconnectLegacyRing(adapter, runtime, currentDevice.deviceId);
        resetRingRuntimeState(bridgeTarget);
      }

      const startToken = connectionAttemptToken;
      const targetAdapter = await switchAdapter(protocol);
      if (startToken !== connectionAttemptToken) {
        lastCommunicationReadyAt = 0;
        if (protocol === 'rw') {
          writeRwStoreLog('connect-cancelled-before-start', {
            connectKey,
            startToken,
            currentToken: connectionAttemptToken
          });
        }
        throw new Error('Ring BLE connection attempt was cancelled.');
      }
      const attemptToken = (connectionAttemptToken += 1);
      expectedConnectionDevice = targetDevice;
      if (protocol === 'rw') {
        writeRwStoreLog('connect-attempt-start', {
          connectKey,
          attemptToken,
          payload: {
            deviceId: payload.deviceId,
            deviceName: payload.deviceName,
            uniMacId: payload.uniMacId,
            fromScan: payload.fromScan,
            bindAfterConnected: payload.bindAfterConnected
          },
          target: summarizeRingDeviceForStoreLog(targetDevice),
          sourceDevice: summarizeRingDeviceForStoreLog(sourceDevice),
          current: summarizeRingDeviceForStoreLog(currentDevice)
        });
      }
      const connectedRaw = await connectLegacyRing(targetAdapter, runtime, { ...payload, sourceDevice: targetDevice });
      const connected = applyCachedCommunicationDeviceId(connectedRaw, 'connect-result');
      if (attemptToken !== connectionAttemptToken || !isExpectedRingDevice(expectedConnectionDevice, connected)) {
        lastCommunicationReadyAt = 0;
        if (protocol === 'rw') {
          writeRwStoreLog('connect-cancelled-after-result', {
            connectKey,
            attemptToken,
            currentToken: connectionAttemptToken,
            expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice),
            connected: summarizeRingDeviceForStoreLog(connected)
          });
        }
        throw new Error('Ring BLE connection attempt was cancelled.');
      }
      // Publish a new object: adapters may complete fields on a shared raw object,
      // which does not invalidate Vue consumers that cached the scan-only shape.
      deviceInfo.value = { ...connected };
      lastCommunicationReadyAt = Date.now();
      // 连接成功即清零退避，下一次掉线从最小延迟重新开始，不被旧失败拖慢。
      autoReconnectFailureCount = 0;
      autoReconnectRetryAfter = 0;
      legacySilentDisconnectRecoveryActive = false;
      if (isCommunicationReadyDevice(connected)) {
        reconnectStatus.value = 'success';
        reconnectResult.value = true;
      }
      if (protocol === 'rw') {
        writeRwStoreLog('connect-attempt-result', {
          connectKey,
          ready: isCommunicationReadyDevice(connected),
          connected: summarizeRingDeviceForStoreLog(connected)
        });
      }
      const cacheMac =
        stableBusinessMac ||
        getDeviceIdentityCacheMacFromDevice(connected as Record<string, any>) ||
        getDeviceIdentityCacheMacFromDevice(targetDevice as Record<string, any>) ||
        getDeviceIdentityCacheMacFromDevice(sourceDevice as Record<string, any>);
      const cacheDeviceId = String(connected.deviceId || targetDevice.deviceId || payload.deviceId || '').trim();
      if (cacheMac && cacheDeviceId) {
        const cacheRecord = markDeviceIdentityCacheConnected({
          mac: cacheMac,
          deviceId: cacheDeviceId,
          name: connected.name || (connected as Record<string, any>).deviceName || targetDevice.name || targetDevice.deviceName || payload.deviceName,
          source: payload.bindAfterConnected ? 'first-bind' : payload.fromScan ? 'scan-match' : 'connect-verified'
        });
        if (protocol === 'rw') {
          writeRwStoreLog('device-identity-cache-connected', {
            source: cacheRecord?.source,
            mac: cacheRecord?.mac,
            deviceId: cacheRecord?.deviceId,
            platform: cacheRecord?.platform,
            userId: cacheRecord?.userId
          });
        }
      }
      return connected;
    };

    connectInFlightKey = connectKey;
    connectInFlightStartedAt = Date.now();
    if (protocol === 'rw') {
      writeRwStoreLog('connect-request', {
        connectKey,
        target: summarizeRingDeviceForStoreLog(targetDevice),
        sourceDevice: summarizeRingDeviceForStoreLog(sourceDevice),
        current: summarizeRingDeviceForStoreLog(currentDevice)
      });
    }
    const currentConnect = runConnect();
    connectInFlight = currentConnect;
    try {
      return await currentConnect;
    } catch (error) {
      // connectInFlightKey 相同的两次尝试可能是不同 Promise。只有仍是"当前"
      // 尝试时才能清理状态/关闭半连接，否则会把后来的连接误杀。
      const isCurrentAttempt = connectInFlight === currentConnect;
      const runtimeDevice = deviceInfo.value;
      const hasRuntimeDevice = Boolean(runtimeDevice.deviceId);
      const runtimeIsTarget = hasRuntimeDevice && isSameRingDevice(runtimeDevice, targetDevice);
      const cleanupDeviceId = runtimeIsTarget ? runtimeDevice.deviceId : targetDevice.deviceId || payload.deviceId || '';
      const shouldCleanupPartialConnection = isCurrentAttempt && Boolean(cleanupDeviceId) && (!hasRuntimeDevice || runtimeIsTarget);
      if (protocol === 'rw') {
        writeRwStoreLog('connect-attempt-error', {
          connectKey,
          isCurrentAttempt,
          elapsedMs: connectInFlightStartedAt ? Date.now() - connectInFlightStartedAt : 0,
          cleanupDeviceId,
          cleanupPartialConnection: shouldCleanupPartialConnection,
          message: error instanceof Error ? error.message : String(error)
        });
      }
      if (shouldCleanupPartialConnection) {
        expirePendingConnectionAttempt();
        await adapter.disconnect(cleanupDeviceId).catch(() => undefined);
        resetRingRuntimeState(bridgeTarget);
        expectedConnectionDevice = null;
        uploadingStatus.value = 'idle';
        reconnectStatus.value = 'failed';
        reconnectResult.value = false;
        lastCommunicationReadyAt = 0;
      }
      throw error;
    } finally {
      if (connectInFlight === currentConnect) {
        connectInFlight = null;
        connectInFlightKey = '';
        connectInFlightStartedAt = 0;
      }
    }
  };

  const handleConnectDevice = (deviceId: string, deviceName: string, uniMacId = '', fromScan = false) => {
    return connectDevice({
      deviceId,
      deviceName,
      uniMacId,
      fromScan,
      bindAfterConnected: true
    });
  };

  const restartScan = async (input?: string[] | StartScanOptions) => {
    await stopScan();
    return startScan(input);
  };

  const reScan = async (input?: string[] | StartScanOptions) => {
    await initBluetooth();

    if (isScanning.value) {
      await stopScan();
    }

    if (deviceInfo.value.deviceId) {
      await disconnect();
    }

    clearData();
    return startScan(input);
  };

  const disconnect = async () => {
    const currentDeviceId = deviceInfo.value.deviceId;
    legacyDisconnectRecoveryToken += 1;
    // 手动断开后不能再保留"静默恢复中"标记，否则后续状态渲染会误以为
    // 仍在后台自动重连。
    legacySilentDisconnectRecoveryActive = false;
    if (legacyDisconnectRecoveryTimer) {
      clearTimeout(legacyDisconnectRecoveryTimer);
      legacyDisconnectRecoveryTimer = null;
    }
    cancelLegacyDisconnectIdleWait?.();
    cancelLegacyDisconnectIdleWait = null;
    expirePendingConnectionAttempt();
    const disconnectToken = connectionLifecycleToken;
    const result = await disconnectLegacyRing(adapter, runtime, currentDeviceId, () => connectionLifecycleToken === disconnectToken);
    if (connectionLifecycleToken === disconnectToken) resetRingRuntimeState(bridgeTarget);
    return result;
  };

  /**
   * Drop only the "communication ready" metadata, keeping the device identity
   * and cached business data intact.
   *
   * Android keeps the BLE link while the app is in the background. If the OS or
   * the ring dropped the physical link, the stale `deviceInfo` snapshot still
   * looks ready (service/characteristic fields + notifyEnabled). A full
   * `disconnect()` would clear the Pinia runtime and destroy the cached values
   * that make foreground return feel instant, so this helper invalidates just
   * enough for `restoreLastBusinessDevice()` to run a real reconnect.
   */
  const invalidateCommunicationReadyFields = () => {
    const current = deviceInfo.value as RingDeviceInfo;
    if (!current?.deviceId) return;
    // 取消在途连接/重连尝试，并清掉 30s 复用租约；保留退避计数。
    expirePendingConnectionAttempt({ resetBackoff: false });
    expectedConnectionDevice = null;
    reconnectStatus.value = 'reconnecting';
    reconnectResult.value = null;
    deviceInfo.value = {
      ...current,
      serviceId: '',
      cmdCharId: '',
      dataCharId: '',
      dataServiceId: '',
      notifyEnabled: false
    };
  };

  const ensureCommunicationReady = async () => {
    const lifecycleToken = connectionLifecycleToken;
    const currentDevice = deviceInfo.value as RingDeviceInfo;
    const protocol = resolveRingProtocol(currentDevice);
    // History sync commonly follows a successful reconnect immediately. Reopening
    // the Bluetooth adapter here can spend tens of seconds waiting even though the
    // discovered command channel and notifications are already usable. Reuse the
    // recent ready lease and let the command's normal error path recover if the OS
    // link disappeared between the two calls.
    const canProbeRecentReadyLink =
      isCommunicationReadyDevice(currentDevice) &&
      currentDevice.notifyEnabled !== false &&
      isConnected.value === true &&
      lastCommunicationReadyAt > 0 &&
      Date.now() - lastCommunicationReadyAt < COMMUNICATION_READY_REUSE_LEASE_MS;
    if (canProbeRecentReadyLink) {
      const recentAdapter = await switchAdapter(protocol);
      const physicalLinkAlive = Boolean(currentDevice.deviceId && (await recentAdapter.checkByRSSI?.(currentDevice.deviceId)));
      writeRwStoreLog('ensure-ready-recent-link-probe', {
        protocol,
        physicalLinkAlive,
        lastCommunicationAgeMs: Date.now() - lastCommunicationReadyAt,
        device: summarizeRingDeviceForStoreLog(currentDevice)
      });
      if (physicalLinkAlive) return true;
      // Store fields can outlive the OS BLE link. Do not let that stale snapshot
      // enter history/device-info commands as an apparent ready connection.
      lastCommunicationReadyAt = 0;
    }
    await initBluetooth();
    const targetAdapter = await switchAdapter(protocol);
    if (protocol === 'rw') {
      writeRwStoreLog('ensure-ready-start', {
        lifecycleToken,
        current: summarizeRingDeviceForStoreLog(currentDevice),
        ready: isCommunicationReadyDevice(currentDevice),
        notifySnapshot: hasRwNotifyDiscoverySnapshot(currentDevice),
        lastCommunicationAgeMs: lastCommunicationReadyAt ? Date.now() - lastCommunicationReadyAt : null
      });
    }
    if (!isConnectionLifecycleCurrent(lifecycleToken)) {
      if (protocol === 'rw') {
        writeRwStoreLog('ensure-ready-cancelled-before-listener', {
          lifecycleToken,
          currentToken: connectionLifecycleToken
        });
      }
      clearExpiredConnectionLifecycle();
      return false;
    }
    targetAdapter.registerConnectionStateListener();
    let readyDevice = currentDevice;
    const shouldRefreshRwDiscovery = protocol === 'rw' && !hasRwNotifyDiscoverySnapshot(currentDevice);
    let notifyServiceId = readyDevice.dataServiceId || readyDevice.serviceId;

    // The Pinia/store snapshot may retain a deviceId after the SDK runtime has
    // lost its service/characteristic discovery state. If the OS still owns the
    // physical connection, rediscover on that same link. A destructive
    // reconnect here clears the legacy data listener and can interrupt an
    // active history read.
    if (readyDevice.deviceId && (!readyDevice.serviceId || !readyDevice.cmdCharId || !readyDevice.dataCharId)) {
      const physicalLinkAlive = Boolean(await targetAdapter.checkByRSSI?.(readyDevice.deviceId));
      if (physicalLinkAlive) {
        writeRwStoreLog('ensure-ready-in-place-discovery-start', {
          protocol,
          device: summarizeRingDeviceForStoreLog(readyDevice)
        });
        try {
          const discovered = await targetAdapter.discoverServicesAndChars(readyDevice.deviceId, readyDevice.deviceName || readyDevice.name || '', readyDevice);
          if (!isConnectionLifecycleCurrent(lifecycleToken)) {
            clearExpiredConnectionLifecycle();
            return false;
          }
          readyDevice = {
            ...readyDevice,
            ...discovered
          };
          notifyServiceId = readyDevice.dataServiceId || readyDevice.serviceId;
          runtime?.onDeviceReady?.(readyDevice);
          writeRwStoreLog('ensure-ready-in-place-discovery-result', {
            protocol,
            device: summarizeRingDeviceForStoreLog(readyDevice)
          });
        } catch (error) {
          writeRwStoreLog('ensure-ready-in-place-discovery-failed', {
            protocol,
            device: summarizeRingDeviceForStoreLog(readyDevice),
            message: error instanceof Error ? error.message : String(error)
          });
        }
      }
    }

    if (
      readyDevice.deviceId &&
      readyDevice.serviceId &&
      readyDevice.cmdCharId &&
      readyDevice.dataCharId &&
      readyDevice.notifyEnabled !== false &&
      !shouldRefreshRwDiscovery &&
      isConnected.value === true &&
      Date.now() - lastCommunicationReadyAt < COMMUNICATION_READY_REUSE_LEASE_MS
    ) {
      if (protocol === 'rw') {
        writeRwStoreLog('ensure-ready-reuse-recent', {
          device: summarizeRingDeviceForStoreLog(readyDevice)
        });
      }
      return true;
    }

    if (readyDevice.deviceId && readyDevice.serviceId && readyDevice.cmdCharId && readyDevice.dataCharId && notifyServiceId) {
      try {
        if (shouldRefreshRwDiscovery) {
          if (protocol === 'rw') {
            writeRwStoreLog('ensure-ready-discover-refresh-start', {
              device: summarizeRingDeviceForStoreLog(readyDevice)
            });
          }
          const discovered = await targetAdapter.discoverServicesAndChars(readyDevice.deviceId, readyDevice.deviceName || readyDevice.name || '', readyDevice);
          if (!isConnectionLifecycleCurrent(lifecycleToken)) {
            if (protocol === 'rw') {
              writeRwStoreLog('ensure-ready-cancelled-after-discover', {
                lifecycleToken,
                currentToken: connectionLifecycleToken
              });
            }
            clearExpiredConnectionLifecycle();
            return false;
          }
          readyDevice = {
            ...readyDevice,
            ...discovered
          };
        }
        const readyDeviceId = readyDevice.deviceId;
        const primaryNotifyServiceId = readyDevice.dataServiceId || readyDevice.serviceId;
        const primaryNotifyCharacteristicId = readyDevice.dataCharId;
        if (!readyDeviceId || !primaryNotifyServiceId || !primaryNotifyCharacteristicId) {
          throw new Error('Ring BLE communication is not ready.');
        }

        targetAdapter.setupDataListener();
        await targetAdapter.enableNotify(readyDeviceId, primaryNotifyServiceId, primaryNotifyCharacteristicId);
        if (!isConnectionLifecycleCurrent(lifecycleToken)) {
          if (protocol === 'rw') {
            writeRwStoreLog('ensure-ready-cancelled-after-notify', {
              lifecycleToken,
              currentToken: connectionLifecycleToken
            });
          }
          clearExpiredConnectionLifecycle();
          return false;
        }
        runtime?.onDeviceReady?.({
          ...readyDevice,
          notifyEnabled: true,
          notifyError: ''
        });
        reconnectStatus.value = 'success';
        reconnectResult.value = true;
        lastCommunicationReadyAt = Date.now();
        if (protocol === 'rw') {
          writeRwStoreLog('ensure-ready-notify-restored', {
            device: summarizeRingDeviceForStoreLog(readyDevice)
          });
        }
        return true;
      } catch (error) {
        if (!isConnectionLifecycleCurrent(lifecycleToken)) {
          if (protocol === 'rw') {
            writeRwStoreLog('ensure-ready-cancelled-after-restore-error', {
              lifecycleToken,
              currentToken: connectionLifecycleToken,
              message: error instanceof Error ? error.message : String(error)
            });
          }
          clearExpiredConnectionLifecycle();
          return false;
        }
        if (protocol === 'rw') {
          writeRwStoreLog('ensure-ready-notify-restore-failed', {
            device: summarizeRingDeviceForStoreLog(readyDevice),
            message: error instanceof Error ? error.message : String(error)
          });
        }
        // Re-enabling an already enabled notification can fail even while the
        // physical BLE link is healthy. Verify the OS connection before doing a
        // destructive reconnect; history commands must reuse a healthy link.
        const stillConnected = Boolean(readyDevice.deviceId && notifyServiceId && (await targetAdapter.isDeviceConnected?.(readyDevice.deviceId, notifyServiceId)));
        if (stillConnected) {
          runtime?.onDeviceReady?.({
            ...readyDevice,
            notifyEnabled: true,
            notifyError: ''
          });
          reconnectStatus.value = 'success';
          reconnectResult.value = true;
          lastCommunicationReadyAt = Date.now();
          writeRwStoreLog('ensure-ready-keep-physical-connection', {
            protocol,
            device: summarizeRingDeviceForStoreLog(readyDevice),
            notifyError: error instanceof Error ? error.message : String(error)
          });
          return true;
        }
        // Fall through only after the OS confirms that the physical connection
        // is no longer available.
      }
    }

    const reconnected = await reconnect();
    let reconnectReady = false;
    if (reconnected) {
      const reconnectedDevice = deviceInfo.value as RingDeviceInfo;
      const notifyServiceIdAfterReconnect = reconnectedDevice.dataServiceId || reconnectedDevice.serviceId;
      if (reconnectedDevice.deviceId && notifyServiceIdAfterReconnect && reconnectedDevice.dataCharId) {
        const notifyRestoreStartedAt = Date.now();
        try {
          targetAdapter.setupDataListener();
          await targetAdapter.enableNotify(reconnectedDevice.deviceId, notifyServiceIdAfterReconnect, reconnectedDevice.dataCharId);
          runtime?.onDeviceReady?.({
            ...reconnectedDevice,
            notifyEnabled: true,
            notifyError: ''
          });
          reconnectReady = true;
          lastCommunicationReadyAt = Date.now();
          writeRwStoreLog('ensure-ready-reconnect-notify-restored', {
            protocol,
            elapsedMs: Date.now() - notifyRestoreStartedAt,
            device: summarizeRingDeviceForStoreLog(deviceInfo.value)
          });
        } catch (error) {
          reconnectReady = isCommunicationReadyDevice(deviceInfo.value as RingDeviceInfo);
          if (reconnectReady) lastCommunicationReadyAt = Date.now();
          writeRwStoreLog('ensure-ready-reconnect-notify-restore-failed', {
            protocol,
            readyAfterError: reconnectReady,
            elapsedMs: Date.now() - notifyRestoreStartedAt,
            device: summarizeRingDeviceForStoreLog(deviceInfo.value),
            message: error instanceof Error ? error.message : String(error)
          });
        }
      } else {
        reconnectReady = isCommunicationReadyDevice(reconnectedDevice);
        if (reconnectReady) lastCommunicationReadyAt = Date.now();
        writeRwStoreLog('ensure-ready-reconnect-notify-missing-context', {
          protocol,
          readyAfterReconnect: reconnectReady,
          device: summarizeRingDeviceForStoreLog(reconnectedDevice)
        });
      }
    }
    writeRwStoreLog('ensure-ready-reconnect-result', {
      protocol,
      success: reconnectReady,
      rawSuccess: reconnected,
      device: summarizeRingDeviceForStoreLog(deviceInfo.value)
    });
    return reconnectReady;
  };

  const cancelPendingConnection = (deviceId = '') => {
    const pendingDeviceId = deviceId || expectedConnectionDevice?.deviceId || '';
    // 取消连接尝试也要终止可能已排队的 legacy 静默恢复，避免它稍后
    // 又把用户刚放弃的连接重新拉起来。
    legacyDisconnectRecoveryToken += 1;
    clearLegacyDisconnectRecoveryWait();
    legacySilentDisconnectRecoveryActive = false;
    writeRwStoreLog('cancel-pending-connection', {
      requestedDeviceId: deviceId,
      pendingDeviceId,
      expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice),
      current: summarizeRingDeviceForStoreLog(deviceInfo.value),
      connectInFlightKey,
      elapsedMs: connectInFlightStartedAt ? Date.now() - connectInFlightStartedAt : 0
    });
    appendRingDiagnosticLog('RW CONNECT', 'connection-cancel-before-disconnect', {
      ...bleConnectionTraceContext('sdk.cancelPendingConnection'),
      deviceId: pendingDeviceId,
      connectInFlightKey,
      elapsedMs: connectInFlightStartedAt ? Date.now() - connectInFlightStartedAt : 0,
      lifecycleToken: connectionLifecycleToken,
      ready: isCommunicationReadyDevice(deviceInfo.value)
    });
    expirePendingConnectionAttempt();
    if (!pendingDeviceId || pendingDeviceId === '__cancelled_connection__') return Promise.resolve();
    return adapter.disconnect(pendingDeviceId).catch(() => undefined);
  };

  const clearDisconnectedRuntimeState = () => {
    resetRingRuntimeState(bridgeTarget);
    expectedConnectionDevice = null;
    uploadingStatus.value = 'idle';
    // 恢复失败后状态必须落到 failed，否则 UI 会一直停在重新连接中。
    reconnectStatus.value = 'failed';
    reconnectResult.value = false;
    lastCommunicationReadyAt = 0;
    clearRwUploadDisconnectRecovery();
  };

  const setExpectedReconnectTarget = (target: RingDeviceInfo) => {
    expectedConnectionDevice = {
      ...target,
      protocol: resolveRingProtocol(target)
    };
  };

  const getRwReconnectScanTimeoutMs = () => options.rwReconnectScanTimeoutMs ?? RW_RECONNECT_SCAN_TIMEOUT_MS;
  const getRwReconnectCandidateTimeoutMs = (target?: RingDeviceInfo | null) => {
    if (options.rwReconnectCandidateTimeoutMs != null) return options.rwReconnectCandidateTimeoutMs;
    if (target && resolveRingProtocol(target) === 'rw' && getRingDeviceStableIdentity(target)) {
      return RW_RECONNECT_BOUND_CANDIDATE_TIMEOUT_MS;
    }
    return RW_RECONNECT_CANDIDATE_TIMEOUT_MS;
  };

  const getFreshReconnectScanDevices = (minLastSeenAt?: number) => {
    if (!minLastSeenAt) return devices.value;
    return devices.value.filter((device) => {
      const lastSeenAt = Number(device.lastSeenAt || 0);
      return Number.isFinite(lastSeenAt) && lastSeenAt >= minLastSeenAt - 500;
    });
  };

  const findFreshReconnectScanCandidate = (target: RingDeviceInfo, minLastSeenAt?: number) => {
    const freshDevices = getFreshReconnectScanDevices(minLastSeenAt);
    const boundMac = getBoundReconnectMac(target);
    if (boundMac) {
      return findStrictBoundReconnectScanCandidate(target, freshDevices);
    }
    return findReconnectScanCandidate(target, freshDevices);
  };

  const waitForReconnectScanCandidate = async (target: RingDeviceInfo, timeoutMs = getRwReconnectCandidateTimeoutMs(target), minLastSeenAt?: number) => {
    const startedAt = Date.now();
    while (Date.now() - startedAt < timeoutMs) {
      const candidate = findFreshReconnectScanCandidate(target, minLastSeenAt);
      if (candidate) return candidate;
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    return findFreshReconnectScanCandidate(target, minLastSeenAt);
  };

  const reconnectByScanning = async (target: RingDeviceInfo) => {
    const lifecycleToken = connectionLifecycleToken;
    if (!legacySilentDisconnectRecoveryActive) {
      reconnectStatus.value = 'reconnecting';
      reconnectResult.value = null;
    }
    let scanStarted = false;

    try {
      const scanProtocol = resolveRingProtocol(target);
      const scanTimeoutMs = getRwReconnectScanTimeoutMs();
      const candidateTimeoutMs = getRwReconnectCandidateTimeoutMs(target);
      const scanStartedAt = Date.now();
      const strictBoundMac = getBoundReconnectMac(target);
      const scanDiagnosticSessionId = strictBoundMac ? `bound-scan-${Date.now()}` : undefined;
      writeRwStoreLog('reconnect-scan-start', {
        target: summarizeRingDeviceForStoreLog(target),
        targetIdentity: summarizeRingDeviceIdentityForStoreLog(target),
        strictBoundMac,
        strictScanMatch: Boolean(strictBoundMac),
        scanProtocol,
        knownDeviceCount: devices.value.length,
        scanTimeoutMs,
        candidateTimeoutMs
      });
      if (BOUND_SCAN_RAW_DIAGNOSTIC_PAUSE) {
        const diagnosticBoundMac =
          target.advertis?.macInfo || (isColonSeparatedBleMac(target.uniMacId) ? target.uniMacId : '') || target.mac || getRingDeviceStableIdentity(target);
        const diagnosticSessionId = `bound-scan-${Date.now()}`;
        const diagnosticTimeoutMs = Math.min(BOUND_SCAN_RAW_DIAGNOSTIC_TIMEOUT_MS, Math.max(3000, scanTimeoutMs));

        await stopScan().catch(() => undefined);
        scanStarted = false;
        writeRwStoreLog('reconnect-scan-diagnostic-pause-start', {
          target: summarizeRingDeviceForStoreLog(target),
          targetIdentity: summarizeRingDeviceIdentityForStoreLog(target),
          boundMac: diagnosticBoundMac,
          scanProtocol,
          sessionId: diagnosticSessionId,
          timeoutMs: diagnosticTimeoutMs
        });
        await startScanWithProtocol(scanProtocol, {
          includeUnknown: true,
          allowDuplicatesKey: true,
          preserveDevices: true,
          timeoutMs: diagnosticTimeoutMs,
          diagnosticBoundMac,
          diagnosticSessionId,
          diagnosticLogAllDevices: true
        });
        scanStarted = true;
        await new Promise((resolve) => setTimeout(resolve, diagnosticTimeoutMs));
        await stopScan().catch(() => undefined);
        scanStarted = false;
        writeRwStoreLog('reconnect-scan-diagnostic-pause-result', {
          target: summarizeRingDeviceForStoreLog(target),
          targetIdentity: summarizeRingDeviceIdentityForStoreLog(target),
          boundMac: diagnosticBoundMac,
          scanProtocol,
          sessionId: diagnosticSessionId,
          elapsedMs: Date.now() - scanStartedAt,
          scannedDeviceCount: devices.value.length,
          scannedTail: devices.value.slice(-20).map(summarizeRingDeviceForStoreLog),
          scannedIdentityTail: devices.value.slice(-20).map(summarizeRingDeviceIdentityForStoreLog)
        });
        reconnectStatus.value = 'failed';
        reconnectResult.value = false;
        return false;
      }
      let scanRound = 0;
      let candidate: RingDeviceInfo | null = null;
      while (!candidate && Date.now() - scanStartedAt < candidateTimeoutMs) {
        scanRound += 1;
        const remainingMs = Math.max(1000, candidateTimeoutMs - (Date.now() - scanStartedAt));
        const roundTimeoutMs = Math.min(scanTimeoutMs, remainingMs);
        writeRwStoreLog('reconnect-scan-round-start', {
          round: scanRound,
          target: summarizeRingDeviceForStoreLog(target),
          targetIdentity: summarizeRingDeviceIdentityForStoreLog(target),
          strictBoundMac,
          strictScanMatch: Boolean(strictBoundMac),
          timeoutMs: roundTimeoutMs,
          elapsedMs: Date.now() - scanStartedAt,
          scannedDeviceCount: devices.value.length
        });
        await startScanWithProtocol(scanProtocol, {
          includeUnknown: true,
          allowDuplicatesKey: true,
          preserveDevices: true,
          timeoutMs: roundTimeoutMs,
          diagnosticBoundMac: strictBoundMac,
          diagnosticSessionId: scanDiagnosticSessionId,
          diagnosticLogAllDevices: Boolean(strictBoundMac)
        });
        writeRwStoreLog('reconnect-scan-started', {
          round: scanRound,
          target: summarizeRingDeviceForStoreLog(target),
          strictBoundMac,
          scannedDeviceCount: devices.value.length
        });
        scanStarted = true;
        if (!isConnectionLifecycleCurrent(lifecycleToken)) {
          clearExpiredConnectionLifecycle();
          return false;
        }

        writeRwStoreLog('reconnect-candidate-wait-start', {
          round: scanRound,
          target: summarizeRingDeviceForStoreLog(target),
          strictBoundMac,
          strictScanMatch: Boolean(strictBoundMac),
          candidateTimeoutMs: roundTimeoutMs,
          scannedDeviceCount: devices.value.length,
          freshScannedDeviceCount: getFreshReconnectScanDevices(scanStartedAt).length
        });
        candidate = await waitForReconnectScanCandidate(target, roundTimeoutMs, scanStartedAt);
        writeRwStoreLog('reconnect-scan-round-result', {
          round: scanRound,
          found: Boolean(candidate?.deviceId),
          target: summarizeRingDeviceForStoreLog(target),
          candidate: summarizeRingDeviceForStoreLog(candidate),
          strictBoundMac,
          strictScanMatch: Boolean(strictBoundMac),
          elapsedMs: Date.now() - scanStartedAt,
          scannedDeviceCount: devices.value.length,
          freshScannedDeviceCount: getFreshReconnectScanDevices(scanStartedAt).length,
          scannedTail: devices.value.slice(-6).map(summarizeRingDeviceForStoreLog),
          scannedIdentityTail: devices.value.slice(-6).map(summarizeRingDeviceIdentityForStoreLog)
        });
        if (!isConnectionLifecycleCurrent(lifecycleToken)) {
          clearExpiredConnectionLifecycle();
          return false;
        }
        if (!candidate && Date.now() - scanStartedAt < candidateTimeoutMs) {
          await stopScan().catch(() => undefined);
          scanStarted = false;
          await new Promise((resolve) => setTimeout(resolve, RW_RECONNECT_SCAN_ROUND_GAP_MS));
        }
      }
      writeRwStoreLog('reconnect-scan-candidate', {
        found: Boolean(candidate?.deviceId),
        target: summarizeRingDeviceForStoreLog(target),
        targetIdentity: summarizeRingDeviceIdentityForStoreLog(target),
        candidate: summarizeRingDeviceForStoreLog(candidate),
        candidateIdentity: summarizeRingDeviceIdentityForStoreLog(candidate),
        strictBoundMac,
        strictScanMatch: Boolean(strictBoundMac),
        elapsedMs: Date.now() - scanStartedAt,
        scanRounds: scanRound,
        scannedDeviceCount: devices.value.length,
        freshScannedDeviceCount: getFreshReconnectScanDevices(scanStartedAt).length,
        scannedTail: devices.value.slice(-6).map(summarizeRingDeviceForStoreLog),
        scannedIdentityTail: devices.value.slice(-6).map(summarizeRingDeviceIdentityForStoreLog)
      });
      if (!isConnectionLifecycleCurrent(lifecycleToken)) {
        clearExpiredConnectionLifecycle();
        return false;
      }
      if (!candidate?.deviceId) {
        reconnectStatus.value = 'failed';
        reconnectResult.value = false;
        return false;
      }

      await stopScan();
      scanStarted = false;
      // 停扫描是异步的，期间可能已被"切后台断开/用户手动取消"接管。
      // 旧 token 的流程不能再往下连接。
      if (!isConnectionLifecycleCurrent(lifecycleToken)) {
        clearExpiredConnectionLifecycle();
        return false;
      }
      const protocol = resolveRingProtocol(candidate);
      const candidateStableMac = getTrustedScannedAdvertisedMac(candidate) || strictBoundMac;
      let candidateSourceDevice = buildRuntimeDeviceFromScanCandidate(candidate, target, protocol, candidateStableMac);
      if (candidateStableMac && candidate.deviceId) {
        const cacheRecord = markDeviceIdentityCacheConnected({
          mac: candidateStableMac,
          deviceId: candidate.deviceId,
          name: candidate.name || candidate.deviceName || target.name || target.deviceName,
          source: 'reconnect-scan-match'
        });
        candidateSourceDevice = applyCachedCommunicationDeviceId(candidateSourceDevice, 'reconnect-scan-candidate') as RingDeviceInfo;
        writeRwStoreLog('reconnect-device-identity-cache-preconnect-updated', {
          mac: cacheRecord?.mac,
          deviceId: cacheRecord?.deviceId,
          platform: cacheRecord?.platform,
          userId: cacheRecord?.userId,
          source: cacheRecord?.source,
          candidate: summarizeRingDeviceForStoreLog(candidateSourceDevice)
        });
      }
      expectedConnectionDevice = candidateSourceDevice;
      deviceInfo.value = candidateSourceDevice;
      writeRwStoreLog('reconnect-scan-candidate-cache-updated', {
        protocol,
        strictBoundMac,
        parsedMac: candidateStableMac,
        deviceId: candidate.deviceId,
        target: summarizeRingDeviceForStoreLog(target),
        candidate: summarizeRingDeviceForStoreLog(candidateSourceDevice),
        candidateIdentity: summarizeRingDeviceIdentityForStoreLog(candidateSourceDevice)
      });
      writeRwStoreLog('reconnect-connect-start', {
        protocol,
        strictBoundMac,
        target: summarizeRingDeviceForStoreLog(target),
        candidate: summarizeRingDeviceForStoreLog(candidateSourceDevice)
      });
      await connectDevice({
        deviceId: candidate.deviceId,
        deviceName: candidate.deviceName || candidate.name || target.deviceName || target.name || '',
        uniMacId: candidateStableMac || candidate.uniMacId || candidate.mac || target.uniMacId || target.mac || target.advertis?.macInfo,
        fromScan: true,
        bindAfterConnected: false,
        protocol,
        sourceDevice: candidateSourceDevice
      });
      if (!isConnectionLifecycleCurrent(lifecycleToken)) {
        // 连接已经建立但生命周期已过期（切后台/手动取消）：关掉这条没人认领的
        // 链路，否则戒指会保持连接，后续流程也无从管理它。
        await disconnect().catch(() => undefined);
        clearExpiredConnectionLifecycle();
        return false;
      }
      const connectedIsExpected = strictBoundMac
        ? isStrictBoundScanCandidate({ ...target, protocol }, candidateSourceDevice)
        : isSameRingDevice(
            { ...target, protocol },
            { ...candidate, ...deviceInfo.value, protocol: resolveRingProtocol({ ...candidate, ...deviceInfo.value } as RingDeviceInfo) || protocol }
          );
      if (!connectedIsExpected) {
        writeRwStoreLog('reconnect-connect-result', {
          success: false,
          reason: 'unexpected-device',
          strictBoundMac,
          target: summarizeRingDeviceForStoreLog({ ...target, protocol }),
          candidate: summarizeRingDeviceForStoreLog(candidateSourceDevice),
          deviceInfo: summarizeRingDeviceForStoreLog(deviceInfo.value)
        });
        await disconnect().catch(() => undefined);
        setExpectedReconnectTarget({ ...target, protocol });
        reconnectStatus.value = 'failed';
        reconnectResult.value = false;
        return false;
      }
      reconnectStatus.value = 'success';
      reconnectResult.value = true;
      const cacheMac = candidateStableMac || strictBoundMac || getDeviceIdentityCacheMacFromDevice(deviceInfo.value as Record<string, any>);
      const cacheDeviceId = String(deviceInfo.value.deviceId || candidate.deviceId || '').trim();
      if (cacheMac && cacheDeviceId) {
        const cacheRecord = markDeviceIdentityCacheConnected({
          mac: cacheMac,
          deviceId: cacheDeviceId,
          name: deviceInfo.value.name || deviceInfo.value.deviceName || candidate.name || candidate.deviceName || target.name || target.deviceName,
          source: 'reconnect-scan-match'
        });
        writeRwStoreLog('reconnect-device-identity-cache-updated', {
          mac: cacheRecord?.mac,
          deviceId: cacheRecord?.deviceId,
          platform: cacheRecord?.platform,
          source: cacheRecord?.source
        });
      }
      writeRwStoreLog('reconnect-connect-result', {
        success: true,
        deviceInfo: summarizeRingDeviceForStoreLog(deviceInfo.value)
      });
      return true;
    } catch (error) {
      if (!isConnectionLifecycleCurrent(lifecycleToken)) {
        clearExpiredConnectionLifecycle();
        return false;
      }
      setExpectedReconnectTarget(target);
      lastCommunicationReadyAt = 0;
      reconnectStatus.value = 'failed';
      reconnectResult.value = false;
      writeRwStoreLog('reconnect-connect-result', {
        success: false,
        target: summarizeRingDeviceForStoreLog(target),
        message: error instanceof Error ? error.message : String(error)
      });
      return false;
    } finally {
      if (scanStarted) {
        await stopScan().catch(() => undefined);
      }
    }
  };

  const runReconnect = async (targetOverride?: RingDeviceInfo) => {
    const lifecycleToken = connectionLifecycleToken;
    const currentDevice = deviceInfo.value;
    let boundDevice: RingDeviceInfo | null | undefined = targetOverride || null;
    if (!targetOverride) {
      try {
        boundDevice = await options.getBoundDevice?.();
      } catch {
        boundDevice = null;
      }
    }
    const hasBoundReconnectTarget = hasRingReconnectTargetIdentity(boundDevice);
    const currentMatchesBound = hasBoundReconnectTarget ? isSameBoundReconnectDevice(boundDevice as RingDeviceInfo, currentDevice) : false;
    const targetDevice = (
      hasBoundReconnectTarget
        ? buildReconnectTargetFromBoundDevice(boundDevice as RingDeviceInfo, currentDevice)
        : !boundDevice && currentDevice.deviceId
          ? {
              ...currentDevice,
              mac: currentDevice.mac,
              uniMacId: currentDevice.uniMacId,
              name: currentDevice.name,
              deviceName: currentDevice.deviceName || currentDevice.name,
              protocol: resolveRingProtocol(currentDevice as RingDeviceInfo)
            }
          : boundDevice
    ) as RingDeviceInfo | undefined;
    writeRwStoreLog('reconnect-start', {
      lifecycleToken,
      boundTargetLocked: hasBoundReconnectTarget,
      boundTargetMac: getBoundReconnectMac(boundDevice as RingDeviceInfo),
      currentMatchesBound,
      current: summarizeRingDeviceForStoreLog(currentDevice),
      bound: summarizeRingDeviceForStoreLog(boundDevice),
      target: summarizeRingDeviceForStoreLog(targetDevice),
      targetHasVerifiedDeviceIdCache: hasVerifiedDeviceIdentityCacheDeviceId(targetDevice)
    });
    if (!hasRingReconnectTargetIdentity(targetDevice)) {
      reconnectStatus.value = 'failed';
      reconnectResult.value = false;
      writeRwStoreLog('reconnect-no-target', {
        current: summarizeRingDeviceForStoreLog(currentDevice),
        bound: summarizeRingDeviceForStoreLog(boundDevice)
      });
      return false;
    }
    if (!isConnectionLifecycleCurrent(lifecycleToken)) {
      clearExpiredConnectionLifecycle();
      return false;
    }
    const protocol = resolveRingProtocol(targetDevice as RingDeviceInfo);
    let targetWithProtocol: RingDeviceInfo = { ...(targetDevice as RingDeviceInfo), protocol };
    const boundTargetMac = getBoundReconnectMac(targetWithProtocol);
    const hasVerifiedCachedDeviceId = hasVerifiedDeviceIdentityCacheDeviceId(targetWithProtocol);
    if (boundTargetMac && !hasVerifiedCachedDeviceId && !isFreshStrictBoundRuntimeScanDevice(targetWithProtocol, currentDevice)) {
      targetWithProtocol = buildBoundMacReconnectTarget(targetWithProtocol, boundTargetMac, protocol);
      expectedConnectionDevice = targetWithProtocol;
      deviceInfo.value = targetWithProtocol;
      lastCommunicationReadyAt = 0;
      writeRwStoreLog('reconnect-clear-stale-device-context-before-scan', {
        boundMac: boundTargetMac,
        current: summarizeRingDeviceForStoreLog(currentDevice),
        currentIdentity: summarizeRingDeviceIdentityForStoreLog(currentDevice),
        currentRawScanMac: getRawScannedAdvertisedMac(currentDevice),
        currentRuntimeScanMac: getFreshRuntimeScanMatchedMac(currentDevice),
        target: summarizeRingDeviceForStoreLog(targetWithProtocol),
        targetIdentity: summarizeRingDeviceIdentityForStoreLog(targetWithProtocol),
        hasVerifiedCachedDeviceId
      });
    }
    setExpectedReconnectTarget(targetWithProtocol);
    // A persisted bound identity may become available after the first app
    // bootstrap. Always finish adapter initialization before scanning or
    // attempting a direct reconnect; otherwise HarmonyOS/slow Android stacks
    // spend the whole scan budget in a runtime-not-ready state.
    await initBluetoothForProtocol(protocol);
    const targetAdapter = adapter;
    if (!isConnectionLifecycleCurrent(lifecycleToken)) {
      clearExpiredConnectionLifecycle();
      return false;
    }
    if (shouldReconnectByScanningFirst(targetWithProtocol)) {
      const scannedConnected = await reconnectByScanning(targetWithProtocol);
      if (!isConnectionLifecycleCurrent(lifecycleToken)) {
        if (scannedConnected) await disconnect().catch(() => undefined);
        clearExpiredConnectionLifecycle();
        return false;
      }
      if (scannedConnected) return true;
      writeRwStoreLog('reconnect-skip-direct', {
        reason: shouldSkipDirectRwReconnect(targetWithProtocol) ? 'rw-no-fresh-scan-candidate' : 'no-fresh-scan-candidate',
        targetAgeMs: getRwReconnectTargetAgeMs(targetWithProtocol),
        maxFreshAgeMs: RW_DIRECT_RECONNECT_MAX_DEVICE_AGE_MS,
        target: summarizeRingDeviceForStoreLog(targetWithProtocol)
      });
      clearDisconnectedRuntimeState();
      return false;
    }
    writeRwStoreLog('reconnect-direct-start', {
      target: summarizeRingDeviceForStoreLog({ ...targetDevice, protocol })
    });
    const directlyConnected = await autoReconnectLegacyRing(targetAdapter, runtime, { maxAttempts: 1, delayMs: 0 });
    if (!isConnectionLifecycleCurrent(lifecycleToken)) {
      if (directlyConnected) await disconnect().catch(() => undefined);
      clearExpiredConnectionLifecycle();
      return false;
    }
    if (directlyConnected && !isSameRingDevice(targetWithProtocol, deviceInfo.value)) {
      writeRwStoreLog('reconnect-direct-result', {
        success: false,
        reason: 'unexpected-device',
        target: summarizeRingDeviceForStoreLog(targetWithProtocol),
        deviceInfo: summarizeRingDeviceForStoreLog(deviceInfo.value)
      });
      await disconnect().catch(() => undefined);
      setExpectedReconnectTarget(targetWithProtocol);
      reconnectStatus.value = 'failed';
      reconnectResult.value = false;
      return false;
    }
    if (directlyConnected) lastCommunicationReadyAt = Date.now();
    if (directlyConnected && boundTargetMac) {
      markDeviceIdentityCacheConnected({
        mac: boundTargetMac,
        deviceId: deviceInfo.value.deviceId || targetWithProtocol.deviceId,
        name: deviceInfo.value.name || deviceInfo.value.deviceName || targetWithProtocol.name || targetWithProtocol.deviceName,
        source: 'connect-verified'
      });
    }
    if (!directlyConnected && hasVerifiedCachedDeviceId && boundTargetMac) {
      markDeviceIdentityCacheFailed({
        mac: boundTargetMac,
        deviceId: targetWithProtocol.deviceId,
        source: 'bound-reconnect'
      });
    }
    writeRwStoreLog('reconnect-direct-result', {
      success: directlyConnected,
      deviceInfo: summarizeRingDeviceForStoreLog(deviceInfo.value),
      targetHasVerifiedDeviceIdCache: hasVerifiedCachedDeviceId
    });
    if (directlyConnected || !targetDevice) return directlyConnected;
    return reconnectByScanning(targetWithProtocol);
  };
  const reconnect = async () => {
    // 切后台只暂停"定时器/事件驱动"的自动恢复；用户已发起且仍持有后台
    // 关键任务 token 的操作（全面测量、历史同步等）必须能继续重连，
    // 否则 token 还没释放就会先被自己的挂起逻辑判失败。
    const activeBackgroundTasks = getRingBackgroundCriticalTasks();
    // OTA 拥有链路时任何自动重连都不能插入：它会关闭 APP 连接、连到 BOOT 设备，
    // 与 OTA 自己的扫描/连接直接抢同一个物理设备。
    const otaOwnsBle = activeBackgroundTasks.includes(RING_BACKGROUND_TASK_OTA);
    if (otaOwnsBle || (runtimeRecoverySuspended && activeBackgroundTasks.length === 0)) {
      writeRwStoreLog(otaOwnsBle ? 'reconnect-ota-owned-skip' : 'reconnect-suspended-skip', {
        current: summarizeRingDeviceForStoreLog(deviceInfo.value),
        expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
      });
      return false;
    }
    if (isWechatBluetoothPrivacyScopeBlocked()) {
      reconnectStatus.value = 'failed';
      reconnectResult.value = false;
      writeRwStoreLog('reconnect-privacy-blocked-skip', {
        retryable: false,
        current: summarizeRingDeviceForStoreLog(deviceInfo.value),
        expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
      });
      return false;
    }
    if (reconnectInFlight) {
      const currentDevice = deviceInfo.value;
      writeRwStoreLog('reconnect-reuse-inflight', {
        elapsedMs: reconnectInFlightStartedAt ? Date.now() - reconnectInFlightStartedAt : 0,
        current: summarizeRingDeviceForStoreLog(currentDevice),
        expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
      });
      return reconnectInFlight;
    }

    const now = Date.now();
    if (autoReconnectRetryAfter > now) {
      writeRwStoreLog('reconnect-backoff-skip', {
        remainingMs: autoReconnectRetryAfter - now,
        failureCount: autoReconnectFailureCount,
        current: summarizeRingDeviceForStoreLog(deviceInfo.value),
        expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
      });
      return false;
    }

    reconnectInFlightStartedAt = Date.now();
    const currentReconnect = runReconnect();
    reconnectInFlight = currentReconnect;
    try {
      const connected = await currentReconnect;
      if (connected) {
        autoReconnectFailureCount = 0;
        autoReconnectRetryAfter = 0;
      } else if (isWechatBluetoothPrivacyScopeBlocked()) {
        writeRwStoreLog('reconnect-privacy-blocked-no-retry', {
          retryable: false,
          current: summarizeRingDeviceForStoreLog(deviceInfo.value),
          expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
        });
      } else {
        autoReconnectFailureCount += 1;
        const retryDelayMs = Math.min(AUTO_RECONNECT_BACKOFF_MAX_MS, AUTO_RECONNECT_BACKOFF_BASE_MS * 2 ** Math.max(0, autoReconnectFailureCount - 1));
        autoReconnectRetryAfter = Date.now() + retryDelayMs;
        writeRwStoreLog('reconnect-backoff-scheduled', {
          retryDelayMs,
          failureCount: autoReconnectFailureCount,
          current: summarizeRingDeviceForStoreLog(deviceInfo.value),
          expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
        });
      }
      return connected;
    } catch (error) {
      if (isBluetoothPrivacyError(error) || isWechatBluetoothPrivacyScopeBlocked()) {
        if (!legacySilentDisconnectRecoveryActive) {
          reconnectStatus.value = 'failed';
          reconnectResult.value = false;
        }
        writeRwStoreLog('reconnect-privacy-blocked-no-retry', {
          retryable: false,
          error: error instanceof Error ? error.message : String(error),
          current: summarizeRingDeviceForStoreLog(deviceInfo.value),
          expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
        });
        return false;
      }
      autoReconnectFailureCount += 1;
      const retryDelayMs = Math.min(AUTO_RECONNECT_BACKOFF_MAX_MS, AUTO_RECONNECT_BACKOFF_BASE_MS * 2 ** Math.max(0, autoReconnectFailureCount - 1));
      autoReconnectRetryAfter = Date.now() + retryDelayMs;
      writeRwStoreLog('reconnect-backoff-scheduled', {
        retryDelayMs,
        failureCount: autoReconnectFailureCount,
        error: error instanceof Error ? error.message : String(error),
        current: summarizeRingDeviceForStoreLog(deviceInfo.value),
        expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
      });
      throw error;
    } finally {
      if (reconnectInFlight === currentReconnect) {
        reconnectInFlight = null;
        reconnectInFlightStartedAt = 0;
      }
    }
  };
  const clearLegacyDisconnectRecoveryWait = () => {
    if (legacyDisconnectRecoveryTimer) {
      clearTimeout(legacyDisconnectRecoveryTimer);
      legacyDisconnectRecoveryTimer = null;
    }
    cancelLegacyDisconnectIdleWait?.();
    cancelLegacyDisconnectIdleWait = null;
  };
  const readLegacyBatteryAfterDisconnectRecovery = async () => {
    // Register the waiter before writing: L19 can answer within one BLE event
    // turn and a waiter created afterwards would miss the charging frame.
    const pendingBattery = adapter.waitForParsedData((parsed) => parsed.type === 'battery', 1800);
    pendingBattery.catch(() => undefined);
    await adapter.sendBatteryCommand();
    return pendingBattery;
  };
  scheduleLegacyDisconnectRecovery = (target, reason) => {
    const recoveryToken = (legacyDisconnectRecoveryToken += 1);
    let recoveryAttempt = 0;
    const maxRecoveryAttempts = 3;
    clearLegacyDisconnectRecoveryWait();

    const attemptRecovery = () => {
      if (recoveryToken !== legacyDisconnectRecoveryToken) return;
      if (runtimeRecoverySuspended) {
        legacySilentDisconnectRecoveryActive = false;
        clearLegacyDisconnectRecoveryWait();
        writeRwStoreLog('legacy-physical-disconnect-recovery-suspended', {
          recoveryAttempt,
          target: summarizeRingDeviceForStoreLog(target)
        });
        return;
      }
      if (isWechatBluetoothPrivacyScopeBlocked()) {
        legacySilentDisconnectRecoveryActive = false;
        reconnectStatus.value = 'failed';
        reconnectResult.value = false;
        clearLegacyDisconnectRecoveryWait();
        writeRwStoreLog('legacy-physical-disconnect-recovery-privacy-blocked', {
          retryable: false,
          recoveryAttempt,
          target: summarizeRingDeviceForStoreLog(target)
        });
        return;
      }
      const exclusive = getLegacyBleHistoryExclusiveSnapshot(target);
      if (exclusive.active || uploadingStatus.value === 'uploading') {
        writeRwStoreLog('legacy-physical-disconnect-recovery-wait', {
          reason: exclusive.active ? 'history-exclusive-active' : 'upload-active',
          exclusive,
          uploadingStatus: uploadingStatus.value,
          target: summarizeRingDeviceForStoreLog(target)
        });
        if (exclusive.active) {
          cancelLegacyDisconnectIdleWait = onLegacyBleCommandSessionIdle(() => {
            cancelLegacyDisconnectIdleWait?.();
            cancelLegacyDisconnectIdleWait = null;
            legacyDisconnectRecoveryTimer = setTimeout(attemptRecovery, 120);
          }, target);
          // Avoid the release/register race: the session may have ended just before registration.
          if (!getLegacyBleHistoryExclusiveSnapshot(target).active) {
            cancelLegacyDisconnectIdleWait?.();
            cancelLegacyDisconnectIdleWait = null;
            legacyDisconnectRecoveryTimer = setTimeout(attemptRecovery, 120);
          }
        } else {
          legacyDisconnectRecoveryTimer = setTimeout(attemptRecovery, 500);
        }
        return;
      }

      const backoffRemainingMs = Math.max(0, autoReconnectRetryAfter - Date.now());
      if (backoffRemainingMs > 0) {
        writeRwStoreLog('legacy-physical-disconnect-recovery-backoff-wait', {
          backoffRemainingMs,
          recoveryAttempt,
          maxRecoveryAttempts,
          target: summarizeRingDeviceForStoreLog(target)
        });
        legacyDisconnectRecoveryTimer = setTimeout(attemptRecovery, Math.max(250, backoffRemainingMs));
        return;
      }

      if (recoveryAttempt >= maxRecoveryAttempts) {
        legacySilentDisconnectRecoveryActive = false;
        reconnectStatus.value = 'failed';
        reconnectResult.value = false;
        clearLegacyDisconnectRecoveryWait();
        writeRwStoreLog('legacy-physical-disconnect-recovery-exhausted', {
          recoveryAttempt,
          maxRecoveryAttempts,
          target: summarizeRingDeviceForStoreLog(target)
        });
        return;
      }

      clearLegacyDisconnectRecoveryWait();
      recoveryAttempt += 1;
      expectedConnectionDevice = {
        ...target,
        deviceName: target.deviceName || target.name,
        protocol: resolveRingProtocol(target)
      };
      writeRwStoreLog('legacy-physical-disconnect-recovery-start', {
        originalReason: reason,
        recoveryAttempt,
        maxRecoveryAttempts,
        target: summarizeRingDeviceForStoreLog(target)
      });
      void reconnect()
        .then(async (success) => {
          if (recoveryToken !== legacyDisconnectRecoveryToken) return;
          writeRwStoreLog('legacy-physical-disconnect-recovery-result', {
            success,
            recoveryAttempt,
            maxRecoveryAttempts,
            target: summarizeRingDeviceForStoreLog(target),
            current: summarizeRingDeviceForStoreLog(deviceInfo.value),
            communicationReady: isCommunicationReadyDevice(deviceInfo.value)
          });
          if (success) {
            let batteryResult: RingParsedData | null = null;
            let batteryError = '';
            try {
              batteryResult = await readLegacyBatteryAfterDisconnectRecovery();
            } catch (error) {
              batteryError = error instanceof Error ? error.message : String(error);
            }
            if (recoveryToken !== legacyDisconnectRecoveryToken) return;
            legacySilentDisconnectRecoveryActive = false;
            reconnectStatus.value = 'success';
            reconnectResult.value = true;
            writeRwStoreLog('legacy-physical-disconnect-recovery-battery-result', {
              success: Boolean(batteryResult),
              battery: batteryResult ? summarizeParsedForStoreLog(batteryResult) : null,
              message: batteryError,
              recoveryAttempt,
              target: summarizeRingDeviceForStoreLog(target),
              current: summarizeRingDeviceForStoreLog(deviceInfo.value)
            });
            clearLegacyDisconnectRecoveryWait();
            return;
          }
          if (!legacySilentDisconnectRecoveryActive) {
            reconnectStatus.value = 'failed';
            reconnectResult.value = false;
          }
          if (!success) {
            if (isWechatBluetoothPrivacyScopeBlocked()) {
              legacySilentDisconnectRecoveryActive = false;
              clearLegacyDisconnectRecoveryWait();
              return;
            }
            const retryDelayMs = Math.max(500, autoReconnectRetryAfter - Date.now());
            legacyDisconnectRecoveryTimer = setTimeout(attemptRecovery, retryDelayMs);
          }
        })
        .catch((error) => {
          if (recoveryToken !== legacyDisconnectRecoveryToken) return;
          if (!legacySilentDisconnectRecoveryActive) {
            reconnectStatus.value = 'failed';
            reconnectResult.value = false;
          }
          writeRwStoreLog('legacy-physical-disconnect-recovery-failed', {
            target: summarizeRingDeviceForStoreLog(target),
            recoveryAttempt,
            maxRecoveryAttempts,
            message: error instanceof Error ? error.message : String(error)
          });
          if (isBluetoothPrivacyError(error) || isWechatBluetoothPrivacyScopeBlocked()) {
            legacySilentDisconnectRecoveryActive = false;
            reconnectStatus.value = 'failed';
            reconnectResult.value = false;
            clearLegacyDisconnectRecoveryWait();
            return;
          }
          const retryDelayMs = Math.max(500, autoReconnectRetryAfter - Date.now());
          legacyDisconnectRecoveryTimer = setTimeout(attemptRecovery, retryDelayMs);
        });
    };

    legacyDisconnectRecoveryTimer = setTimeout(attemptRecovery, 250);
  };
  const recoverCommunicationForDevice = async (target: RingDeviceInfo) => {
    if (!hasRingReconnectTargetIdentity(target)) return false;
    if (reconnectInFlight) {
      await reconnectInFlight.catch(() => false);
    }
    const explicitTarget: RingDeviceInfo = {
      ...target,
      deviceName: target.deviceName || target.name,
      protocol: resolveRingProtocol(target)
    };
    expectedConnectionDevice = explicitTarget;
    deviceInfo.value = explicitTarget;
    lastCommunicationReadyAt = 0;
    autoReconnectFailureCount = 0;
    autoReconnectRetryAfter = 0;
    return runReconnect(explicitTarget);
  };
  const suspendRuntimeRecovery = () => {
    if (runtimeRecoverySuspended) return;
    runtimeRecoverySuspended = true;
    legacyDisconnectRecoveryToken += 1;
    clearLegacyDisconnectRecoveryWait();
    legacySilentDisconnectRecoveryActive = false;
    rwUploadDisconnectRecoveryToken += 1;
    if (rwUploadDisconnectRecoveryTimer) {
      clearTimeout(rwUploadDisconnectRecoveryTimer);
      rwUploadDisconnectRecoveryTimer = null;
    }
    writeRwStoreLog('runtime-recovery-suspended', {
      current: summarizeRingDeviceForStoreLog(deviceInfo.value),
      expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
    });
  };
  const resumeRuntimeRecovery = () => {
    if (!runtimeRecoverySuspended) return;
    runtimeRecoverySuspended = false;
    autoReconnectFailureCount = 0;
    autoReconnectRetryAfter = 0;
    writeRwStoreLog('runtime-recovery-resumed', {
      current: summarizeRingDeviceForStoreLog(deviceInfo.value),
      expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
    });
  };
  const autoConnectLastDevice = reconnect;
  scheduleBluetoothAvailabilityRecovery = () => {
    if (runtimeRecoverySuspended) {
      writeRwStoreLog('bluetooth-available-recovery-suspended-skip', {
        current: summarizeRingDeviceForStoreLog(deviceInfo.value)
      });
      return;
    }
    if (bluetoothAvailabilityRecoveryPromise) {
      writeRwStoreLog('bluetooth-available-recovery-reuse-inflight', {
        current: summarizeRingDeviceForStoreLog(deviceInfo.value),
        expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
      });
      return;
    }

    const recoveryTask = (async () => {
      writeRwStoreLog('bluetooth-available-recovery-start', {
        current: summarizeRingDeviceForStoreLog(deviceInfo.value),
        expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice),
        reconnectBackoffRemainingMs: Math.max(0, autoReconnectRetryAfter - Date.now())
      });

      // The previous failures happened while the OS adapter was unavailable.
      // They must not keep the restored adapter behind the normal reconnect
      // backoff, otherwise users still have to leave and reopen the page.
      autoReconnectFailureCount = 0;
      autoReconnectRetryAfter = 0;
      await initBluetooth();
      if (runtimeRecoverySuspended) {
        writeRwStoreLog('bluetooth-available-recovery-aborted-suspended', {
          stage: 'after-init-bluetooth',
          current: summarizeRingDeviceForStoreLog(deviceInfo.value)
        });
        return;
      }

      const connected = await reconnect().catch((error) => {
        writeRwStoreLog('bluetooth-available-reconnect-failed', {
          error: error instanceof Error ? error.message : String(error),
          current: summarizeRingDeviceForStoreLog(deviceInfo.value),
          expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
        });
        return false;
      });
      if (connected) {
        writeRwStoreLog('bluetooth-available-recovery-result', {
          success: true,
          action: 'reconnected',
          current: summarizeRingDeviceForStoreLog(deviceInfo.value)
        });
        return;
      }

      if (isWechatBluetoothPrivacyScopeBlocked()) {
        writeRwStoreLog('bluetooth-available-recovery-result', {
          success: false,
          action: 'privacy-blocked'
        });
        return;
      }
      if (runtimeRecoverySuspended) {
        writeRwStoreLog('bluetooth-available-recovery-aborted-suspended', {
          stage: 'before-restart-scan',
          current: summarizeRingDeviceForStoreLog(deviceInfo.value)
        });
        return;
      }

      let rescanStarted = true;
      await restartScan().catch((error) => {
        rescanStarted = false;
        writeRwStoreLog('bluetooth-available-rescan-failed', {
          error: error instanceof Error ? error.message : String(error),
          current: summarizeRingDeviceForStoreLog(deviceInfo.value)
        });
      });
      writeRwStoreLog('bluetooth-available-recovery-result', {
        success: false,
        action: rescanStarted ? 'rescan-started' : 'rescan-failed',
        scanning: isScanning.value,
        current: summarizeRingDeviceForStoreLog(deviceInfo.value)
      });
    })();

    bluetoothAvailabilityRecoveryPromise = recoveryTask;
    void recoveryTask.then(
      () => {
        if (bluetoothAvailabilityRecoveryPromise === recoveryTask) {
          bluetoothAvailabilityRecoveryPromise = null;
        }
      },
      (error) => {
        writeRwStoreLog('bluetooth-available-recovery-failed', {
          error: error instanceof Error ? error.message : String(error),
          current: summarizeRingDeviceForStoreLog(deviceInfo.value),
          expected: summarizeRingDeviceForStoreLog(expectedConnectionDevice)
        });
        if (bluetoothAvailabilityRecoveryPromise === recoveryTask) {
          bluetoothAvailabilityRecoveryPromise = null;
        }
      }
    );
  };
  const registerGlobalListeners = async () => {
    const currentDevice = deviceInfo.value as RingDeviceInfo;
    const protocol = resolveRingProtocol(currentDevice);
    const targetAdapter = await switchAdapter(protocol);
    targetAdapter.registerConnectionStateListener();
  };

  const runWithReady = async <T>(task: () => Promise<T>) => {
    const currentDevice = deviceInfo.value as RingDeviceInfo;
    const shouldEnsureRwServiceReadyWithoutStableIdentity =
      resolveRingProtocol(currentDevice) === 'rw' && isConnected.value && (!hasRwNotifyDiscoverySnapshot(currentDevice) || currentDevice.notifyEnabled === false);
    if (!getRingDeviceStableIdentity(currentDevice) && !shouldEnsureRwServiceReadyWithoutStableIdentity) {
      return task();
    }
    const ready = await ensureCommunicationReady();
    if (!ready) {
      throw new Error('Ring BLE communication is not ready.');
    }
    return task();
  };

  const switchAdapterForDeviceTool = async (deviceId?: string, serviceId?: string) => {
    const matchedDevice = findKnownDevice(deviceId);
    const currentDevice = deviceInfo.value;
    const currentMatchesDevice = Boolean(deviceId) && getRingDeviceMatchIds(currentDevice).length > 0 && isSameRingDevice(currentDevice, { deviceId });
    const currentMatchesService =
      Boolean(serviceId) && [currentDevice.serviceId, currentDevice.dataServiceId].filter(Boolean).some((id) => normalizeRingUuid(id) === normalizeRingUuid(serviceId));
    const protocol = resolveRingProtocol(matchedDevice || (currentMatchesDevice || currentMatchesService ? currentDevice : currentDevice));
    return switchAdapter(protocol);
  };

  const resolvePlatformDeviceIdForDeviceTool = (deviceId?: string) => {
    if (!deviceId) return deviceId || '';

    const matchedDevice = findKnownDevice(deviceId);
    if (matchedDevice?.deviceId) return matchedDevice.deviceId;

    const currentDevice = deviceInfo.value;
    const normalizedDeviceId = normalizeRingIdentity(deviceId);
    const currentStableIds = getStableSwitchingIdentityIds(currentDevice)
      .map(normalizeRingIdentity)
      .filter((value) => value.length >= 6);
    if (
      currentDevice.deviceId &&
      normalizedDeviceId.length >= 6 &&
      currentStableIds.some((stableId) => stableId === normalizedDeviceId || stableId.endsWith(normalizedDeviceId.slice(-6)) || normalizedDeviceId.endsWith(stableId.slice(-6)))
    ) {
      return currentDevice.deviceId;
    }

    if (currentDevice.deviceId && getRingDeviceMatchIds(currentDevice).length > 0 && isSameRingDevice(currentDevice, { deviceId })) {
      return currentDevice.deviceId;
    }

    return deviceId;
  };

  const enableNotify = async (...args: Parameters<LegacyRingAdapter['enableNotify']>) => {
    const [deviceId, serviceId] = args;
    const targetAdapter = await switchAdapterForDeviceTool(deviceId, serviceId);
    return targetAdapter.enableNotify(...args);
  };

  const checkByRSSI = async (...args: Parameters<LegacyRingAdapter['checkByRSSI']>) => {
    const [deviceId] = args;
    const targetAdapter = await switchAdapterForDeviceTool(deviceId);
    return targetAdapter.checkByRSSI(resolvePlatformDeviceIdForDeviceTool(deviceId));
  };

  const isDeviceConnected = async (...args: Parameters<LegacyRingAdapter['isDeviceConnected']>) => {
    const [deviceId, serviceId] = args;
    const targetAdapter = await switchAdapterForDeviceTool(deviceId, serviceId);
    return targetAdapter.isDeviceConnected(resolvePlatformDeviceIdForDeviceTool(deviceId), serviceId);
  };

  const discoverServicesAndChars = async (...args: Parameters<LegacyRingAdapter['discoverServicesAndChars']>) => {
    const [deviceId, deviceName = '', sourceDevice] = args;
    const matchedDevice = sourceDevice || findKnownDevice(deviceId, deviceName);
    const deviceNameOrId = deviceName || matchedDevice?.deviceName || matchedDevice?.name || deviceId;
    let protocolSource: RingDeviceInfo = {
      ...matchedDevice,
      deviceId: matchedDevice?.deviceId || deviceId,
      uniMacId: matchedDevice?.uniMacId || matchedDevice?.mac || matchedDevice?.advertis?.macInfo,
      mac: matchedDevice?.mac || matchedDevice?.advertis?.macInfo,
      name: matchedDevice?.name || deviceNameOrId,
      deviceName: matchedDevice?.deviceName || deviceNameOrId,
      localName: matchedDevice?.localName || deviceNameOrId,
      displayName: matchedDevice?.displayName || deviceNameOrId,
      protocol: matchedDevice?.protocol
    };
    let protocol = resolveRingProtocol(protocolSource);
    protocolSource = applyCachedCommunicationDeviceId(protocolSource, 'discover-services-target');
    protocol = resolveRingProtocol(protocolSource);
    const startToken = connectionAttemptToken;
    const targetAdapter = await switchAdapter(protocol);
    if (startToken !== connectionAttemptToken) {
      throw new Error('Ring BLE discovery attempt was cancelled.');
    }
    const attemptToken = (connectionAttemptToken += 1);
    const platformDeviceId = protocolSource.deviceId || deviceId;
    expectedConnectionDevice = applyCachedCommunicationDeviceId({ ...protocolSource, deviceId: platformDeviceId, protocol }, 'discover-services-expected');
    const communicationDeviceId = expectedConnectionDevice.deviceId || platformDeviceId;
    const discoveredRaw = await targetAdapter.discoverServicesAndChars(communicationDeviceId, deviceNameOrId, {
      ...protocolSource,
      deviceId: communicationDeviceId,
      protocol
    });
    const discovered = applyCachedCommunicationDeviceId(discoveredRaw, 'discover-services-result');
    if (attemptToken !== connectionAttemptToken || !isExpectedRingDevice(expectedConnectionDevice, discovered)) {
      lastCommunicationReadyAt = 0;
      throw new Error('Ring BLE discovery attempt was cancelled.');
    }
    lastCommunicationReadyAt = Date.now();
    return discovered;
  };

  const syncHistory = (params?: Parameters<typeof syncLegacyHistory>[2]) => {
    return runWithReady(() => syncLegacyHistory(adapter, runtime, params));
  };

  const syncRwHistoryAlias = (name?: CompatRwHistoryDataName) => {
    return runWithReady(async () => {
      const normalizedName = name ? normalizeRwHistoryDataName(name) : undefined;
      if (adapter.protocol !== 'rw') {
        return syncLegacyHistory(adapter, runtime, {
          readAll: true
        });
      }
      return syncLegacyHistory(adapter, runtime, {
        readAll: true,
        ...(normalizedName ? { dataType: normalizedName } : {})
      });
    });
  };

  const refreshBusinessMetrics = (params?: Parameters<typeof refreshLegacyBusinessMetrics>[2]) => {
    return runWithReady(() => refreshLegacyBusinessMetrics(adapter, runtime, params));
  };

  const callRwAdapterMethod = <T extends keyof LegacyRingAdapter>(method: T, ...args: any[]) => {
    return runWithReady(async () => {
      const fn = adapter[method];
      if (typeof fn !== 'function') {
        throw new Error(`当前协议不支持 ${String(method)}`);
      }
      return (fn as (...methodArgs: any[]) => Promise<unknown>)(...args);
    });
  };

  const unbind = async () => {
    const currentDeviceId = getRingDeviceStableIdentity(deviceInfo.value);
    let targetBindIdentity = currentDeviceId;
    if (!targetBindIdentity) {
      try {
        const boundDevice = await options.getBoundDevice?.();
        targetBindIdentity = boundDevice ? getRingDeviceStableIdentity(boundDevice as RingDeviceInfo) : '';
      } catch {
        targetBindIdentity = '';
      }
    }
    expirePendingConnectionAttempt();
    const result = await unbindLegacyRing(adapter, runtime, targetBindIdentity);
    resetRingRuntimeState(bridgeTarget);
    return result;
  };

  const cleanup = async () => {
    cancelRwReadyBatteryRead();
    await cancelPendingConnection();
    await cleanupLegacyRing(adapter, runtime);
    resetRingRuntimeState(bridgeTarget);
  };

  const clearData = () => {
    clearBufferedRingData();
    receivedData.value = [];
    normalizedData.value = [];
  };

  return {
    get adapter() {
      return adapter;
    },
    devices,
    deviceInfo,
    receivedData,
    normalizedData,
    isScanning,
    isBluetoothReady,
    isConnected,
    reconnectStatus,
    reconnectResult,
    uploadingStatus,
    initBluetooth,
    startScan,
    restartScan,
    stopScan,
    connectDevice,
    cancelPendingConnection,
    handleConnectDevice,
    discoverServicesAndChars,
    enableNotify,
    disconnect,
    invalidateCommunicationReadyFields,
    suspendRuntimeRecovery,
    resumeRuntimeRecovery,
    ensureCommunicationReady,
    recoverCommunicationForDevice,
    reScan,
    reconnect,
    autoConnectLastDevice,
    registerGlobalListeners,
    syncHistory,
    refreshBusinessMetrics,
    unbind,
    cleanup,
    clearData,
    checkBluetoothState: () => adapter.checkBluetoothState(),
    checkByRSSI,
    isDeviceConnected,
    getCachedServiceId: (...args: Parameters<LegacyRingAdapter['getCachedServiceId']>) => adapter.getCachedServiceId(...args),
    sendBytes: (...args: Parameters<LegacyRingAdapter['sendBytes']>) => runWithReady(() => adapter.sendBytes(...args)),
    waitForParsedData: (...args: Parameters<LegacyRingAdapter['waitForParsedData']>) => adapter.waitForParsedData(...args),
    subscribeRawNotifications,
    sendBatteryCommand: () => runWithReady(() => adapter.sendBatteryCommand()),
    sendActiveMeasureCommand: () => runWithReady(() => adapter.sendActiveMeasureCommand()),
    sendOxyGenCommand: () => runWithReady(() => adapter.sendOxyGenCommand()),
    sendBodyTemperatureCommand: () => runWithReady(() => adapter.sendBodyTemperatureCommand()),
    sendFirmwareVersion: () => runWithReady(() => adapter.sendFirmwareVersion()),
    sendSoftwareVersion: () => runWithReady(() => adapter.sendSoftwareVersion()),
    readLocalData: (...args: Parameters<LegacyRingAdapter['readLocalData']>) => runWithReady(() => adapter.readLocalData(...args)),
    clearDataListener: () => adapter.clearDataListener(),
    readDeviceTime: () => runWithReady(() => adapter.readDeviceTime()),
    // Legacy 校时发生在连接 ready 之后，只做一次短写入。这里不能再次进入
    // ensureCommunicationReady，否则链路异常时会把历史读取阻塞约 30 秒。
    // RW 保留原有恢复流程，避免改变供应商协议的握手前置条件。
    updateDeviceTime: (...args: Parameters<LegacyRingAdapter['updateDeviceTime']>) =>
      adapter.protocol === 'rw' ? runWithReady(() => adapter.updateDeviceTime(...args)) : adapter.updateDeviceTime(...args),
    sendCollectPeriodSettingCommand: (...args: Parameters<LegacyRingAdapter['sendCollectPeriodSettingCommand']>) =>
      runWithReady(() => adapter.sendCollectPeriodSettingCommand(...args)),
    readCollectPeriodCommand: () => runWithReady(() => adapter.readCollectPeriodCommand()),
    sendResetCommand: () => runWithReady(() => adapter.sendResetCommand()),
    sendFactoryResetWithTimeCommand: () => runWithReady(() => adapter.sendFactoryResetWithTimeCommand()),
    sendDeleteAllLocalDataCommand: () => runWithReady(() => adapter.sendDeleteAllLocalDataCommand()),
    readRwHealthData: (name: CompatRwHealthDataName) => callRwAdapterMethod('readRwHealthData', normalizeRwHealthDataName(name)),
    deleteRwHealthData: (name: CompatRwHealthDataName) => callRwAdapterMethod('deleteRwHealthData', normalizeRwHealthDataName(name)),
    controlRwHealthData: (name: CompatRwHealthDataName, enabled = true) => callRwAdapterMethod('controlRwHealthData', normalizeRwHealthDataName(name), enabled),
    readRwMonitoringConfig: (name: CompatRwHealthDataName) => callRwAdapterMethod('readRwMonitoringConfig', normalizeRwHealthDataName(name) as RwMonitoringName),
    setRwMonitoringConfig: (name: CompatRwHealthDataName, config: RwHealthMonitoringConfig) =>
      callRwAdapterMethod('setRwMonitoringConfig', normalizeRwHealthDataName(name) as RwMonitoringName, config),
    setRwUserProfile: (profile: RwUserProfile) => callRwAdapterMethod('setRwUserProfile', profile),
    formatRwFileSystem: () => callRwAdapterMethod('formatRwFileSystem'),
    getTimedHeartRateJL: () => callRwAdapterMethod('getTimedHeartRateJL'),
    getTimedBloodOxygenJL: () => callRwAdapterMethod('getTimedBloodOxygenJL'),
    getTimedHRVJL: () => callRwAdapterMethod('getTimedHRVJL'),
    getTimedStressJL: () => callRwAdapterMethod('getTimedStressJL'),
    getTimedBloodSugarJL: () => callRwAdapterMethod('getTimedBloodSugarJL'),
    getTimedBloodPressureJL: () => callRwAdapterMethod('getTimedBloodPressureJL'),
    getTimedTemperatureJL: () => callRwAdapterMethod('getTimedTemperatureJL'),
    setTimedHeartRateJL: (config: RwHealthMonitoringConfig) => callRwAdapterMethod('setTimedHeartRateJL', config),
    setTimedBloodOxygenJL: (config: RwHealthMonitoringConfig) => callRwAdapterMethod('setTimedBloodOxygenJL', config),
    setTimedHRVJL: (config: RwHealthMonitoringConfig) => callRwAdapterMethod('setTimedHRVJL', config),
    setTimedStressJL: (config: RwHealthMonitoringConfig) => callRwAdapterMethod('setTimedStressJL', config),
    setTimedBloodSugarJL: (config: RwHealthMonitoringConfig) => callRwAdapterMethod('setTimedBloodSugarJL', config),
    setTimedBloodPressureJL: (config: RwHealthMonitoringConfig) => callRwAdapterMethod('setTimedBloodPressureJL', config),
    setTimedTemperatureJL: (config: RwHealthMonitoringConfig) => callRwAdapterMethod('setTimedTemperatureJL', config),
    controlHealthDataJL: (name: CompatRwHealthDataName, enabled = true) => callRwAdapterMethod('controlHealthDataJL', normalizeRwHealthDataName(name), enabled),
    syncAllHealthData: () => syncRwHistoryAlias(),
    syncHealthDataByType: (name?: CompatRwHistoryDataName) => syncRwHistoryAlias(name)
  };
};
