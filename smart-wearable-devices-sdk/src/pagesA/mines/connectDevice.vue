<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { useI18n, usePageTitle } from '@/i18n';
import { createDirectScanGate, isRetryableDirectScanError } from '@/utils/directScanGate';
import { useAppearancePage } from '@/appearance/useAppearance';
import { useDisplayPreferences } from '@/appearance/displayPreferences';
const { t } = useI18n();
usePageTitle(() => t('连接设备'));
const { isV13 } = useAppearancePage();
const {displayStyle,motionClass}=useDisplayPreferences();
import { ref, computed, watch } from 'vue';
import { onLoad, onUnload } from '@dcloudio/uni-app';
import {
  getRingBusinessDeviceKey,
  getRingBusinessPlatformDeviceId,
  getRingBusinessDeviceName,
  getRingBusinessDeviceTail,
  useRingBusinessController
} from '@/composables/useRingBusinessController';
import { getRingDeviceStableIdentity, isSameRingDevice } from '@/composables/useRingBleSdk';
import { deviceModelList, getBindInfo, getDeviceBindingStatus } from '@/common/api/device';
import { formatBleErrorMessage, showBluetoothSystemPermissionGuide } from '@/utils/bleError';
import { describeBleConnectionError, probeBleConnectionState } from '@/utils/bleConnectionDiagnostic';
import { showRingConnectionTroubleshootingPrompt } from '@/utils/ringConnectionTroubleshooting';
import {
  BLUETOOTH_PRIVACY_REQUIRED_HINT,
  isBluetoothPrivacyError,
  isWechatBluetoothPrivacyScopeBlocked
} from '@/utils/wechatBluetoothPrivacy';
import { hasBoundRingIdentity } from '@/utils/ringBinding';
import { appendRingDiagnosticLog, RW_DIAGNOSTIC_BUILD_TAG } from '@/composables/useRwForegroundMeasurement';
import type { DeviceModel } from '@/types/api/device';

const ring = useRingBusinessController();
const { isScanning, stopScan } = ring;
type ScanDeviceInfo = Record<string, any>;
const deviceModels = ref<DeviceModel[]>([]);
const searchRequested=ref(false),searchExplanation=ref(false);
function returnToDevices(){const fallback=()=>uni.redirectTo({url:'/pagesA/mines/device'});try{if(getCurrentPages().length<=1){fallback();return;}uni.navigateBack({fail:fallback});}catch{fallback();}}
const openPermissionHelp=()=>uni.navigateTo({url:'/pagesA/mines/v2Center?section=privacy'});

const popup = ref<any>(null);
const deviceId = ref('');
const deviceName = ref('');
const iosDeviceIds = ref('');
const selectedDevice = ref<ScanDeviceInfo | null>(null);
const connecting = ref(false);
const boundInfo = ref<ScanDeviceInfo | null>(null);
const boundInfoLoaded = ref(false);
const boundInfoFailed = ref(false);
const autoReconnectStatus = ref<'idle' | 'connecting' | 'success' | 'failed'>('idle');
const autoReconnectMessage = ref('');
function decodeScanQuery(value:unknown):string|null{if(value==null||value==='')return '';if(typeof value!=='string')return null;try{return decodeURIComponent(value);}catch{return null;}}
const scanTarget = ref('');
const scanTargetName = ref('');
const directScan = ref(false);
const directScanGate = createDirectScanGate();
const nativeScanRevision = ref(0);
let pageUnloaded = false;
let nativeObserverAttached = false;
let directRetryTimer: ReturnType<typeof setTimeout> | null = null;
let postConnectNavigationTimer: ReturnType<typeof setTimeout> | null = null;
const nativeScanObserver = (event: { devices?: Array<{ deviceId?: string }> }) => {
  if (pageUnloaded || (!isScanning.value && !scanStartPending)) return;
  if (directScanGate.observe((event.devices || []).map(device => device.deviceId))) nativeScanRevision.value += 1;
};
const detachNativeScanObserver = () => {
  if (!nativeObserverAttached) return;
  try { (uni.offBluetoothDeviceFound as unknown as (callback: typeof nativeScanObserver) => void)(nativeScanObserver); } catch { /* Never remove other owners' callbacks. */ }
  nativeObserverAttached = false;
};
const clearDirectRetry = () => { if (directRetryTimer) clearTimeout(directRetryTimer); directRetryTimer = null; };
const POST_BINDING_REFRESH_STORAGE_KEY = 'qkeer_post_binding_refresh_at';
let bluetoothPrivacyPromptShown = false;
let scanFailurePromptShown = false;
let scanStartPending = false;
let scanStartFailed = false;
let scanErrorPromptVisible = false;
let scanFailureFallbackTimer: ReturnType<typeof setTimeout> | null = null;

const showBluetoothPrivacyPrompt = () => {
  if (bluetoothPrivacyPromptShown) return;
  bluetoothPrivacyPromptShown = true;
  uni.showModal({
    title: t('需要隐私授权'),
    content: `${BLUETOOTH_PRIVACY_REQUIRED_HINT}。如未出现授权窗口，请重新进入小程序后再试。`,
    showCancel: false,
    confirmText: t('我知道了')
  });
};

const picker = ref<any>(null);
const columns = ref([['全部']]);
const type = ref<string[]>([]);
const selectedTypeLabel = ref('');
const tx = (...codes: number[]) => String.fromCharCode(...codes);
const copy = {
  all: tx(20840, 37096),
  searchResult: tx(25628, 32034, 32467, 26524),
  specifiedModel: tx(25351, 23450, 22411, 21495),
  connect: tx(36830, 25509),
  cancel: tx(21462, 28040),
  unknownDevice: tx(26032, 35774, 22791),
  bindNewDevice: tx(26159, 21542, 32465, 23450, 26032, 35774, 22791),
  noDeviceTip: `1. ${tx(26410, 26816, 27979, 21040, 30446, 26631, 35774, 22791, 65292, 35831, 28857, 20987, 37325, 26032, 25628, 32034, 12290)}`,
  nearTip: `2. ${tx(35831, 30830, 35748, 25106, 25351, 24050, 24320, 26426, 24182, 38752, 36817, 25163, 26426, 12290)}`
};

const FALLBACK_DEVICE_MODEL_KEYS = ['L19', 'RW', 'SY03', 'SY15', 'BH3', 'S01', 'QK'];
const normalizeModelSearchText = (value: unknown) =>
  String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[\s:_-]+/g, '');
