<script setup lang="ts">
import { sanitizeDiagnosticDetails } from '@/utils/activityDataPolicy';
import { useI18n } from '@/i18n';
import { useAppearancePage } from '@/appearance/useAppearance';
const { t } = useI18n();
const { isV13 } = useAppearancePage();
import { ref, computed, watch } from 'vue';import { onShow, onHide, onPageScroll, onPullDownRefresh } from '@dcloudio/uni-app';
import { useRingBLE } from '@/composables/useRingBLE';
import { useRingBusinessController } from '@/composables/useRingBusinessController';
import { useUserStore } from '@/stores/user';
import { useRingStore } from '@/stores';import { getLegacyBleHistoryExclusiveSnapshot, resolveRingProtocol } from '@/sdk/ring-ble';
import { getFullUrl } from '@/utils/utils.js';
import { formatBleErrorMessage, isExpectedBleRuntimeError } from '@/utils/bleError';
import { openPermissionSettings } from '@/utils/permissionSettings';import { enqueueRwDiagnosticUpload } from '@/utils/rwDiagnosticUpload';
import { scan, getBindInfo } from '@/common/api/device';
import { clearFrontendRingBindingState, getBoundRingIdentity, hasBoundRingIdentity } from '@/utils/ringBinding';
import { hasAnyRingCommunicationReady, isRingConnectionActive, isRingConnectionConnecting } from '@/utils/ringConnectionStatus';import { clearRwDiagnosticCommandLock } from '@/utils/rwDiagnosticCommandLock';
import { useUnifiedBatteryDisplay } from '@/composables/useUnifiedBatteryDisplay';
import { isAnyDeviceSyncSessionRunning } from '@/utils/deviceSyncSession';
import { getMiniProgramVersionText } from '@/utils/miniProgramVersion';
import { showRingConnectionTroubleshootingPrompt } from '@/utils/ringConnectionTroubleshooting';
const {
  deviceInfo: ringDeviceInfo,
  isDeviceConnected,
  autoConnectLastDevice,
  disconnect,
  initBluetooth,
  ensureCommunicationReady,
  refreshHealthData,
  sendBatteryCommand,
  sendBytes,
  waitForParsedData,
  waitForRwCompatHistoryIdle
} = useRingBLE();
const userStore = useUserStore();

const MINE_DEFAULT_AVATAR = '/static/images/mine/avatar.png';
// 头像地址可能为空或失效（历史上传遗留、后端返回空），<image> 加载失败时回退默认头像，
// 否则「我的」页顶部会是一块空白（profile 页已有同类兜底）。
const mineAvatarLoadFailed = ref(false);
const mineAvatarSrc = computed(() => {
  if (mineAvatarLoadFailed.value) return MINE_DEFAULT_AVATAR;
  return getFullUrl(userStore.userInfo.avatar) || MINE_DEFAULT_AVATAR;
});
const handleMineAvatarError = () => {
  if (mineAvatarSrc.value !== MINE_DEFAULT_AVATAR) {
    mineAvatarLoadFailed.value = true;
  }
};
watch(
  () => userStore.userInfo.avatar,
  () => {
    mineAvatarLoadFailed.value = false;
  }
);
const ringStore = useRingStore();
const unifiedBattery = useUnifiedBatteryDisplay(userStore, ringStore);
const controller = useRingBusinessController();
const miniProgramVersionText = computed(getMiniProgramVersionText);
const RING_DIAGNOSTIC_LOG_STORAGE_KEY = 'qkeer:ring-diagnostic-logs';
const RING_DIAGNOSTIC_LOG_MAX_COUNT = 500;
const RW_DIAGNOSTIC_BUILD_TAG = 'rw-visible-build-tag-20260720-2048';
const MINE_DIAGNOSTIC_LOCK_OWNER = 'mine-diagnostic-lock';
let manualReconnectFailureCount = 0;
const manualReconnectBusy = ref(false);

const bindInfo = ref<any>(null);
type MineMenuItem = {
  icon?: string;
  iconText?: string;
  iconClass?: string;
  title: string;
  path: string;
};

const menuList: MineMenuItem[] = [
  {
    icon: '/static/images/mine/menu01.png',
    title: '\u8bbe\u5907\u4fe1\u606f',
    path: '/pagesA/mines/device'
  },
  {
    icon: '/static/images/mine/menu02.png',
    title: '\u529f\u80fd\u8bbe\u7f6e',
    path: '/pagesA/mines/setting'
  },
  {
    icon: '/static/images/mine/menu03.png',
    title: '\u4f7f\u7528\u6307\u5357',
    path: '/pagesA/mines/guide'
  },
  {
    icon: '/static/images/mine/menu04.png',
    title: '\u5728\u7ebf\u53cd\u9988',
    path: '/pagesA/mines/onlineFeedback?source=mine_menu'
  }
  ,
  {
    icon: '/static/images/mine/menu04.png',
    title: '隐私政策',
    path: '/pages/login/agreement?type=privacy'
  },
  {
    icon: '/static/images/mine/menu04.png',
    title: '用户协议',
    path: '/pages/login/agreement?type=user'
  }
];// const pullDownProgress// const pullDownProgress = ref(0);
const minePageNavigating = ref(false);
const releaseMinePageNavigationLock = () => {
  minePageNavigating.value = false;
};
const resetMinePageNavigationState = (reason: string) => {
  const wasNavigating = minePageNavigating.value;
  minePageNavigating.value = false;
  if (wasNavigating) {
    appendMineDiagnosticLog('mine-page-navigation-reset', { reason });
  }
};
const navigateMinePage = (path?: string) => {
  const targetPath = String(path || '').trim();
  if (!targetPath) return;
  if (minePageNavigating.value) {
    appendMineDiagnosticLog('mine-page-navigate-skip', {
      path: targetPath,
      reason: 'navigation-lock'
    });
    return;
  }
  minePageNavigating.value = true;
  const startedAt = Date.now();
  appendMineDiagnosticLog('mine-page-navigate-start', { path: targetPath });
  uni.navigateTo({
      url: targetPath,
      success: () => {
        releaseMinePageNavigationLock();
        appendMineDiagnosticLog('mine-page-navigate-success', {
          path: targetPath,
          elapsedMs: Date.now() - startedAt
        });
      },
      fail: (error) => {
        releaseMinePageNavigationLock();
        appendMineDiagnosticLog('mine-page-navigate-fail', {
          path: targetPath,
          elapsedMs: Date.now() - startedAt,
          error: String((error as any)?.errMsg || error || '')
        });
        uni.showToast({ title: t('页面加载失败，请稍后重试'), icon: 'none' });
      },
      complete: () => {
        releaseMinePageNavigationLock();
      }
  });
};
const handleMineMenuTap = (item: { path?: string }) => navigateMinePage(item?.path);
const scrollTop = ref(0);
// Delay hiding upload progress so success state remains visible briefly.
const shouldHideProgress = ref(false);
const normalizeMineBleMacKey = (value: unknown) =>
  String(value || '')
    .trim()
    .toUpperCase()
    .replace(/[^0-9A-F]/g, '');