const uniqueModelKeywords = (values: unknown[]) => Array.from(new Set(values.map(normalizeModelSearchText).filter(Boolean)));
const buildModelFilterKeywords = (filter: string) => {
  const normalizedFilter = normalizeModelSearchText(filter);
  const matchedModel = deviceModels.value.find((item) =>
    [item.modelKey, item.modelName, item.deviceVersion].some((value) => normalizeModelSearchText(value) === normalizedFilter)
  );
  const rawKeywords: unknown[] = [
    filter,
    matchedModel?.modelKey,
    matchedModel?.modelName,
    matchedModel?.deviceVersion
  ];
  const compact = uniqueModelKeywords(rawKeywords).join(' ');
  if (compact.includes('l19')) rawKeywords.push('L19', 'QKL19', 'QKeerRingL19', 'OKL19');
  if (compact.includes('rw')) rawKeywords.push('RW');
  if (compact.includes('sy03')) rawKeywords.push('SY03');
  if (compact.includes('sy15')) rawKeywords.push('SY15', 'SY15A', 'SY15-A');
  if (compact.includes('bh3')) rawKeywords.push('BH3');
  if (compact.includes('s01')) rawKeywords.push('S01');
  if (compact.includes('qk')) rawKeywords.push('QK', 'QKeer', 'QKeeRing');
  return uniqueModelKeywords(rawKeywords);
};
const buildDeviceModelSearchable = (device: ScanDeviceInfo) =>
  uniqueModelKeywords([
    device.displayName,
    device.deviceName,
    device.name,
    device.localName,
    device.productModel,
    device.productId,
    device.modelKey,
    device.protocol,
    device.sn
  ]).join(' ');
const normalizeScanTargetText = (value: unknown) =>
  String(value || '')
    .trim()
    .toLowerCase()
    .replace(/[^0-9a-z]/g, '');
const isMacLikeScanTarget = (value: unknown) => normalizeScanTargetText(value).length === 12;
const isColonSeparatedMac = (value: unknown) => /^[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}$/.test(String(value || '').trim());
const hasScanAdvertisEvidence = (device: ScanDeviceInfo) =>
  Boolean(
    device.advertisData ||
      device.advertisHex ||
      device.advertisServiceUUIDs ||
      device.advertisServiceUUIDsList ||
      device.serviceData
  );
const getScanAdvertisMacCandidates = (device: ScanDeviceInfo) => {
  if (!hasScanAdvertisEvidence(device)) return [];
  return [
    device.advertis?.macInfo,
    device.advertis?.mac,
    device.advertis?.macAddress,
    device.advertis?.deviceMac,
    device.mac,
    isColonSeparatedMac(device.uniMacId) ? device.uniMacId : ''
  ]
    .map(normalizeScanTargetText)
    .filter(Boolean);
};
const getScanTargetStableCandidates = (device: ScanDeviceInfo) =>
  [
    ...getScanAdvertisMacCandidates(device),
    getRingDeviceStableIdentity(device as any)
  ]
    .map(normalizeScanTargetText)
    .filter(Boolean);
const getScanTargetExactCandidates = (device: ScanDeviceInfo) =>
  [
    ...getScanTargetStableCandidates(device),
    device.sn
  ]
    .map(normalizeScanTargetText)
    .filter(Boolean);
type ScanTargetMatchType = 'exact' | 'l19-qr-mac-alias';
const getScanTargetMatchType = (device: ScanDeviceInfo): ScanTargetMatchType | null => {
  const target = normalizeScanTargetText(scanTarget.value);
  if (!target) return null;
  const candidates = isMacLikeScanTarget(scanTarget.value)
    ? getScanAdvertisMacCandidates(device)
    : getScanTargetExactCandidates(device);
  if (candidates.some((candidate) => candidate === target)) return 'exact';

  // 部分 L19 二维码登记的是 B0:05:F0:02:xx:xx，而设备实际广播为
  // B0:05:F0:01:xx:xx。仅在扫码直连、L19 名称且其余 5 个字节一致时兼容，
  // 避免将普通蓝牙设备或其他戒指误认为二维码目标。
  const isLegacyL19 = device.protocol === 'legacy' && buildDeviceModelSearchable(device).includes('l19');
  if (
    directScan.value &&
    isLegacyL19 &&
    isMacLikeScanTarget(scanTarget.value) &&
    candidates.some((candidate) =>
      candidate.length === 12 &&
      candidate.slice(0, 6) === target.slice(0, 6) &&
      candidate.slice(8) === target.slice(8)
    )
  ) {
    return 'l19-qr-mac-alias';
  }
  return null;
};
const isScanTargetDevice = (device: ScanDeviceInfo) => {
  return Boolean(getScanTargetMatchType(device));
};

const appendConnectPageDiagnosticLog = (event: string, details?: unknown) => {
  const detailPayload =
    details && typeof details === 'object' && !Array.isArray(details)
      ? { buildTag: RW_DIAGNOSTIC_BUILD_TAG, ...(details as Record<string, unknown>) }
      : { buildTag: RW_DIAGNOSTIC_BUILD_TAG, value: details };
  appendRingDiagnosticLog('RW PAGE', event, detailPayload);
};
const summarizeConnectPageDevice = (device: ScanDeviceInfo | null | undefined) => ({
  deviceId: device?.deviceId,
  name: device ? getRingBusinessDeviceName(device) : '',
  protocol: device?.protocol,
  uniMacId: device?.uniMacId,
  mac: device?.mac || device?.advertis?.macInfo,
  serviceId: device?.serviceId,
  cmdCharId: device?.cmdCharId,
  dataServiceId: device?.dataServiceId,
  dataCharId: device?.dataCharId,
  lastSeenAt: device?.lastSeenAt,
  rssi: device?.RSSI ?? device?.rssi
});
const getConnectPageSnapshot = () => ({
  directScan: directScan.value,
  scanTarget: scanTarget.value,
  normalizedScanTarget: normalizeScanTargetText(scanTarget.value),
  isScanning: isScanning.value,
  isConnected: ring.isConnected.value,
  isReady: ring.isReady.value,
  deviceCount: devices.value.length,
  current: summarizeConnectPageDevice(ring.deviceInfo.value as ScanDeviceInfo),
  selected: summarizeConnectPageDevice(selectedDevice.value),
  scannedTail: devices.value.slice(-6).map((item) => summarizeConnectPageDevice(item as ScanDeviceInfo))
});

const isReadyCurrentDevice = () => ring.isConnected.value && ring.isReady.value && Boolean(ring.deviceInfo.value.deviceId);
const hasBoundDevice = computed(() => boundInfoLoaded.value && hasBoundRingIdentity(boundInfo.value));
const isDirectScanMode = computed(() => boundInfoLoaded.value && directScan.value && Boolean(scanTarget.value));
const showBoundReconnect = computed(() => hasBoundDevice.value && !isDirectScanMode.value);
const showScanArea = computed(() => boundInfoLoaded.value && !hasBoundDevice.value && !isDirectScanMode.value);
// A QR code is an explicit device identity.  Do not make that exact MAC match
// depend on the general device-list filter: some platforms publish the scan
// packet before its display/model fields are fully normalized.  The regular
// list remains filtered; this fallback is used only for direct QR binding.
const getScanTargetCandidateDevices = () => {
  const eligible = (items: ScanDeviceInfo[]) => scanTarget.value
    ? items.filter(device => {
        const platformId = getRingBusinessPlatformDeviceId(device as any);
        // SDK-native evidence survives a missed page callback. OS cache polls
        // only change lastSeenAt and cannot create this evidence.
        const radioAt = Number((device as Record<string, any>).nativeRadioSeenAt);
        if (radioAt > 0) directScanGate.observe([platformId], radioAt);
        return directScanGate.isFresh(platformId, Number(device.lastSeenAt));
      }) : items;
  const visibleDevices = eligible(devices.value as ScanDeviceInfo[]);
  if (!isDirectScanMode.value || !isMacLikeScanTarget(scanTarget.value)) return visibleDevices;

  const rawScannedDevices = Array.isArray(ring.devices.value)
    ? ring.devices.value as ScanDeviceInfo[]
    : [];
  const candidateKeys = new Set<string>();
  return [...visibleDevices, ...eligible(rawScannedDevices)].filter((device, index) => {
    const key = [
      getRingDeviceStableIdentity(device as any),
      device.deviceId,
      device.uniMacId,
      device.mac,
      device.advertis?.macInfo
    ]
      .map(normalizeScanTargetText)
      .find(Boolean) || `candidate-${index}`;
    if (candidateKeys.has(key)) return false;
    candidateKeys.add(key);
    return true;
  });
};
const findScanTargetDevice = () =>
  getScanTargetCandidateDevices().find((device) => isScanTargetDevice(device as ScanDeviceInfo));
const getScanTargetCandidateSignature = () =>
  getScanTargetCandidateDevices()
    .map((device) => [
      getRingDeviceStableIdentity(device as any),
      device.deviceId,
      device.uniMacId,
      device.mac,
      device.advertis?.macInfo,
      device.lastSeenAt
    ].join(':'))
    .join('|');
const directScanStatusClass = computed(() => {
  if (autoReconnectStatus.value === 'success' || autoReconnectStatus.value === 'failed') return autoReconnectStatus.value;
  return isScanning.value || connecting.value ? 'connecting' : '';
});
const directScanTitle = computed(() => {
  if (autoReconnectStatus.value === 'failed') return '未连接到二维码设备';
  if (connecting.value) return '正在连接二维码设备';
  if (isScanning.value) return '正在查找二维码设备';
  return '搜索已结束，点击重新查找';
});
const directScanDesc = computed(() => {
  if (autoReconnectMessage.value) return autoReconnectMessage.value;
  if (autoReconnectStatus.value === 'failed') return '请靠近戒指后重新查找。';
  if (connecting.value) return '已找到目标设备，正在建立蓝牙连接并绑定。';
  if (isScanning.value) return '正在按二维码设备信息查找附近戒指，请保持戒指靠近手机。';
  return '未找到目标设备时，请靠近戒指后重新查找。';
});
const autoReconnectTitle = computed(() => {
  if (autoReconnectStatus.value === 'success') return '已连接绑定设备';
  if (autoReconnectStatus.value === 'failed') return '绑定设备连接失败';
  return '正在连接绑定设备';
});
const autoReconnectDesc = computed(() => {
  if (autoReconnectMessage.value) return autoReconnectMessage.value;
  if (autoReconnectStatus.value === 'success') return '设备已恢复连接，即将返回。';
  if (autoReconnectStatus.value === 'failed') return '未连接到已绑定设备，请靠近戒指后重试。';
  return '已检测到当前账号有绑定设备，正在自动恢复连接。';
});

const devices = computed(() => {
  const filters = type.value.filter(Boolean);
  const businessDevices = [...ring.businessDevices.value];
  const currentDevice = ring.deviceInfo.value as ScanDeviceInfo;
  if (
    !isDirectScanMode.value &&
    isReadyCurrentDevice() &&
    !businessDevices.some((device) => isSameRingDevice(device as any, currentDevice as any))
  ) {
    businessDevices.unshift(currentDevice as any);
  }
  if (filters.length === 0) return businessDevices;

  const modelKeywords = filters.flatMap((item) => buildModelFilterKeywords(String(item)));
  return businessDevices.filter((device) => {
    const searchable = buildDeviceModelSearchable(device as ScanDeviceInfo);
    return modelKeywords.some((item) => searchable.includes(item));
  });
});

const clearScanFailureFallback = () => {
  if (!scanFailureFallbackTimer) return;
  clearTimeout(scanFailureFallbackTimer);
  scanFailureFallbackTimer = null;
};

const showScanFailurePrompt = (targetMissing: boolean) => {
  if (pageUnloaded || directRetryTimer) return;
  if (scanStartPending || scanStartFailed || scanFailurePromptShown || connecting.value || isWechatBluetoothPrivacyScopeBlocked()) return;
  scanFailurePromptShown = true;
  autoReconnectStatus.value = 'failed';
  autoReconnectMessage.value = targetMissing
    ? '未找到二维码对应的戒指，请靠近戒指后重试。'
    : '未找到附近可用戒指，请确认戒指已激活并靠近手机。';
  if (targetMissing) {
    appendConnectPageDiagnosticLog('connect-page-scan-target-not-matched', {
      scanTarget: scanTarget.value,
      normalizedScanTarget: normalizeScanTargetText(scanTarget.value),
      freshScan: directScanGate.snapshot(),
      nativeObserverAttached,
      rawTargetCandidates: (ring.devices.value as ScanDeviceInfo[]).filter(isScanTargetDevice).slice(0,2).map(device => ({
        deviceId: device.deviceId,
        lastSeenAt: device.lastSeenAt,
        nativeRadioSeenAt: (device as Record<string, any>).nativeRadioSeenAt
      })),
      candidates: getScanTargetCandidateDevices().slice(-12).map((device) => summarizeConnectPageDevice(device)),
      snapshot: getConnectPageSnapshot()
    });
  }
  setTimeout(() => {
    if (pageUnloaded) return;
    void showRingConnectionTroubleshootingPrompt();
  }, 120);
};

const armScanFailureFallback = () => {
  clearScanFailureFallback();
  scanFailurePromptShown = false;
  // 底层扫描默认 20 秒停止。某些 Harmony/iOS 机型不回写 isScanning，
  // 页面在稍后独立验收结果，确保用户一定拿到排查入口。
  scanFailureFallbackTimer = setTimeout(() => {
    scanFailureFallbackTimer = null;
    if (connecting.value || isReadyCurrentDevice()) return;
    const targetMissing = Boolean(scanTarget.value) && !findScanTargetDevice();
    const noDeviceFound = devices.value.length === 0;
    if (targetMissing || noDeviceFound) showScanFailurePrompt(targetMissing);
  }, 31000);
};