const isMineFullColonMac = (value: unknown) => /^[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}$/.test(String(value || '').trim());
const normalizeMineFullBleMacKey = (value: unknown) => {
  const normalized = normalizeMineBleMacKey(value);
  return normalized.length === 12 ? normalized : '';
};
const getMineExplicitMac = (device: Record<string, any> | null | undefined) => {
  const candidates = [
    device?.advertis?.macInfo,
    device?.advertis?.mac,
    device?.advertis?.macAddress,
    device?.advertis?.deviceMac,
    device?.mac,
    device?.macAddress,
    device?.deviceMac,
    isMineFullColonMac(device?.uniMacId) ? device?.uniMacId : ''
  ];
  for (const candidate of candidates) {
    const mac = normalizeMineFullBleMacKey(candidate);
    if (mac) return mac;
  }
  return '';
};
const getMineBoundMacKey = () => getMineExplicitMac(bindInfo.value as Record<string, any>);
const hasMineRawCommunicationReady = () =>
  hasAnyRingCommunicationReady(ringDeviceInfo.value, userStore.deviceInfo, ringStore.deviceInfo);
const isMineReadyDeviceMatchedBoundMac = (device: Record<string, any> | null | undefined, boundMacKey: string) => {
  if (!device || !boundMacKey) return false;
  const hasScanEvidence = Boolean(
    device.advertis ||
      device.advertisData ||
      device.advertisHex ||
      device.advertisServiceUUIDs ||
      device.advertisServiceUUIDsList ||
      device.serviceData ||
      device.fromScan ||
      device.lastSeenAt
  );
  if (!hasScanEvidence) return false;
  const explicitMacKey = getMineExplicitMac(device);
  if (explicitMacKey) return explicitMacKey === boundMacKey;
  const platformMacKey = normalizeMineFullBleMacKey(device.deviceId || device.platformDeviceId);
  return Boolean(platformMacKey && platformMacKey === boundMacKey);
};
const hasMineCommunicationReady = () =>
  hasMineRawCommunicationReady() &&
  (() => {
    const boundMacKey = getMineBoundMacKey();
    if (!boundMacKey) return true;
    return [ringDeviceInfo.value, userStore.deviceInfo, ringStore.deviceInfo].some((device) =>
      isMineReadyDeviceMatchedBoundMac(device as Record<string, any>, boundMacKey)
    );
  })();
const getMineCurrentProtocol = () =>
  resolveRingProtocol((ringDeviceInfo.value || ringStore.deviceInfo || userStore.deviceInfo || {}) as any);