const scanBusinessDevices = (options: { force?: boolean; reason?: string; preserveRetryBudget?: boolean } = {}) => {
  if (pageUnloaded) return Promise.resolve();
  if (scanStartPending) return Promise.resolve();
  if (isWechatBluetoothPrivacyScopeBlocked()) {
    autoReconnectStatus.value = 'failed';
    autoReconnectMessage.value = BLUETOOTH_PRIVACY_REQUIRED_HINT;
    showBluetoothPrivacyPrompt();
    appendConnectPageDiagnosticLog('connect-page-scan-privacy-blocked-skip', {
      reason: options.reason || 'manual',
      retryable: false,
      snapshot: getConnectPageSnapshot()
    });
    return Promise.resolve();
  }
  if (hasBoundDevice.value && !isDirectScanMode.value) {
    appendConnectPageDiagnosticLog('connect-page-scan-hidden-bound-device', {
      reason: options.reason || 'bound-device',
      snapshot: getConnectPageSnapshot()
    });
    return Promise.resolve();
  }
  if (!options.force && isReadyCurrentDevice() && !scanTarget.value) {
    appendConnectPageDiagnosticLog('connect-page-scan-skipped-ready', {
      reason: options.reason || 'ready-device',
      snapshot: getConnectPageSnapshot()
    });
    return Promise.resolve();
  }
  if (scanTarget.value) {
    clearDirectRetry();
    detachNativeScanObserver();
    directScanGate.beginRound(!options.preserveRetryBudget);
  }
  appendConnectPageDiagnosticLog('connect-page-scan', {
    freshScan: directScanGate.snapshot(),
    reason: options.reason || 'manual',
    force: options.force === true,
    snapshot: getConnectPageSnapshot()
  });
  clearScanFailureFallback();
  scanStartPending = true;
  scanStartFailed = false;
  return Promise.resolve().then(() => {
    if (pageUnloaded) return;
    // Some phones deliver the first advertisement before discovery's success
    // callback. Connection still waits for startup and SDK metadata merging.
    if (scanTarget.value && !nativeObserverAttached) {
      uni.onBluetoothDeviceFound(nativeScanObserver);
      nativeObserverAttached = true;
    }
    return ring.scanForBusinessDevices();
  }).then(() => {
    if (pageUnloaded) { void stopScan(); return; }
    scanStartPending = false;
    armScanFailureFallback();
    void tryAutoConnectScanTarget();
  }).catch((error) => {
    if (pageUnloaded) return;
    scanStartFailed = true;
    detachNativeScanObserver();
    directScanGate.stop();
    clearScanFailureFallback();
    appendConnectPageDiagnosticLog('connect-page-scan-start-failed', {
      reason: options.reason || 'manual',
      error: describeBleConnectionError(error),
      snapshot: getConnectPageSnapshot()
    });
    autoReconnectStatus.value = 'failed';
    const privacyBlocked = isBluetoothPrivacyError(error) || isWechatBluetoothPrivacyScopeBlocked();
    const details = describeBleConnectionError(error);
    const message = privacyBlocked ? BLUETOOTH_PRIVACY_REQUIRED_HINT
      : formatBleErrorMessage(error, '手机未能启动蓝牙搜索，请重试');
    autoReconnectMessage.value = message;
    if (!scanErrorPromptVisible) {
      scanErrorPromptVisible = true;
      const code = details.errCode ?? details.errno ?? details.code;
      const rawMessage = String(details.errMsg || details.message || '').slice(0, 240);
      uni.showModal({
        title: '蓝牙搜索启动失败',
        content: [message, code !== undefined ? `错误码：${code}` : '', rawMessage ? `系统返回：${rawMessage}` : ''].filter(Boolean).join('\n'),
        showCancel: false,
        confirmText: t('我知道了'),
        complete: () => { scanErrorPromptVisible = false; }
      });
    }
  }).finally(() => {
    scanStartPending = false;
  });
};
const loadBoundInfo = async () => {
  boundInfoLoaded.value=false;
  boundInfoFailed.value=false;
  try {
    const info = await getBindInfo();
    boundInfo.value = (info || null) as ScanDeviceInfo | null;
    appendConnectPageDiagnosticLog('connect-page-bound-info-loaded', {
      hasBoundDevice: hasBoundRingIdentity(info),
      boundDevice: summarizeConnectPageDevice(info as ScanDeviceInfo),
      snapshot: getConnectPageSnapshot()
    });
  } catch (error) {
    boundInfoFailed.value=true;
    boundInfo.value = null;
    appendConnectPageDiagnosticLog('connect-page-bound-info-load-failed', {
      message: formatBleErrorMessage(error, '绑定信息读取失败'),
      snapshot: getConnectPageSnapshot()
    });
  } finally {
    boundInfoLoaded.value = true;
  }
};
const retryBoundReconnect = async () => {
  if (!hasBoundDevice.value || autoReconnectStatus.value === 'connecting') return;
  autoReconnectStatus.value = 'connecting';
  autoReconnectMessage.value = '正在按绑定设备自动重连，请保持戒指靠近手机。';
  appendConnectPageDiagnosticLog('connect-page-bound-reconnect-start', {
    boundDevice: summarizeConnectPageDevice(boundInfo.value),
    snapshot: getConnectPageSnapshot()
  });
  try {
    const restored = await ring.restoreLastBusinessDevice({ refreshAfterRestore: false });
    if (restored && isReadyCurrentDevice()) {
      autoReconnectStatus.value = 'success';
      autoReconnectMessage.value = '绑定设备已恢复连接，即将返回。';
      appendConnectPageDiagnosticLog('connect-page-bound-reconnect-success', getConnectPageSnapshot());
      setTimeout(() => {
        uni.navigateBack();
      }, 800);
      return;
    }
    autoReconnectStatus.value = 'failed';
    autoReconnectMessage.value = '未找到已绑定设备，或连接握手未完成。请靠近戒指后重试。';
    void showRingConnectionTroubleshootingPrompt();
    appendConnectPageDiagnosticLog('connect-page-bound-reconnect-failed', {
      restored,
      snapshot: getConnectPageSnapshot()
    });
  } catch (error) {
    autoReconnectStatus.value = 'failed';
    autoReconnectMessage.value = formatBleErrorMessage(error, '绑定设备重连失败，请靠近戒指后重试');
    if (showBluetoothSystemPermissionGuide(error)) return;
    if (isBluetoothPrivacyError(error) || isWechatBluetoothPrivacyScopeBlocked()) {
      autoReconnectMessage.value = BLUETOOTH_PRIVACY_REQUIRED_HINT;
      showBluetoothPrivacyPrompt();
    } else {
      void showRingConnectionTroubleshootingPrompt();
    }
    appendConnectPageDiagnosticLog('connect-page-bound-reconnect-error', {
      message: autoReconnectMessage.value,
      snapshot: getConnectPageSnapshot()
    });
  }
};
const isConnectedBusinessDevice = (device: ScanDeviceInfo) =>
  ring.isConnected.value && ring.isReady.value && ring.isCurrentBusinessDevice(device as any);
const handleSearchAreaClick = () => {
  if (connecting.value) return;
  if (isScanning.value) return;
  scanBusinessDevices({ force: true, reason: 'search-area-retry' });
};
const handleResultRetryClick = async () => {
  if (connecting.value) return;
  if (isScanning.value) {
    await stopScan();
  }
  await scanBusinessDevices({ force: true, reason: 'manual-reload' });
};
const handleDirectScanRetryClick = () => {
  if (connecting.value || isScanning.value) return;
  clearDirectRetry();
  autoReconnectStatus.value = 'connecting';
  autoReconnectMessage.value = '';
  scanBusinessDevices({ force: true, reason: 'direct-scan-retry' });
};
const prepareConnectDevice = (device: ScanDeviceInfo) => {
  selectedDevice.value = device;
  deviceId.value = device.deviceId || '';
  deviceName.value = getRingBusinessDeviceName(device);
  iosDeviceIds.value = getRingDeviceStableIdentity(device as any);
};

const handleConnect = (device: ScanDeviceInfo) => {
  if (isConnectedBusinessDevice(device)) return;
  prepareConnectDevice(device);
  popup.value?.open?.();
};
const cancelConnect = (force = false) => {
  if (connecting.value && !force) return;
  popup.value?.close?.();
};
const refreshDeviceInfoAfterConnect = () => {
  appendConnectPageDiagnosticLog('connect-page-device-info-refresh-start', getConnectPageSnapshot());
  void ring
    .refreshDeviceInfoData()
    .then((result) => {
      appendConnectPageDiagnosticLog('connect-page-device-info-refresh-result', {
        result,
        snapshot: getConnectPageSnapshot()
      });
    })
    .catch((error) => {
      appendConnectPageDiagnosticLog('connect-page-device-info-refresh-failed', {
        message: formatBleErrorMessage(error, '设备信息后台读取失败'),
        snapshot: getConnectPageSnapshot()
      });
    });
};
const findLatestSelectableDevice = () => {
  if (isDirectScanMode.value && isMacLikeScanTarget(scanTarget.value)) {
    return findScanTargetDevice() || null;
  }

  const selected = selectedDevice.value;
  const identityHint = {
    deviceId: deviceId.value,
    uniMacId: iosDeviceIds.value,
    mac: iosDeviceIds.value,
    advertis: {
      macInfo: iosDeviceIds.value
    }
  };

  if (selected) {
    return devices.value.find((item) => isSameRingDevice(item as any, selected as any)) || selected;
  }

  return devices.value.find((item) => isSameRingDevice(item as any, identityHint as any));
};
const getOwnershipProbeMac = (device: ScanDeviceInfo | null) => {
  const stableIdentity = String(getRingDeviceStableIdentity((device || {}) as any) || '').trim();
  return stableIdentity.replace(/[^0-9a-fA-F]/g, '').length >= 6 ? stableIdentity : '';
};
const ensureRingNotBoundToOtherAccount = async (device: ScanDeviceInfo | null) => {
  const mac = getOwnershipProbeMac(device);
  if (!mac) return true;
  try {
    const status = await getDeviceBindingStatus(mac);
    appendConnectPageDiagnosticLog('connect-page-ownership-probe', {
      mac,
      boundByOther: status.boundByOther,
      boundToCurrentUser: status.boundToCurrentUser,
      target: summarizeConnectPageDevice(device)
    });
    if (!status.boundByOther) return true;
  } catch (error) {
    // 归属查询只是提前提示手段，失败不能阻断正常连接流程；真冲突仍由绑定接口兜底。
    appendConnectPageDiagnosticLog('connect-page-ownership-probe-failed', {
      mac,
      message: formatBleErrorMessage(error, '设备归属查询失败')
    });
    return true;
  }
  uni.hideLoading();
  uni.showModal({
    title: t('戒指已被其他账号绑定'),
    content: t('这枚戒指当前绑定在另一个账号上。请用原账号（同一手机号）登录，或先在原账号中解绑后，再在当前账号绑定。'),
    showCancel: false,
    confirmText: t('我知道了')
  });
  appendConnectPageDiagnosticLog('connect-page-blocked-bound-by-other', {
    mac,
    target: summarizeConnectPageDevice(device)
  });
  return false;
};

const confirmConnect = async () => {
  if (connecting.value || pageUnloaded) return;
  const targetDevice = findLatestSelectableDevice();
  if (scanTarget.value && (!targetDevice || !directScanGate.claim(getRingBusinessPlatformDeviceId(targetDevice as any)))) return;
  connecting.value = true;
  const attemptId = `page-connect-${Date.now()}`;
  probeBleConnectionState(details => appendConnectPageDiagnosticLog('connect-page-native-adapter-state', {
    attemptId, cachedReady: ring.isBluetoothReady.value, ...details
  }));
  try {
    appendConnectPageDiagnosticLog('connect-page-attempt', {
      attemptId, freshScan: directScanGate.snapshot(),
      target: summarizeConnectPageDevice(targetDevice as ScanDeviceInfo),
      snapshot: getConnectPageSnapshot()
    });
    if (targetDevice) {
      if (!(await ensureRingNotBoundToOtherAccount(targetDevice))) return;
      await ring.connectBusinessDevice(targetDevice as any, {
        refreshAfterConnect: false,
        allowScanIdentityFallback: !isDirectScanMode.value,
        replaceBinding: isDirectScanMode.value
      });
    } else {
      throw new Error('未找到可连接的戒指设备');
    }
    if (pageUnloaded) return;
    if (scanTarget.value) directScanGate.finish(true);
    appendConnectPageDiagnosticLog('connect-page-success', getConnectPageSnapshot());
    if (isDirectScanMode.value) {
      autoReconnectStatus.value = 'success';
      autoReconnectMessage.value = '设备已连接并绑定，即将返回。';
    }
    refreshDeviceInfoAfterConnect();
    cancelConnect(true);
    postConnectNavigationTimer = setTimeout(() => {
      if (pageUnloaded) return;
      if (isDirectScanMode.value) {
        uni.setStorageSync(POST_BINDING_REFRESH_STORAGE_KEY, Date.now());
        appendConnectPageDiagnosticLog('connect-page-post-binding-home-navigation', {
          target: '/pages/awareness/awareness',
          snapshot: getConnectPageSnapshot()
        });
        uni.switchTab({
          url: '/pages/awareness/awareness',
          fail: (error) => {
            appendConnectPageDiagnosticLog('connect-page-post-binding-home-navigation-failed', {
              error: String((error as any)?.errMsg || error || ''),
              snapshot: getConnectPageSnapshot()
            });
            uni.navigateBack();
          }
        });
        return;
      }
      uni.navigateBack();
    }, 1000);
  } catch (err) {
    if (pageUnloaded) return;
    if (scanTarget.value) directScanGate.finish(false);
    const errorMessage = formatBleErrorMessage(err, '请靠近戒指后重试');
    if (isDirectScanMode.value) {
      autoReconnectStatus.value = 'failed';
      autoReconnectMessage.value = errorMessage;
    }
    appendConnectPageDiagnosticLog('connect-page-fail', {
      attemptId,
      error: describeBleConnectionError(err),
      message: errorMessage,
      snapshot: getConnectPageSnapshot()
    });
    const retryable = isDirectScanMode.value && !isBluetoothPrivacyError(err) &&
      !isWechatBluetoothPrivacyScopeBlocked() && isRetryableDirectScanError(err) && directScanGate.canRetry();
    if (retryable) {
      clearScanFailureFallback();
      autoReconnectStatus.value = 'connecting';
      autoReconnectMessage.value = '连接未完成，正在重新搜索目标戒指…';
      appendConnectPageDiagnosticLog('connect-page-auto-retry-scheduled', { attemptId, freshScan: directScanGate.snapshot(), delayMs: 1500, error: describeBleConnectionError(err) });
      clearDirectRetry();
      directRetryTimer = setTimeout(() => {
        directRetryTimer = null;
        if (!pageUnloaded && !connecting.value) void scanBusinessDevices({ force: true, reason: 'direct-scan-auto-retry', preserveRetryBudget: true });
      }, 1500);
    } else if (!showBluetoothSystemPermissionGuide(err)) {
      clearScanFailureFallback();
      scanFailurePromptShown = true;
      const details = describeBleConnectionError(err);
      const code = details.errCode ?? details.errno ?? details.code;
      uni.showModal({
        title: '连接未完成',
        content: [errorMessage, code !== undefined ? `错误码：${code}` : ''].filter(Boolean).join('\n'),
        confirmText: t('重新搜索'),
        cancelText: '关闭',
        success: result => {
          if (!result.confirm || pageUnloaded) return;
          cancelConnect(true);
          void scanBusinessDevices({ force: true, reason: 'connection-error-research' });
        }
      });
    }
  } finally {
    connecting.value = false;
  }
};