const summarizeMineDevice = (device: Record<string, any> | null | undefined) => ({
  deviceId: device?.deviceId,
  name: device?.deviceName || device?.name || device?.localName || device?.displayName,
  protocol: device?.protocol,
  uniMacId: device?.uniMacId,
  mac: device?.mac || device?.advertis?.macInfo,
  serviceId: device?.serviceId,
  cmdCharId: device?.cmdCharId,
  dataServiceId: device?.dataServiceId,
  dataCharId: device?.dataCharId,
  notifyEnabled: device?.notifyEnabled
});
const formatMineDiagnosticTime = (date = new Date()) => {
  const pad = (value: number, length = 2) => String(value).padStart(length, '0');
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}.${pad(date.getMilliseconds(), 3)}`;
};
const appendMineDiagnosticLog = (event: string, details?: unknown) => {
  try {
    const raw = uni.getStorageSync?.(RING_DIAGNOSTIC_LOG_STORAGE_KEY);
    // Sanitize pre-existing entries too: older builds could have persisted
    // device identifiers or sensor samples in the local diagnostic ring.
    const logs = Array.isArray(raw)
      ? raw
          .filter((item) => item && typeof item === 'object')
          .map((item) => {
            const sanitized = sanitizeDiagnosticDetails((item as Record<string, unknown>).details || {});
            return {
              ...(item as Record<string, unknown>),
              details: typeof sanitized === 'string' ? sanitized : JSON.stringify(sanitized)
            };
          })
      : [];
    const entry = {
      id: Date.now() * 1000 + Math.floor(Math.random() * 1000),
      time: formatMineDiagnosticTime(),
      source: 'RW MINE',
      event,
      details: JSON.stringify(sanitizeDiagnosticDetails(details || {}))
    };
    logs.push(entry);
    uni.setStorageSync?.(RING_DIAGNOSTIC_LOG_STORAGE_KEY, logs.slice(-RING_DIAGNOSTIC_LOG_MAX_COUNT));
    enqueueRwDiagnosticUpload(entry);
  } catch {
    // Ignore diagnostic logging failures.
  }
};
const clearMineDiagnosticLock = (reason: string) => {
  const cleared = clearRwDiagnosticCommandLock(MINE_DIAGNOSTIC_LOCK_OWNER);
  controller.resumeBusinessAutoRefresh();
  appendMineDiagnosticLog('diagnostic-lock-clear', {
    buildTag: RW_DIAGNOSTIC_BUILD_TAG,
    reason,
    owner: MINE_DIAGNOSTIC_LOCK_OWNER,
    cleared,
    autoRefreshPaused: false
  });
  return cleared;
};
const getMineConnectionSnapshot = () => ({
  buildTag: RW_DIAGNOSTIC_BUILD_TAG,
  page: 'mine',
  connected: isConnectedStatus.value,
  pageConnected: isConnectedStatus.value,
  ready: hasMineCommunicationReady(),
  storeConnected: ringStore.isConnected,
  userConnected: userStore.isConnected,
  storeReconnectStatus: ringStore.reconnectStatus,
  userReconnectStatus: userStore.reconnectStatus,
  storeReconnectResult: ringStore.reconnectResult,
  userReconnectResult: userStore.reconnectResult,
  isReconnecting: userStore.isReconnecting,
  currentDevice: summarizeMineDevice(ringDeviceInfo.value as Record<string, any>),
  storeDevice: summarizeMineDevice(ringStore.deviceInfo as Record<string, any>),
  userDevice: summarizeMineDevice(userStore.deviceInfo as Record<string, any>)
});
const isConnectedStatus = computed(() =>
  isRingConnectionActive({
    ready: hasMineCommunicationReady(),
    connected: userStore.isConnected === true || ringStore.isConnected === true,
    reconnectStatus: userStore.reconnectStatus || ringStore.reconnectStatus
  })
);
const isLoading = computed(() =>
  isRingConnectionConnecting({
    ready: hasMineCommunicationReady(),
    connected: userStore.isConnected === true || ringStore.isConnected === true,
    reconnectStatus: userStore.reconnectStatus || ringStore.reconnectStatus,
    isReconnecting: userStore.isReconnecting === true || ringStore.isReconnecting === true
  })
);
// 左侧蓝牙状态与右侧重连按钮必须使用同一份“正在连接”判定。
// 自动恢复连接和用户手动重连任一进行中时，两边都显示连接中/重连中。
const isReconnectDisplayLoading = computed(() => isLoading.value || manualReconnectBusy.value);
const mineBluetoothStatus = computed(() => {
  if (isConnectedStatus.value) {
    return {
      iconPath: '/static/images/mine/bluetooth02.png',
      text: t('已连接'),
      textColor: '#4C76F1'
    };
  }
  if (isReconnectDisplayLoading.value) {
    return {
      iconPath: '/static/images/mine/bluetooth01.png',
      text: t('连接中'),
      textColor: '#010101'
    };
  }
  return {
    iconPath: '/static/images/mine/bluetooth03.png',
    text: t('未连接'),
    textColor: '#010101'
  };
});
const getMineBatterySourceValue = (item: Record<string, any> | null | undefined) =>
  item?.metrics?.battery ?? item?.metrics?.batteryValue ?? item?.metrics?.value ?? item?.battery ?? item?.batteryValue ?? item?.value;
const isValidMineBatteryValue = (value: unknown) => {
  if (value == null || value === '') return false;
  const numeric = Number(String(value).replace('%', '').trim());
  return Number.isFinite(numeric) && numeric >= 0 && numeric <= 100;
};
const latestBattery = computed(() => {
  const sources = [userStore.normalizedData || [], userStore.receivedData || []];
  for (const source of sources) {
    if (!Array.isArray(source)) continue;
    for (let index = source.length - 1; index >= 0; index -= 1) {
      const item = source[index] as Record<string, any>;
      const type = item?.type || item?.dataType || item?.sourceType;
      if (type !== 'battery' && type !== 'firmware_version') continue;
      if (isValidMineBatteryValue(getMineBatterySourceValue(item))) return item;
    }
  }
  return null;
});
const getFirstMetricValue = (...values: any[]) => values.find((value) => value != null && value !== '');
const hasMineBatterySnapshot = () =>
  getFirstMetricValue(
    getMineBatterySourceValue(latestBattery.value as Record<string, any> | null),
    getMineBatterySourceValue(ringDeviceInfo.value as Record<string, any> | null),
    getMineBatterySourceValue(ringStore.deviceInfo as Record<string, any> | null),
    getMineBatterySourceValue(userStore.deviceInfo as Record<string, any> | null),
    userStore.healthData?.battery,
    userStore.latestMetrics?.battery
  ) != null;
const hasMineFirmwareSnapshot = () =>
  Boolean(
    userStore.healthData?.firmwareVersion ||
      userStore.healthData?.softwareVersion ||
      userStore.latestMetrics?.firmwareVersion ||
      userStore.latestMetrics?.softwareVersion
  );
const displayBatteryValue = computed(() => {
  return unifiedBattery.displayText.value || '--';
});
const getMineBatteryCacheUserId = () => {
  const userInfo = (userStore.userInfo || {}) as Record<string, any>;
  return String(userInfo.id || userInfo.user_id || userInfo.userId || userInfo.uid || (userStore as any).userId || 'anonymous');
};
const getMineBatteryCacheMac = () =>
  getBoundRingIdentity(ringDeviceInfo.value as Record<string, any> | null | undefined) ||
  getBoundRingIdentity(ringStore.deviceInfo as Record<string, any> | null | undefined) ||
  getBoundRingIdentity(userStore.deviceInfo as Record<string, any> | null | undefined) ||
  getBoundRingIdentity(bindInfo.value as Record<string, any> | null | undefined) ||
  userStore.normalMac ||
  userStore.iosMacId ||
  '';
const isMineBatteryCharging = computed(() => {
  return unifiedBattery.isCharging.value;
});
const batteryPercent = computed(() => {
  const value = unifiedBattery.rawPercent.value;
  if (value == null) return 0;
  const num = Number(value);
  if (!Number.isFinite(num)) return 0;
  return Math.min(Math.max(Math.round(num), 0), 100);
});
// Whether cached battery info can be shown.
const shouldShowBatteryInfo = computed(() => {
  // Match home: while transport is reconnecting, the previous battery packet
  // cannot confirm the current charger state. Keep the shared observation,
  // but do not present its cached "charging" label as a live device status.
  return isConnectedStatus.value;
});
const shouldShowLowBatteryHint = computed(() =>
  shouldShowBatteryInfo.value &&
  !isMineBatteryCharging.value &&
  batteryPercent.value > 0 &&
  batteryPercent.value <= 20
);
const shouldShowReconnectButton = computed(() => {
  // Show reconnect when a bound ring identity or ready connection exists.
  const info = bindInfo.value || {};
  return Boolean(hasBoundRingIdentity(info) || hasMineCommunicationReady());
});
const hasMineCachedSnapshot = () => {
  const metrics = userStore.latestMetrics || {};
  const healthData = userStore.healthData || {};
  return Boolean(
    metrics.battery != null ||
      metrics.firmwareVersion ||
      metrics.softwareVersion ||
      metrics.heartRate != null ||
      metrics.bloodOxygen != null ||
      healthData.battery != null ||
      healthData.firmwareVersion ||
      healthData.softwareVersion ||
      healthData.heartRate != null ||
      healthData.bloodOxygen != null ||
      userStore.receivedData?.some((item: any) => item?.type === 'battery' || item?.type === 'firmware_version')
  );
};

onPageScroll((e) => {
  scrollTop.value = e.scrollTop;
});
    // Read bound device info.
type MineSnapshotRefreshOptions = {
  blocking?: boolean;
  force?: boolean;
};

const executeCommandsSequentially = async (options: MineSnapshotRefreshOptions = {}) => {
  if (userStore.isSending === true) {
    return;
  }

  if (!options.force && hasMineCachedSnapshot() && hasMineBatterySnapshot()) {
    return;
  }

  userStore.updateIsSending(true);
  const refreshTask = refreshMineDeviceSnapshot(options)
    .catch((error) => {
      logMineBleIssue(error, '\u8bbe\u5907\u6570\u636e\u6682\u672a\u8fd4\u56de');
    })
    .finally(() => {
      userStore.updateIsSending(false);
    });

  if (options.blocking) {
    await refreshTask;
  }
};
// @ts-ignore
let uploadTimer: ReturnType<typeof setTimeout> | null = null;
watch(
  () => userStore.isUploading,
  (newVal) => {
    if (uploadTimer) clearTimeout(uploadTimer);

    if (userStore.uploadingStatus === 'success') {
      uploadTimer = setTimeout(() => {
        shouldHideProgress.value = true;
        uploadTimer = null;
      }, 1000);
    } else if (newVal === true || userStore.uploadingStatus === 'uploading') {
      // Show while uploading.
      shouldHideProgress.value = false;
    } else {
      // Hide immediately for other states.
      shouldHideProgress.value = true;
    }
  },
  { immediate: true }
);

const scanDevice = async () => {
  try {
    if (isLoading.value) {
      uni.showToast({
        title: '\u8fde\u63a5\u4e2d\uff0c\u8bf7\u7a0d\u540e\u518d\u8bd5',
        icon: 'none',
        duration: 2000
      });
      return;
    }

    // #ifndef APP-PLUS
    // 小程序要先申请 scope.camera；App 端没有这套授权模型，
    // 直接交给原生扫码，由系统相机权限弹窗处理（iOS/Android 一致）。
    const setting = await uni.getSetting();

    if (!setting.authSetting['scope.camera']) {
      await uni.authorize({
        scope: 'scope.camera'
      });
    }
    // #endif

    uni.scanCode({
      onlyFromCamera: true,
      scanType: ['qrCode', 'barCode'],
      success: (res) => {
        handleScanSuccess(res);
      },
      fail: (err) => {
        handleScanError(err);
      }
    });
  } catch (error) {
    const typedError = error as { errMsg?: string };
    if (/auth den(y|ied)/i.test(String(typedError.errMsg || ''))) {
      uni.showModal({
        title: '\u63d0\u793a',
        content: '\u9700\u8981\u76f8\u673a\u6743\u9650\u624d\u80fd\u4f7f\u7528\u626b\u7801\u529f\u80fd\uff0c\u8bf7\u5728\u8bbe\u7f6e\u4e2d\u5f00\u542f\u6743\u9650',
        confirmText: '\u53bb\u8bbe\u7f6e',
        success: (res) => {
          if (res.confirm) {
            openPermissionSettings();
          }
        }
      });
    } else {
      uni.showToast({
        title: '\u626b\u7801\u5931\u8d25',
        icon: 'none',
        duration: 2000
      });
    }
  }
};
const getQrConnectTarget = (scanRes: any, fallback: string) =>
  String(
    scanRes?.mac ||
      scanRes?.advertis?.macInfo ||
      scanRes?.uniMacId ||
      scanRes?.deviceId ||
      scanRes?.sn ||
      fallback ||
      ''
  ).trim();

const openDirectScanConnectPage = (target: string, targetName = '') => {
  const query = [
    'directScan=1',
    `scanTarget=${encodeURIComponent(target)}`,
    targetName ? `scanName=${encodeURIComponent(targetName)}` : ''
  ]
    .filter(Boolean)
    .join('&');
  uni.navigateTo({ url: `/pagesA/mines/connectDevice?${query}` });
};

// Handle scan success.
const handleScanSuccess = async (res: any) => {
  const result = res.result;

  uni.showLoading({ title: t('正在连接设备...') });
  try {
    const scanRes = await scan({
      sn: result
    });
    const target = getQrConnectTarget(scanRes, result);
    const targetName = scanRes?.deviceName || scanRes?.name || '';
    if (!target) {
      uni.hideLoading();
      uni.showToast({ title: t('未识别到设备信息'), icon: 'none' });
      return;
    }
    uni.hideLoading();
    openDirectScanConnectPage(target, targetName);
  } catch (error) {
    uni.hideLoading();
    uni.showToast({
      title: formatBleErrorMessage(error, '连接设备失败，请重试'),
      icon: 'none',
      duration: 2000
    });
  }
};

// Handle scan error.
const handleScanError = (err: any) => {
  const errMsg = err.errMsg || '';

  if (errMsg.includes('cancel')) {
    return;
  } else if (/auth den(y|ied)/i.test(errMsg)) {
    uni.showModal({
      title: '\u63d0\u793a',
      content: '\u76f8\u673a\u6743\u9650\u88ab\u62d2\u7edd\uff0c\u65e0\u6cd5\u4f7f\u7528\u626b\u7801\u529f\u80fd',
      confirmText: '\u53bb\u8bbe\u7f6e',
      success: (res) => {
        if (res.confirm) {
          openPermissionSettings();
        }
      }
    });
  } else {
    uni.showToast({
      title: '\u626b\u7801\u5931\u8d25\uff0c\u8bf7\u91cd\u8bd5',
      icon: 'none',
      duration: 2000
    });
  }
};
const jumpDetail = () => {
  navigateMinePage('/pagesA/mines/connectDevice');
};
function logMineBleIssue(error: unknown, fallback: string) {
  if (isExpectedBleRuntimeError(error)) return;
  const message = formatBleErrorMessage(error, fallback);
  if (!message || message === fallback) return;
}

async function refreshMineDeviceSnapshot(options: MineSnapshotRefreshOptions = {}) {
  const hasCachedSnapshot = hasMineCachedSnapshot();
  const needsDeviceInfoRefresh = !hasMineBatterySnapshot() || !hasMineFirmwareSnapshot();
  if (!options.force && hasCachedSnapshot && !needsDeviceInfoRefresh) return;
  const historyExclusive = getLegacyBleHistoryExclusiveSnapshot(ringDeviceInfo.value);
  if (historyExclusive.active) {
    appendMineDiagnosticLog('device-snapshot-skip-history-exclusive', {
      options,
      exclusive: historyExclusive,
      snapshot: getMineConnectionSnapshot()
    });
    return;
  }
  const isRwRing = getMineCurrentProtocol() === 'rw';
  const timeoutMs = isRwRing ? 5000 : 3500;

  try {
    await ensureCommunicationReady();
    await refreshHealthData({
      includeDeviceTime: false,
      includeCollectPeriod: false,
      includeDeviceInfo: needsDeviceInfoRefresh,
      includeRealtimeMetrics: false,
      includeHistorySnapshot: false,
      timeoutMs
    });
  } catch (error) {
    logMineBleIssue(error, '\u8bbe\u5907\u6570\u636e\u6682\u672a\u8fd4\u56de');
  }
}

const restoreMineDeviceSnapshot = async (options: { refreshAfterRestore?: boolean } = {}) => {
  appendMineDiagnosticLog('restore-start', {
    snapshot: getMineConnectionSnapshot()
  });
  try {
    if (hasMineRawCommunicationReady() && !hasMineCommunicationReady()) {
      appendMineDiagnosticLog('restore-ready-bound-mismatch-force-scan', {
        boundMac: getMineBoundMacKey(),
        snapshot: getMineConnectionSnapshot()
      });
      try {
        await disconnect();
      } catch (error) {
        appendMineDiagnosticLog('restore-bound-mismatch-disconnect-failed', {
          message: error instanceof Error ? error.message : String(error),
          snapshot: getMineConnectionSnapshot()
        });
      }
    }
    if (hasMineCommunicationReady()) {
      userStore.updateIsConnected(true);
      userStore.updateReconnectingStatus('2');
      const shouldRefreshAfterRestore = options.refreshAfterRestore === true;
      appendMineDiagnosticLog('restore-skip-already-ready', {
        reason: shouldRefreshAfterRestore ? 'manual-refresh-uses-existing-connection' : 'page-restore-only-read-backend',
        snapshot: getMineConnectionSnapshot()
      });
      if (shouldRefreshAfterRestore) {
        await executeCommandsSequentially({ force: true });
      }
      appendMineDiagnosticLog('restore-result', {
        restored: true,
        ready: true,
        reusedExistingConnection: true,
        snapshot: getMineConnectionSnapshot()
      });
      return true;
    }
    userStore.updateReconnectingStatus('1');
    const restored = await autoConnectLastDevice();
    if (!restored) {
      userStore.updateIsConnected(false);
      userStore.updateReconnectingStatus('0');
      appendMineDiagnosticLog('restore-result', {
        restored: false,
        ready: hasMineCommunicationReady(),
        snapshot: getMineConnectionSnapshot()
      });
      return false;
    }
    if (!hasMineCommunicationReady()) {
      userStore.updateIsConnected(false);
      userStore.updateReconnectingStatus('0');
      appendMineDiagnosticLog('restore-result', {
        restored: true,
        ready: false,
        snapshot: getMineConnectionSnapshot()
      });
      return false;
    }

    userStore.updateIsConnected(true);
    userStore.updateReconnectingStatus('2');
    const shouldRefreshAfterRestore = options.refreshAfterRestore === true;
    if (shouldRefreshAfterRestore) {
      await executeCommandsSequentially({ force: options.refreshAfterRestore === true });
    } else {
      appendMineDiagnosticLog('restore-skip-auto-refresh', {
        reason: 'page-restore-only-connect',
        snapshot: getMineConnectionSnapshot()
      });
    }
    appendMineDiagnosticLog('restore-result', {
      restored: true,
      ready: true,
      snapshot: getMineConnectionSnapshot()
    });
    return true;
  } catch (error) {
    userStore.updateIsConnected(false);
    userStore.updateReconnectingStatus('0');
    appendMineDiagnosticLog('restore-error', {
      message: formatBleErrorMessage(error, '\u8bbe\u5907\u6682\u672a\u6062\u590d'),
      snapshot: getMineConnectionSnapshot()
    });
    logMineBleIssue(error, '\u8bbe\u5907\u6682\u672a\u6062\u590d');
    return false;
  }
};

const connectAgain = async () => {
  // 页面自动恢复连接可能会让全局 isLoading 短暂保持 true。这里不能因此吞掉
  // 用户第一次点击，否则真机表现会整体晚一轮（第二次才提示、第三次才弹窗）。
  if (manualReconnectBusy.value) return;
  manualReconnectBusy.value = true;
  appendMineDiagnosticLog('manual-reconnect-start', {
    previousFailureCount: manualReconnectFailureCount,
    snapshot: getMineConnectionSnapshot()
  });
  try {
    userStore.updateIsManualReconnecting(true);
    userStore.updateReconnectingStatus('1');
    userStore.updateIsSending(false);
    await initBluetooth();
    const success = await autoConnectLastDevice();
    if (!success) {
      throw new Error('\u672a\u53d1\u73b0\u53ef\u91cd\u8fde\u8bbe\u5907\uff0c\u8bf7\u9760\u8fd1\u6212\u6307\u540e\u91cd\u8bd5');
    }
    if (!hasMineCommunicationReady()) {
      throw new Error('\u8bbe\u5907\u5df2\u8fde\u63a5\uff0c\u4f46\u901a\u4fe1\u670d\u52a1\u672a\u5c31\u7eea\uff0c\u8bf7\u91cd\u8bd5');
    }
    userStore.updateIsManualReconnecting(false);
    userStore.updateIsConnected(true);
    userStore.updateReconnectingStatus('2');
    manualReconnectFailureCount = 0;
    manualReconnectBusy.value = false;
    appendMineDiagnosticLog('manual-reconnect-skip-auto-refresh', {
      reason: 'manual-reconnect-only-connect',
      snapshot: getMineConnectionSnapshot()
    });
    appendMineDiagnosticLog('manual-reconnect-result', {
      success: true,
      snapshot: getMineConnectionSnapshot()
    });
  } catch (error) {
    manualReconnectFailureCount += 1;
    manualReconnectBusy.value = false;
    userStore.updateIsManualReconnecting(false);
    userStore.updateReconnectingStatus('0');
    userStore.updateIsSending(false);
    appendMineDiagnosticLog('manual-reconnect-error', {
      message: formatBleErrorMessage(error, '\u8bbe\u5907\u6682\u672a\u6062\u590d'),
      snapshot: getMineConnectionSnapshot()
    });
    logMineBleIssue(error, '\u91cd\u8fde\u5931\u8d25\uff0c\u8bf7\u68c0\u67e5\u8bbe\u5907\u72b6\u6001');
    if (manualReconnectFailureCount >= 2) {
      appendMineDiagnosticLog('manual-reconnect-troubleshooting-prompt', {
        failureCount: manualReconnectFailureCount,
        snapshot: getMineConnectionSnapshot()
      });
      await showRingConnectionTroubleshootingPrompt();
    } else {
      // BLE 初始化/自动连接内部可能仍留有 loading；先关闭并让出一个 UI tick，
      // 确保第一次失败提示在真机上不会被遮住。
      uni.hideLoading();
      setTimeout(() => {
        uni.showToast({
          title: formatBleErrorMessage(error, '\u91cd\u8fde\u5931\u8d25\uff0c\u8bf7\u9760\u8fd1\u6212\u6307\u540e\u91cd\u8bd5'),
          icon: 'none',
          duration: 3000
        });
      }, 80);
    }
  }
};
onShow(async () => {
  try {
    resetMinePageNavigationState('page-show');
    if (!userStore.token) {
      clearMineDiagnosticLock('mine-page-show-no-token');
      userStore.updateDeviceInfo({});
      userStore.updateReceivedData([]);
      return;
    }
    clearMineDiagnosticLock('mine-page-show');
    const deviceSyncActive =
      isAnyDeviceSyncSessionRunning(getMineBatteryCacheUserId(), getMineBatteryCacheMac()) ||
      isAnyDeviceSyncSessionRunning(getMineBatteryCacheUserId());
    if (deviceSyncActive) {
      appendMineDiagnosticLog('page-show-device-sync-active-backend-only', {
        reason: 'load-page-backend-data-without-competing-for-ble',
        snapshot: getMineConnectionSnapshot()
      });
    }
    let boundInfo: any = null;
    // 并行发起 API 请求和 BLE 连接检查，不再串行等待
    const boundInfoPromise = getBindInfo().catch((error) => {
      logMineBleIssue(error, '\u7ed1\u5b9a\u4fe1\u606f\u6682\u65f6\u65e0\u6cd5\u83b7\u53d6');
      return null;
    });
    boundInfo = await boundInfoPromise;
    if (boundInfo) bindInfo.value = boundInfo;
    appendMineDiagnosticLog('page-show', {
      hasBoundIdentity: hasBoundRingIdentity(boundInfo),
      isLoading: isLoading.value,
      snapshot: getMineConnectionSnapshot()
    });

    if (!hasBoundRingIdentity(boundInfo)) {
      clearMineDiagnosticLock('mine-page-show-unbound');
      bindInfo.value = null;
      await clearFrontendRingBindingState(userStore, ringStore);
      appendMineDiagnosticLog('page-show-unbound', {
        snapshot: getMineConnectionSnapshot()
      });
      return;
    }

    // Opening the Mine page must never initialize, query, or reconnect the
    // Bluetooth adapter. WeChat shows a system-level permission prompt for
    // those calls, and page-show retries can make it appear in a loop. BLE is
    // started only from an explicit user action such as device connection,
    // manual reconnection, or a pull-to-refresh request.
    appendMineDiagnosticLog('page-show-skip-ble', {
      reason: deviceSyncActive ? 'device-sync-active' : 'passive-page-entry',
      snapshot: getMineConnectionSnapshot()
    });
    return;
  } catch (error) {
    logMineBleIssue(error, '\u8bbe\u5907\u6682\u672a\u6062\u590d');
  }
});

onHide(() => {
  clearMineDiagnosticLock('mine-page-hide');
});

onPullDownRefresh(async () => {
  try {
    if (!userStore.token) {
      userStore.updateDeviceInfo({});
      userStore.updateReceivedData([]);
      return;
    }
    if (isLoading.value) {
      uni.showToast({
        title: '\u8fde\u63a5\u4e2d\uff0c\u8bf7\u7a0d\u540e\u518d\u8bd5',
        icon: 'none',
        duration: 2000
      });
      return;
    }
    userStore.fetchUserInfo();
    const boundInfo = await getBindInfo();
    bindInfo.value = boundInfo;
    if (!hasBoundRingIdentity(boundInfo)) {
      await clearFrontendRingBindingState(userStore, ringStore);
      return;
    }

    const { deviceId, serviceId } = userStore.deviceInfo;

    if (deviceId) {
      uni.showLoading({
        title: '\u5237\u65b0\u4e2d...',
        mask: true
      });
      const alreadyConnected = await isDeviceConnected(deviceId, serviceId || '');

      if (alreadyConnected) {
        if (hasMineCommunicationReady()) {
          userStore.updateIsConnected(true);
          userStore.updateReconnectingStatus('2');
          await executeCommandsSequentially({ force: true, blocking: true });
        } else {
          await restoreMineDeviceSnapshot({ refreshAfterRestore: true });
        }
        uni.hideLoading();
        uni.stopPullDownRefresh();
        return;
      }
      await restoreMineDeviceSnapshot({ refreshAfterRestore: true });

      uni.hideLoading();
    }
  } catch (error) {
    uni.hideLoading();
    if (!isExpectedBleRuntimeError(error)) {
      uni.showToast({
        title: formatBleErrorMessage(error, '\u8bbe\u5907\u6682\u672a\u6062\u590d'),
        icon: 'none',
        duration: 2000
      });
    }
  } finally {
    uni.stopPullDownRefresh();
  }
});</script>

<template>
  <view style="position: relative">
    <uv-navbar placeholder leftIcon="" :title="t('我的')" :bgColor="scrollTop > 0 ? '#f1f3f6' : 'rgba(255, 255, 255, 0)'"></uv-navbar>
    <view style="position: absolute; top: 0; left: 0; width: 100%">
      <image class="mine-bg-image" src="/static/images/bg05.png" mode="widthFix" lazy-load></image>
    </view>

    <view class="p-30 pb-100 relative mine-content" style="z-index: 1; box-sizing: border-box">
      <view class="pl-30 pr-30">
        <view class="user-section mb-50">
          <view v-if="userStore.userInfo.id" @tap.stop="navigateMinePage('/pagesA/mines/profile')" class="user-card user-card--logged flex ai-center">
            <image class="user-avatar-image" :src="mineAvatarSrc" mode="aspectFill" @error="handleMineAvatarError"></image>
            <view class="user-info flex-1 flex ai-center jc-between ml-30">
              <view class="user-nickname fs-48">{{ userStore.userInfo.nickName }}</view>
              <view class="mine-arrow"></view>
            </view>
          </view>
          <view v-else class="user-card user-card--guest flex ai-center" @tap.stop="navigateMinePage('/pages/login/login')">
            <image class="user-avatar-image" src="/static/images/mine/avatar.png" mode="aspectFill"></image>
            <view class="user-login-prompt ml-30 fs-48">{{ t('\u767b\u5f55/\u6ce8\u518c') }}</view>
          </view>
        </view>

        <view class="device-section flex ai-center jc-between relative">
          <view class="device-status flex fd-c ai-center mr-30" style="min-height: 150rpx">
            <image
              class="device-status-icon"
              :src="mineBluetoothStatus.iconPath"
              mode="aspectFit"
              lazy-load
            ></image>
            <view class="device-text mt-10" :style="{ color: mineBluetoothStatus.textColor }">
              {{ mineBluetoothStatus.text }}
            </view>
          </view>
          <view>
            <image src="/static/images/mine/logo3.png" mode="widthFix" class="banner-logo" lazy-load></image>
          </view>
          <view class="device-banner relative flex">
            <view class="banner-actions flex jc-between" style="margin-bottom: 50rpx">
              <view v-if="shouldShowBatteryInfo" class="device-battery-info flex fd-c ai-center">
                <view class="battery-icon mb-10" :class="{ charging: isMineBatteryCharging }">
                  <view class="battery-body">
                    <view class="battery-fill" :style="{ width: batteryPercent + '%' }"></view>
                  </view>
                  <view class="battery-cap"></view>
                </view>
                <view class="battery-level fs-40">{{ displayBatteryValue }}</view>
                <view v-if="shouldShowLowBatteryHint" class="low-battery-hint">{{ t('请及时充电') }}</view>
              </view>
              <view v-else class="action-buttons">
                <template v-if="shouldShowReconnectButton">
                  <uv-button
                    :text="isReconnectDisplayLoading ? t('重连中...') : t('点击重连')"
                    shape="circle"
                    color="#2E70FC"
                    loadingMode="circle"
                    :loading="manualReconnectBusy"
                    :loadingText="t('重连中...')"
                    :customTextStyle="{ 'font-size': '28rpx' }"
                    :customStyle="{
                      padding: '38rpx 0',
                      width: '190rpx',
                      'margin-bottom': '30rpx'
                    }"
                    @click="connectAgain"
                  ></uv-button>
                </template>
                <template v-else>
                  <uv-button
                    :text="t('扫一扫')"
                    shape="circle"
                    color="#FFFFFF"
                    :customTextStyle="{ color: '#010101', 'font-size': '28rpx' }"
                    :customStyle="{ padding: '38rpx 0', width: '190rpx', 'margin-bottom': '30rpx' }"
                    @click="scanDevice"
                  ></uv-button>
                  <uv-button
                    :text="t('去配对')"
                    shape="circle"
                    color="#2E70FC"
                    :customTextStyle="{ 'font-size': '28rpx' }"
                    :customStyle="{ padding: '38rpx 0', width: '190rpx', 'margin-bottom': '30rpx' }"
                    @click="jumpDetail"
                  ></uv-button>
                </template>
              </view>
            </view>
          </view>
        </view>
      </view>

      <view class="menu-section">
        <view class="menu-item flex jc-between ai-center bg-white r-50 mb-30 pt-30 pr-40 pb-30 pl-40" v-for="(item, index) in menuList" :key="index" @tap.stop="handleMineMenuTap(item)">
          <view class="menu-item__content flex ai-center">
            <view v-if="item.iconText" class="menu-icon menu-icon-badge" :class="item.iconClass">
              <text>{{ t(item.iconText) }}</text>
            </view>
            <image v-else class="menu-icon menu-icon-image" :src="item.icon" mode="aspectFit" lazy-load></image>
            <view class="menu-title fs-36 ml-30">{{ t(item.title) }}</view>
          </view>
          <view class="mine-arrow"></view>
        </view>
      </view>
      <view class="mini-program-version">{{ miniProgramVersionText }}</view>
    </view>
  </view>
</template>
<style lang="scss" scoped>
.menu-item {
  &:last-child {
    margin-bottom: 0;
  }
}
.mine-content {
  display: flex;
  flex-direction: column;
}
.menu-section {
  order: 10;
}
.mini-program-version {
  order: 11;
  padding: 34rpx 0 10rpx;
  color: #a3a8b2;
  font-size: 22rpx;
  line-height: 1.4;
  text-align: center;
}
.mine-bg-image {
  display: block;
  width: 100%;
}
.user-avatar-image {
  border-radius: 50%;
  display: block;
  flex: 0 0 148rpx;
  height: 148rpx;
  overflow: hidden;
  width: 148rpx;
}
.device-status-icon {
  display: block;
  height: 48rpx;
  width: 48rpx;
}
.banner-logo {
  display: block;
  width: 300rpx;
}
.menu-icon {
  flex: 0 0 64rpx;
  height: 64rpx;
  width: 64rpx;
}
.menu-icon-image {
  display: block;
}
.menu-icon-badge {
  align-items: center;
  border-radius: 22rpx;
  box-shadow: 0 10rpx 24rpx rgba(52, 112, 255, 0.16);
  box-sizing: border-box;
  color: #fff;
  display: flex;
  font-size: 30rpx;
  font-weight: 700;
  justify-content: center;
  line-height: 1;
}
.menu-icon-family {
  background: linear-gradient(135deg, #ff8da1 0%, #7c6cff 100%);
}
.menu-icon-ring-size {
  background: linear-gradient(135deg, #4d8cff 0%, #55c6ec 100%);
}
.menu-icon-elder {
  background: linear-gradient(135deg, #8b5cf6 0%, #4c76f1 100%);
}
.mine-arrow {
  border-right: 3rpx solid #010101;
  border-top: 3rpx solid #010101;
  flex: 0 0 auto;
  height: 18rpx;
  transform: rotate(45deg);
  width: 18rpx;
}
.rw-diagnostic-panel {
  box-sizing: border-box;
  order: 99;
}
.rw-diagnostic-title {
  color: #111827;
  font-size: 32rpx;
  font-weight: 600;
}
.rw-diagnostic-subtitle {
  color: #8a8f99;
  font-size: 22rpx;
  margin-top: 8rpx;
}
.rw-diagnostic-status {
  color: #4c76f1;
  font-size: 24rpx;
  max-width: 220rpx;
  text-align: right;
}
.rw-diagnostic-actions {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16rpx;
  margin-top: 24rpx;
}
.rw-history-status {
  color: #6b7280;
  font-size: 22rpx;
  margin-top: 16rpx;
}
.rw-diagnostic-section-label {
  color: #6b7280;
  font-size: 22rpx;
  margin-top: 18rpx;
}
.rw-metric-test-actions {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12rpx;
  margin-top: 12rpx;
}
.rw-history-type-actions {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12rpx;
  margin-top: 16rpx;
}
.rw-sleep-protocol-label {
  color: #111827;
  font-weight: 600;
  margin-top: 28rpx;
}
.rw-sleep-protocol-note {
  background: #f6f8ff;
  border: 1rpx solid #dfe7ff;
  border-radius: 14rpx;
  color: #647089;
  font-size: 22rpx;
  line-height: 1.45;
  margin-top: 12rpx;
  padding: 14rpx 16rpx;
}
.rw-sleep-protocol-actions {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12rpx;
  margin-top: 16rpx;
}
.rw-sleep-protocol-button {
  font-size: 22rpx;
  min-height: 76rpx;
}
.rw-sleep-protocol-button.primary {
  background: #edf4ff;
  border-color: #bcd4ff;
  color: #2e70fc;
  font-weight: 600;
}
.rw-diagnostic-button {
  align-items: center;
  background: #f5f7fb;
  border: 1rpx solid #e5e7ef;
  border-radius: 12rpx;
  box-sizing: border-box;
  color: #111827;
  display: flex;
  font-size: 24rpx;
  justify-content: center;
  line-height: 1.25;
  margin: 0;
  min-height: 82rpx;
  padding: 12rpx 10rpx;
  text-align: center;
  white-space: normal;
  word-break: break-all;
}
.rw-history-type-button {
  color: #4c76f1;
  font-size: 22rpx;
  min-height: 74rpx;
}
.rw-metric-test-button {
  color: #111827;
  font-size: 22rpx;
  min-height: 74rpx;
}
.rw-diagnostic-button[disabled] {
  color: #a8b0bd;
}
.rw-diagnostic-button::after {
  border: 0;
}
.danger-text {
  color: #e34d59;
}
.custom-reconnect-btn {
  width: 190rpx;
  height: 76rpx;
  background: #2e70fc;
  border-radius: 38rpx;
  opacity: 1;
  transition: opacity 0.3s;
}

.custom-reconnect-btn.loading {
  opacity: 0.7;
}

.custom-reconnect-btn:active {
  opacity: 0.8;
}

.btn-content {
  display: flex;
  align-items: center;
  gap: 10rpx;
}

.btn-text {
  color: #ffffff;
  font-size: 28rpx;
}
.battery-icon {
  display: flex;
  align-items: center;
  width: 56rpx;
  height: 28rpx;
}

.battery-body {
  position: relative;
  flex: 1;
  height: 100%;
  border: 3rpx solid #4c76f1;
  border-radius: 6rpx;
  padding: 3rpx;
  box-sizing: border-box;
  overflow: hidden;
}

.battery-fill {
  height: 100%;
  background: #4c76f1;
  border-radius: 3rpx;
  transition: width 0.3s ease;
}

.battery-icon.charging .battery-fill {
  animation: battery-charging 2.4s linear infinite;
}

@keyframes battery-charging {
  0%,
  5% {
    width: 0%;
  }
  25%,
  30% {
    width: 25%;
  }
  50%,
  55% {
    width: 50%;
  }
  75%,
  80% {
    width: 75%;
  }
  100% {
    width: 100%;
  }
}

.battery-cap {
  width: 5rpx;
  height: 12rpx;
  background: #4c76f1;
  border-radius: 0 3rpx 3rpx 0;
  margin-left: 2rpx;
}

.low-battery-hint {
  margin-top: 8rpx;
  color: #e8792e;
  font-size: 22rpx;
  line-height: 1.4;
  white-space: nowrap;
}

.wave-progress-wrapper {
  padding: 0; /* Remove vertical padding so the wave stays inside the filled area. */
  background: rgba(255, 255, 255, 0.1);
  border-radius: 2rpx;
  overflow: hidden; /* Keep the wave from overflowing the container. */
}
</style>