const tryAutoConnectScanTarget = async () => {
  if(isV13.value&&!searchRequested.value) return;
  if (!scanTarget.value || pageUnloaded || scanStartPending || scanStartFailed || connecting.value) return;
  const targetDevice = findScanTargetDevice();
  if (!targetDevice) return;
  appendConnectPageDiagnosticLog('connect-page-scan-target-matched', {
    scanTarget: scanTarget.value,
    freshScan: directScanGate.snapshot(),
    matchType: getScanTargetMatchType(targetDevice as ScanDeviceInfo),
    target: summarizeConnectPageDevice(targetDevice as ScanDeviceInfo),
    snapshot: getConnectPageSnapshot()
  });
  autoReconnectStatus.value = 'connecting';
  autoReconnectMessage.value = '已找到目标设备，正在建立蓝牙连接并绑定。';
  prepareConnectDevice(targetDevice as ScanDeviceInfo);
  void confirmConnect();
};

watch(
  () => [
    devices.value.length,
    nativeScanRevision.value,
    getScanTargetCandidateSignature(),
    isScanning.value,
    connecting.value,
    boundInfoLoaded.value,
    scanTarget.value
  ],
  () => {
    void tryAutoConnectScanTarget();
  }
);

watch(
  () => isScanning.value,
  (scanning, previousScanning) => {
    if (scanning) {
      scanFailurePromptShown = false;
      return;
    }
    if (!previousScanning || connecting.value || scanFailurePromptShown) return;
    if (isWechatBluetoothPrivacyScopeBlocked()) return;

    const targetMissing = Boolean(scanTarget.value) && !findScanTargetDevice();
    const noDeviceFound = devices.value.length === 0;
    if (!targetMissing && !noDeviceFound) return;

    clearScanFailureFallback();
    showScanFailurePrompt(targetMissing);
  }
);

watch(
  () => ring.isBluetoothReady.value,
  (ready, previousReady) => {
    if(isV13.value&&!searchRequested.value) return;
    if (!ready) {
      if (boundInfoLoaded.value) {
        autoReconnectStatus.value = 'failed';
        autoReconnectMessage.value = '蓝牙未开启，开启后将自动重新连接。';
      }
      return;
    }
    if (previousReady !== false || !boundInfoLoaded.value) return;

    autoReconnectMessage.value = hasBoundDevice.value
      ? '蓝牙已恢复，正在自动重新连接绑定设备。'
      : '蓝牙已恢复，正在重新搜索附近戒指。';
    appendConnectPageDiagnosticLog('connect-page-bluetooth-available-recovery', {
      hasBoundDevice: hasBoundDevice.value,
      directScan: isDirectScanMode.value,
      snapshot: getConnectPageSnapshot()
    });
    if (hasBoundDevice.value && !isDirectScanMode.value) {
      void retryBoundReconnect();
      return;
    }
    autoReconnectStatus.value = 'connecting';
    void scanBusinessDevices({ force: true, reason: 'bluetooth-available-recovery' });
  }
);

const openPicker = () => {
  picker.value.open();
};
const confirmType = (e: any) => {
  if (e.value[0] == copy.all) {
    type.value = [];
    selectedTypeLabel.value = copy.all;
  } else {
    type.value = e.value;
    selectedTypeLabel.value = e.value[0] || copy.specifiedModel;
  }
  scanBusinessDevices({ force: true, reason: 'filter-change' });
};

const loadDeviceModelsSafely = async () => {
  try {
    const remoteModels = await deviceModelList();
    deviceModels.value = remoteModels;
    const remoteKeys = remoteModels.map((item) => item.modelKey || item.modelName).filter(Boolean);
    const mergedKeys = Array.from(new Set([...remoteKeys, ...FALLBACK_DEVICE_MODEL_KEYS]));
    columns.value = [[copy.all, ...mergedKeys]];
  } catch {
    deviceModels.value = [];
    columns.value = [[copy.all, ...FALLBACK_DEVICE_MODEL_KEYS]];
  }
};

const beginConnectionSearch=()=>{
  if(pageUnloaded||!boundInfoLoaded.value||boundInfoFailed.value||searchRequested.value) return;
  searchRequested.value=true;
  if(isDirectScanMode.value) void scanBusinessDevices({force:true,reason:'user-confirmed-direct-search'});
  else if(hasBoundDevice.value) void retryBoundReconnect();
  else void scanBusinessDevices({reason:'user-confirmed-search'});
};

onLoad(async (query = {}) => {
  const queryRecord = query as Record<string, any>;
  const target = decodeScanQuery(queryRecord.scanTarget || queryRecord.sn || '');
  const name = decodeScanQuery(queryRecord.scanName);
  const invalidQuery = target===null || name===null;
  scanTarget.value = invalidQuery?'':target;
  scanTargetName.value = invalidQuery?'':name;
  directScan.value = !invalidQuery && (queryRecord.directScan === '1' || queryRecord.directScan === 'true');
  if(invalidQuery)uni.showToast({title:'二维码信息无法识别，请重新扫码或手动搜索',icon:'none'});
  if (directScan.value && scanTarget.value) {
    autoReconnectStatus.value = 'connecting';
    autoReconnectMessage.value = '';
  }
  await loadBoundInfo();
  if(pageUnloaded) return;
  if(isV13.value){loadDeviceModelsSafely();return;}
  if (isDirectScanMode.value) {
    scanBusinessDevices({ force: true, reason: 'page-load-direct-scan-target' });
  } else if (hasBoundDevice.value) {
    void retryBoundReconnect();
  } else {
    scanBusinessDevices({ reason: scanTarget.value ? 'page-load-scan-target' : 'page-load-no-bound-device' });
  }
  loadDeviceModelsSafely();
});
onUnload(() => {
  pageUnloaded = true;
  clearDirectRetry();
  if (postConnectNavigationTimer) clearTimeout(postConnectNavigationTimer);
  directScanGate.stop();
  detachNativeScanObserver();
  clearScanFailureFallback();
  stopScan();
});
</script>

<template>
  <view class="p-30 bg-white min-h-screen" :class="[{ 'v13-page v13-subpage v13-mine-detail v13-connect': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <view v-if="isV13" class="connect-intro"><text class="connect-copy">戒指连接 · 按需权限</text><text class="connect-heading">先找到你的戒指，<br/>再由你确认连接。</text><text class="connect-copy">搜索前确认蓝牙权限。绑定、连接和同步分别反馈，不自动绑定未知设备。</text><button class="connect-primary" :aria-expanded="searchExplanation" @tap="searchExplanation=!searchExplanation">{{searchExplanation?'收起搜索说明':'查看搜索说明'}} {{searchExplanation?'⌃':'→'}}</button><text v-if="searchExplanation" class="connect-copy">保持戒指靠近手机，核对搜索结果中的名称与设备地址后再连接。搜索不到或连接失败不会删除已有历史；权限提示以手机实际返回为准。</text><button v-if="!searchRequested" class="connect-primary" :disabled="!boundInfoLoaded||boundInfoFailed" @tap="beginConnectionSearch">{{boundInfoLoaded?'开始搜索':'正在核对绑定信息…'}}</button><button class="connect-link" @tap="returnToDevices">返回设备管理</button><button class="connect-link" @tap="openPermissionHelp">权限被拒绝时 ›</button></view>
    <view v-if="isV13&&boundInfoFailed" class="connect-copy">绑定信息读取失败，尚未开始搜索。<button class="connect-link" @tap="loadBoundInfo">重新读取绑定信息</button></view>
    <view v-if="!isV13 && (!boundInfoLoaded || boundInfoFailed)" class="bound-reconnect-card r-50 p-40">
      <view class="bound-title fs-40">{{ boundInfoFailed ? '暂未读取到设备信息' : '正在读取设备信息…' }}</view>
      <view class="bound-desc fs-30 mt-20">{{ boundInfoFailed ? '请检查网络后重试，已有绑定和记录会保留。' : '读取完成后即可搜索或连接戒指。' }}</view>
      <button v-if="boundInfoFailed" class="mt-30" @tap="loadBoundInfo">重新读取</button>
      <button class="mt-20" @tap="returnToDevices">返回设备管理</button>
    </view>
    <template v-if="!isV13||searchRequested">
    <view v-if="showBoundReconnect" class="bound-reconnect-card r-50 p-40">
      <view class="bound-status-icon" :class="autoReconnectStatus"></view>
      <view class="bound-title fs-40 mt-30">{{ autoReconnectTitle }}</view>
      <view class="bound-desc fs-30 mt-20">{{ autoReconnectDesc }}</view>
      <view class="bound-device mt-30">
        <view class="bound-device-name">{{ getRingBusinessDeviceName(boundInfo || {}) || copy.unknownDevice }}</view>
        <view class="bound-device-id mt-10">{{ getRingBusinessDeviceTail(boundInfo || {}) || '-' }}</view>
      </view>
      <view v-if="autoReconnectStatus === 'failed'" class="bound-actions flex jc-center mt-40">
        <uv-button
          text="重试连接"
          shape="circle"
          :color="isV13 ? '#2459B8' : '#2E70FC'"
          :customTextStyle="{ 'font-size': '34rpx' }"
          :customStyle="{ padding: '42rpx 0', width: '220rpx' }"
          @click="retryBoundReconnect"
        ></uv-button>
      </view>
    </view>
    <view v-else-if="isDirectScanMode" class="bound-reconnect-card r-50 p-40">
      <view class="bound-status-icon" :class="directScanStatusClass"></view>
      <view class="bound-title fs-40 mt-30">{{ directScanTitle }}</view>
      <view class="bound-desc fs-30 mt-20">{{ directScanDesc }}</view>
      <view class="bound-device mt-30">
        <view class="bound-device-name">{{ scanTargetName || copy.unknownDevice }}</view>
        <view class="bound-device-id mt-10">{{ scanTarget }}</view>
      </view>
      <view v-if="!isScanning && !connecting" class="bound-actions flex jc-center mt-40">
        <uv-button
          text="重新查找"
          shape="circle"
          :color="isV13 ? '#2459B8' : '#2E70FC'"
          :customTextStyle="{ 'font-size': '34rpx' }"
          :customStyle="{ padding: '42rpx 0', width: '220rpx' }"
          @click="handleDirectScanRetryClick"
        ></uv-button>
      </view>
    </view>
    <!-- 搜索中状态 -->
    <view
      v-if="showScanArea"
      class="search-loading flex fd-c ai-center mb-50"
      :class="{ 'search-loading-clickable': !isScanning }"
      @click="handleSearchAreaClick"
    >
      <uv-image src="/static/images/mine/logo3.png" width="260rpx" height="260rpx" mode="aspectFit" observe-lazy-load></uv-image>
      <view class="loading-title-row flex ai-center jc-center">
        <view class="loading-title fs-36">{{ isScanning ? '正在搜索戒指…' : '搜索已结束，点击重新搜索' }}</view>
        <view v-if="isScanning" class="loading-title-spinner">
          <uv-loading-icon mode="circle" :color="isV13 ? '#2459B8' : '#2E70FC'" size="22"></uv-loading-icon>
        </view>
      </view>
      <view class="loading-desc t-979797 mt-10">
        {{ isScanning ? '正在查找附近可用戒指，请保持戒指靠近手机。' : '未找到目标设备时，请靠近戒指后点这里重新搜索。' }}
      </view>
      <view v-if="!isScanning" class="retry-search-button mt-24" @click.stop="handleSearchAreaClick">{{ t('重新搜索') }}</view>
    </view>

    <!-- 搜索结果区域 -->
    <view v-if="showScanArea" class="search-results">
      <!-- 结果信息区 -->
      <view class="results-info flex jc-between ai-center">
        <!-- 结果头部 -->
        <!-- <view class="results flex ai-center" @click="startScan"> -->
        <view class="results flex ai-center" :class="{ disabled: connecting }" @click="handleResultRetryClick">
          <view class="results-title fs-36 mr-20">{{ copy.searchResult }}</view>
          <view class="result-reload-icon" :class="{ spinning: isScanning }">
            <uv-image src="/static/images/mine/reload.png" width="36rpx" height="36rpx" observe-lazy-load></uv-image>
          </view>
        </view>

        <!-- 筛选/跳转项 -->
        <view @click="openPicker" class="filter flex ai-center pt-20 pb-20 pl-40 pr-40 r-50">
          <view class="filter-label fs-36 mr-20">{{ type.length > 0 ? (type.length > 1 ? copy.all : type[0]) : copy.specifiedModel }}</view>
          <uv-icon name="arrow-right" color="#010101" size="10"></uv-icon>
        </view>
      </view>

      <!-- 设备列表 -->
      <view class="device-list mt-50">
        <view
          v-for="dev in devices"
          :key="getRingBusinessDeviceKey(dev)"
          class="device-item flex jc-between ai-center mb-50 bg-white pt-20 pb-20 pl-40 pr-40 r-50"
        >
          <view class="device-info">
            <view class="device-name">{{ getRingBusinessDeviceName(dev) || copy.unknownDevice }}</view>
            <view class="device-model t-979797">{{ getRingDeviceStableIdentity(dev) || '-' }}</view>
          </view>
          <uv-button
            :text="copy.connect"
            shape="circle"
            :color="isV13 ? '#2459B8' : '#2E70FC'"
            :customTextStyle="{ 'font-size': '32rpx' }"
            :customStyle="{
              padding: '43rpx 0',
              width: '174rpx'
            }"
            :disabled="connecting"
            @click="handleConnect(dev)"
          ></uv-button>
        </view>
      </view>

      <!-- 帮助提示 -->
      <view class="help-tips mt-40 fs-32 t-979797" v-if="devices.length == 0">
        <view class="tip-item mb-30">{{ copy.noDeviceTip }}</view>
        <view class="tip-item mb-30">{{ copy.nearTip }}</view>
      </view>
    </view>

    <uv-popup v-if="showScanArea" ref="popup" round="50rpx">
      <view class="pt-50 pl-40 pr-40 pb-40">
        <!-- 图标与标题 -->
        <view class="popup-header flex fd-c ai-center mb-70">
          <uv-image src="/static/images/mine/logo3.png" width="132rpx" height="132rpx" mode="aspectFit" observe-lazy-load></uv-image>
          <view class="popup-title mt-30 fs-44">{{ copy.unknownDevice }}</view>
        </view>

        <!-- 确认文案 -->
        <view class="popup-desc fs-36 ta-c" style="color: #222222">{{ copy.bindNewDevice }}</view>
        <view class="popup-actions flex jc-center mt-50">
          <uv-button
            :text="copy.cancel"
            shape="circle"
            color="#F1F3F6"
            :customTextStyle="{ 'font-size': '36rpx', color: '#2E70FC' }"
            :customStyle="{
              padding: '52rpx 0',
              width: '210rpx'
            }"
            :disabled="connecting"
            @click="cancelConnect"
          ></uv-button>
          <view style="width: 30rpx"></view>
          <uv-button
            :text="connecting ? '连接中...' : copy.connect"
            shape="circle"
            :color="isV13 ? '#2459B8' : '#2E70FC'"
            :customTextStyle="{ 'font-size': '36rpx' }"
            :customStyle="{
              padding: '52rpx 0',
              width: '210rpx'
            }"
            :loading="connecting"
            :disabled="connecting"
            @click="confirmConnect"
          ></uv-button>
        </view>
      </view>
    </uv-popup>

    <uv-picker v-if="showScanArea" ref="picker" :columns="columns" @confirm="confirmType" confirmColor="#2e70fc"></uv-picker>
    </template>
  </view>
</template>

<style lang="scss" scoped>
.bound-reconnect-card {
  margin-top: 80rpx;
  text-align: center;
  background: #f7f9ff;
  box-shadow: 0 12rpx 30rpx rgba(46, 112, 252, 0.12);
}

.bound-status-icon {
  width: 96rpx;
  height: 96rpx;
  margin: 0 auto;
  border-radius: 50%;
  background: #dbe7ff;
  border: 10rpx solid #2e70fc;
  box-sizing: border-box;
}

.bound-status-icon.connecting,
.bound-status-icon.idle {
  border-color: #2e70fc #dbe7ff #dbe7ff #2e70fc;
  animation: bound-reconnect-spin 1s linear infinite;
}

.bound-status-icon.success {
  background: #eaf7ef;
  border-color: #35c56a;
}

.bound-status-icon.failed {
  background: #fff1f1;
  border-color: #ff5959;
}

.search-loading-clickable {
  cursor: pointer;
}

.search-loading-clickable .loading-title {
  color: #2e70fc;
}

.loading-title-row {
  min-height: 52rpx;
}

.loading-title-spinner {
  display: flex;
  align-items: center;
  justify-content: center;
  margin-left: 18rpx;
}

.retry-search-button {
  min-width: 200rpx;
  padding: 18rpx 34rpx;
  border-radius: 999rpx;
  background: #e8f0ff;
  color: #2e70fc;
  font-size: 30rpx;
  font-weight: 700;
  text-align: center;
}

.results.disabled {
  opacity: 0.55;
}

.result-reload-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 56rpx;
  height: 56rpx;
  margin: -10rpx;
  border-radius: 50%;
}

.result-reload-icon.spinning {
  animation: bound-reconnect-spin 0.9s linear infinite;
}

.results:not(.disabled) .result-reload-icon:active {
  background: #eef4ff;
}

.bound-title {
  color: #111827;
  font-weight: 600;
}

.bound-desc,
.bound-device-id {
  color: #7b8494;
  line-height: 1.6;
}

.bound-device {
  padding: 24rpx;
  border-radius: 28rpx;
  background: #ffffff;
}

.bound-device-name {
  color: #111827;
  font-size: 34rpx;
  font-weight: 600;
}

@keyframes bound-reconnect-spin {
  from {
    transform: rotate(0deg);
  }
  to {
    transform: rotate(360deg);
  }
}

.filter {
  background-color: #f1f3f6;
}
.device-item {
  box-shadow: 0 8rpx 20rpx 0 #2e70fc33;
  &:last-child {
    margin-bottom: 0;
  }
}
.tip-item {
  &:last-child {
    margin-bottom: 0;
  }
}
</style>

<style scoped>
.v13-connect{background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348;padding:36rpx 46rpx 70rpx}
.connect-intro{padding:28rpx 0}
.connect-copy{display:block;font-size:var(--v2-body-size,32rpx);line-height:1.8;color:#526b7c;margin:24rpx 0}
.connect-heading{display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;font-weight:400;margin:34rpx 0}
.connect-primary,.connect-link{font-size:var(--v2-body-size,32rpx);line-height:1.7;min-height:44px;padding:22rpx;margin:24rpx 0;color:#225b83;background:transparent;text-align:left;white-space:normal}
.connect-primary{background:#d5e7f3;border-radius:26rpx;text-align:center;color:#163348}
.connect-primary::after,.connect-link::after{border:0}
.v13-connect .bound-reconnect-card{margin-top:30rpx;background:rgba(255,255,255,.78);box-shadow:none;border-radius:32rpx}
.v13-connect .bound-title,.v13-connect .loading-title,.v13-connect .device-name{font-size:var(--v2-heading-size,36rpx);line-height:1.5;color:#163348}
.v13-connect .bound-desc,.v13-connect .loading-desc,.v13-connect .device-model,.v13-connect .help-tips{font-size:var(--v2-body-size,32rpx);line-height:1.8;color:#526b7c}
.v13-connect .device-item,.v13-connect .results-info{flex-wrap:wrap;gap:24rpx;overflow-wrap:anywhere}
.v13-connect .device-info{min-width:0;max-width:100%}
</style>

<style scoped>.v13-connect .bound-title,.v13-connect .loading-title,.v13-connect .device-name{font-weight:400}.v13-connect .bound-device-name,.v13-connect .bound-device-id{overflow-wrap:anywhere}.v13-connect .connect-primary{height:auto;white-space:normal}</style>
