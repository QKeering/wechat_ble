<!-- 设备信息 -->
<script setup lang="ts">
import '@/pagesA/mines/i18n/pack';
import { prepareDeviceUnbind } from '@/utils/prepareDeviceUnbind';
import { useAppearancePage } from '@/appearance/useAppearance';
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { computed, ref, watch } from 'vue';
import { onShow, onHide, onUnload } from '@dcloudio/uni-app';
import { useI18n, usePageTitle } from '@/i18n';
import { getBindInfo, unbind } from '@/common/api/device';
import { useRingBusinessController } from '@/composables/useRingBusinessController';
import { useRingBusinessData } from '@/composables/useRingBusinessData';
import { useRingStore } from '@/stores';
import { useUserStore } from '@/stores/user';
import { getLegacyBleHistoryExclusiveSnapshot, resolveRingProtocol, type RingDeviceInfo } from '@/sdk/ring-ble';
import { releaseLegacyBleCommandSessions, waitForLegacyBleCommandSessionIdle } from '@/sdk/ring-ble/legacy/commandSession';
import { clearFrontendRingBindingState, getBoundRingIdentity, getBoundRingIdentityTail, hasBoundRingIdentity } from '@/utils/ringBinding';
import { formatBleErrorMessage } from '@/utils/bleError';
import { normalizeHealthText } from '@/utils/healthText';
import { appendRingDiagnosticLog, RW_DIAGNOSTIC_BUILD_TAG } from '@/composables/useRwForegroundMeasurement';
import { formatBatteryPercentForDisplay, formatBatteryStatusForDisplay, isBatteryChargingLike } from '@/utils/batteryDisplay';
import { readBatteryDisplayCache, writeBatteryDisplayCache } from '@/utils/batteryCache';
import { useUnifiedBatteryDisplay } from '@/composables/useUnifiedBatteryDisplay';
import { reportRealBatteryLog } from '@/utils/deviceBatteryLog';
import {
  applyDeviceIdentityCacheToDevice,
  getDeviceIdentityCacheMacFromDevice,
  markDeviceIdentityCacheConnected,
  normalizeDeviceIdentityMac
} from '@/utils/deviceIdentityCache';

const { t } = useI18n();
usePageTitle(() => t('设备信息'));

const userStore = useUserStore();
const ringStore = useRingStore();
const unifiedBattery = useUnifiedBatteryDisplay(userStore, ringStore);
const ring = useRingBusinessData();
const controller = useRingBusinessController();
const DEVICE_INFO_SNAPSHOT_WAIT_MS = 2000;
const DEVICE_INFO_EMPTY_TEXT = '-';
const content = computed(() => t('解除绑定会断开当前戒指并移除绑定关系。这不是固件更新，也不是删除账号数据。是否继续？'));
// L19 血氧测量固定跑 30 秒（0x32 payload 的时长），且协议没有停止命令；
// 页面窗口必须按 30 秒收尾，否则会在灯还亮着时显示“查找已结束”。
const FIND_RING_RED_LIGHT_DURATION_MS = 30000;
// iOS App 的写回调可能一直不派发，adapter 侧写超时是 8 秒；命令超时必须
// 大于它，否则慢回包设备会被误判为超时。
const FIND_RING_COMMAND_TIMEOUT_MS = 10000;
const FIND_RING_STATUS_WAIT_MS = 9000;
const FIND_RING_HINT_DURATION_MS = 3000;
// Prefer the unsolicited battery Notify; query only after it has been quiet
// for five minutes so opening this page does not disturb the BLE link.
const DEVICE_INFO_BATTERY_PAGE_SHOW_INTERVAL_MS = 5 * 60 * 1000;

const boundInfo = ref<Record<string, any> | null>(null);
const busyText = ref('');
const unbinding = ref(false);
const lastActionText = ref('');
const singleReadResults = ref<Record<string, string>>({});
const findRingBusy = ref(false);
const isFindingRing = ref(false);
let findRingStopTimer: ReturnType<typeof setTimeout> | null = null;
let findRingHintTimer: ReturnType<typeof setTimeout> | null = null;
let activeFindRingCommandMode: FindRingCommandMode | null = null;
// 用户已结束查找（手动/自动/离开页面）后，迟到的状态回包不应再弹窗。
let findRingStopRequested = false;
let refreshDeviceInfoPromise: Promise<void> | null = null;
let deviceInfoBatteryPageShowAt = 0;
let devicePageActive=true,boundReadEpoch=0,deviceRefreshEpoch=0;
const devicePageOwner=()=>JSON.stringify([userStore.token,userStore.userInfo?.id]);
watch(devicePageOwner,()=>{unbinding.value=false;userStore.updateIsUnbinding(false);clearFindRingStopTimer();clearFindRingHintTimer();isFindingRing.value=false;findRingBusy.value=false;findRingStopRequested=false;activeFindRingCommandMode=null;boundReadEpoch++;deviceRefreshEpoch++;refreshDeviceInfoPromise=null;busyText.value='';lastActionText.value='';boundInfo.value=null;singleReadResults.value={};void loadBoundInfo();},{flush:'sync'});

type FindRingCommandMode = 'rw-health-control' | 'oxygen-measure';

const isBusy = computed(() => unbinding.value || Boolean(busyText.value) || controller.isRefreshingBusinessData.value || controller.isRestoringDevice.value);
const findRingStatusText = computed(() => {
  if (findRingBusy.value) return t('处理中');
  if (isFindingRing.value) return t('查找中');
  return '';
});
const connectionText = computed(() => ring.isConnected.value===true ? t('已连接') : ring.isConnected.value===false ? t('未连接') : t('连接状态尚未确认'));
const deviceName = computed(() =>
  getFirstDeviceInfoValue(
    boundInfo.value?.deviceName,
    boundInfo.value?.name,
    boundInfo.value?.modelName,
    boundInfo.value?.productName,
    '轻刻智能戒指'
  )
);
const deviceIdentity = computed(() => {
  const currentTail = ring.currentDeviceTail.value;
  if (currentTail && currentTail !== '-') return currentTail;
  return getBoundRingIdentityTail(boundInfo.value);
});
const latestBattery = computed(() => findLatestReceivedData('battery'));
const latestFirmware = computed(() => findLatestReceivedData(['firmware_version', 'hardwareVersion', 'softwareVersion']));
const batteryValue = computed(() => unifiedBattery.rawValue.value);
const batteryStatusRaw = computed(() => unifiedBattery.status.value);
const batteryText = computed(() => {
  return normalizeDeviceInfoDisplayText(unifiedBattery.displayText.value || DEVICE_INFO_EMPTY_TEXT);
});
const batteryStatusText = computed(() => normalizeDeviceInfoDisplayText(normalizeHealthText(batteryStatusRaw.value, DEVICE_INFO_EMPTY_TEXT)));
const firmwareText = computed(
  () =>
    getFirstDeviceInfoValue(
      boundInfo.value?.firmwareVersion,
      boundInfo.value?.firmware_version,
      singleReadResults.value.firmware,
      ring.metrics.value.firmwareVersion,
      ring.healthData.value?.firmwareVersion,
      userStore.latestMetrics?.firmwareVersion,
      userStore.healthData?.firmwareVersion,
      latestFirmware.value?.metrics?.firmwareVersion,
      latestFirmware.value?.firmwareVersion
    )
);
const softwareText = computed(
  () =>
    getFirstDeviceInfoValue(
      singleReadResults.value.software,
      ring.metrics.value.softwareVersion,
      ring.metrics.value.uiVersion,
      ring.healthData.value?.softwareVersion,
      ring.healthData.value?.uiVersion,
      userStore.latestMetrics?.softwareVersion,
      userStore.latestMetrics?.uiVersion,
      userStore.healthData?.softwareVersion,
      userStore.healthData?.uiVersion,
      latestFirmware.value?.metrics?.softwareVersion,
      latestFirmware.value?.metrics?.uiVersion,
      latestFirmware.value?.softwareVersion,
      latestFirmware.value?.uiVersion,
      boundInfo.value?.softwareVersion,
      boundInfo.value?.software_version,
      boundInfo.value?.uiVersion,
      boundInfo.value?.ui_version
    )
);
const deviceColorText=computed(()=>typeof boundInfo.value?.color==='string'&&boundInfo.value.color.trim()?boundInfo.value.color.trim():'尚未提供');
const ringSizeText = computed(() => getFirstDeviceInfoValue(boundInfo.value?.deviceSize, boundInfo.value?.ringSize));
const deviceVersionText = computed(() =>
  getFirstDeviceInfoValue(
    boundInfo.value?.hardwareVersion,
    boundInfo.value?.hardware_version,
    ring.metrics.value.hardwareVersion,
    ring.healthData.value?.hardwareVersion,
    userStore.latestMetrics?.hardwareVersion,
    userStore.healthData?.hardwareVersion,
    latestFirmware.value?.metrics?.hardwareVersion,
    latestFirmware.value?.hardwareVersion
  )
);
const serialText = computed(() => getFirstDeviceInfoValue(boundInfo.value?.sn, boundInfo.value?.serialNumber));
const deviceMacText = computed(() =>
  getFirstDeviceInfoValue(
    getDeviceMacFromInfo(ring.deviceInfo.value as Record<string, any> | null | undefined),
    getDeviceMacFromInfo(ringStore.deviceInfo as Record<string, any> | null | undefined),
    getDeviceMacFromInfo(userStore.deviceInfo as Record<string, any> | null | undefined),
    getDeviceMacFromInfo(boundInfo.value),
    ring.normalMac.value,
    ring.iosMacId.value,
    userStore.normalMac,
    userStore.iosMacId,
    getBoundRingIdentity(boundInfo.value),
    ring.currentDeviceIdentity.value
  )
);
const deviceNameText = computed(() => deviceName.value || DEVICE_INFO_EMPTY_TEXT);
const macText = computed(() => deviceMacText.value || DEVICE_INFO_EMPTY_TEXT);
const refreshStatusText = computed(() => {
  if (busyText.value) return busyText.value;
  if (controller.refreshFailedText.value) return controller.refreshFailedText.value;
  return ring.businessDataFreshnessText.value;
});
const readStatusText = computed(() => lastActionText.value || controller.refreshFailedText.value || '');

const summarizeDevice = (device: Record<string, any> | null | undefined) => ({
  deviceId: device?.deviceId,
  name: device?.deviceName || device?.name || device?.localName || device?.displayName,
  protocol: device?.protocol,
  uniMacId: device?.uniMacId,
  mac: device?.mac || device?.advertis?.macInfo,
  serviceId: device?.serviceId,
  cmdCharId: device?.cmdCharId,
  dataServiceId: device?.dataServiceId,
  dataCharId: device?.dataCharId,
  notifyEnabled: device?.notifyEnabled,
  deviceSize: device?.deviceSize ?? device?.ringSize,
  deviceVersion: device?.deviceVersion ?? device?.version,
  firmwareVersion: device?.firmwareVersion ?? device?.firmware_version,
  hardwareVersion: device?.hardwareVersion ?? device?.hardware_version,
  softwareVersion: device?.softwareVersion ?? device?.software_version,
  serialNumber: device?.sn ?? device?.serialNumber
});

const getDevicePageSnapshot = () => ({
  buildTag: RW_DIAGNOSTIC_BUILD_TAG,
  page: 'device',
  connected: ring.isConnected.value,
  ready: controller.isReady.value,
  isBusy: isBusy.value,
  busyText: busyText.value,
  connectionText: connectionText.value,
  deviceName: deviceName.value,
  deviceIdentity: deviceIdentity.value,
  batteryText: batteryText.value,
  batteryStatusText: batteryStatusText.value,
  firmwareText: firmwareText.value,
  softwareText: softwareText.value,
  refreshStatusText: refreshStatusText.value,
  lastActionText: lastActionText.value,
  currentDevice: summarizeDevice(ring.deviceInfo.value as Record<string, any> | null | undefined),
  storeDevice: summarizeDevice(ringStore.deviceInfo as Record<string, any> | null | undefined),
  userDevice: summarizeDevice(userStore.deviceInfo as Record<string, any> | null | undefined),
  boundDevice: summarizeDevice(boundInfo.value)
});

const appendDeviceDiagnosticLog = (event: string, details: Record<string, any> = {}) => {
  appendRingDiagnosticLog('RW DEVICE', event, {
    buildTag: RW_DIAGNOSTIC_BUILD_TAG,
    ...details
  });
};

const loadBoundInfo = async () => {
  const request=++boundReadEpoch,owner=devicePageOwner();
  if (!userStore.token||!devicePageActive) return;
  try {
    const info = await getBindInfo({ refresh: true });
    if(!devicePageActive||request!==boundReadEpoch||owner!==devicePageOwner())return;
    const normalizedInfo = normalizeBoundInfoCommunicationDevice(info || null);
    boundInfo.value = normalizedInfo;
    appendDeviceDiagnosticLog('bound-info-loaded', {
      hasBoundIdentity: hasBoundRingIdentity(normalizedInfo),
      rawBoundDevice: summarizeDevice(info || null),
      boundDevice: summarizeDevice(normalizedInfo)
    });
    if (!hasBoundRingIdentity(normalizedInfo) && !ring.isConnected.value) {
      await clearFrontendRingBindingState(userStore, ringStore);
    }
  } catch (error) {
    if(!devicePageActive||request!==boundReadEpoch||owner!==devicePageOwner())return;
    appendDeviceDiagnosticLog('bound-info-load-failed', {
      message: formatBleErrorMessage(error, '绑定信息读取失败'),
      snapshot: getDevicePageSnapshot()
    });
  }
};

const ensureDeviceReady = async () => {
  if (controller.isReady.value) return true;
  appendDeviceDiagnosticLog('device-info-ready-restore-start', {
    snapshot: getDevicePageSnapshot()
  });
  const restored = await controller.restoreLastBusinessDevice({ refreshAfterRestore: false });
  appendDeviceDiagnosticLog('device-info-ready-restore-result', {
    restored,
    snapshot: getDevicePageSnapshot()
  });
  return restored && controller.isReady.value;
};

const runDeviceInfoRefresh = async () => {
  if (isBusy.value||!devicePageActive) return;
  const request=++deviceRefreshEpoch,owner=devicePageOwner();
  const samePage=()=>devicePageActive&&request===deviceRefreshEpoch&&owner===devicePageOwner();
  let deviceAtRead:string|null=null;
  const sameDevice=()=>deviceAtRead===null||deviceAtRead===getBoundRingIdentity(ring.deviceInfo.value);
  const activeHistoryExclusive = getLegacyBleHistoryExclusiveSnapshot(
    (ring.deviceInfo.value as Record<string, any> | null | undefined) || boundInfo.value
  );
  if (activeHistoryExclusive.active) {
    lastActionText.value = t('同步中，设备信息稍后刷新');
    appendDeviceDiagnosticLog('device-info-refresh-skip-history-exclusive', {
      exclusive: activeHistoryExclusive,
      snapshot: getDevicePageSnapshot()
    });
    return;
  }
  busyText.value = t('读取设备信息中');
  lastActionText.value = '';
  const startedAt = Date.now();
  appendDeviceDiagnosticLog('device-info-refresh-start', {
    snapshot: getDevicePageSnapshot()
  });
  try {
    const ready = await ensureDeviceReady();
    if(!samePage())return;
    appendDeviceDiagnosticLog('device-info-refresh-ready', {
      ready,
      snapshot: getDevicePageSnapshot()
    });
    if (!ready) {
      lastActionText.value = t('设备连接恢复中，已保留上次设备信息');
      appendDeviceDiagnosticLog('device-info-refresh-deferred-not-ready', {
        reason: 'restore-last-business-device-failed'
      });
      return;
    }
    deviceAtRead=getBoundRingIdentity(ring.deviceInfo.value);
    const refreshResult = await controller.refreshDeviceInfoData();
    if(!samePage()||!sameDevice())return;
    const skippedByHistoryExclusive = refreshResult.failed.some((item) => item.step === 'history-exclusive');
    if (skippedByHistoryExclusive) {
      lastActionText.value = t('同步中，设备信息稍后刷新');
      appendDeviceDiagnosticLog('device-info-refresh-result', {
        skippedByHistoryExclusive,
        lastActionText: lastActionText.value,
        lastRefreshResult: controller.lastRefreshResult.value,
        snapshot: getDevicePageSnapshot()
      });
      return;
    }
    await waitForDeviceInfoSnapshot(startedAt, DEVICE_INFO_SNAPSHOT_WAIT_MS);
    if(!samePage()||!sameDevice())return;
    persistDeviceIdentityCacheFromRefresh();
    lastActionText.value =
      batteryValue.value != null || firmwareText.value !== '-'
        ? t('电量/版本已更新')
        : t('暂未获取到设备信息，请稍后刷新');
    appendDeviceDiagnosticLog('device-info-refresh-result', {
      lastActionText: lastActionText.value,
      lastRefreshResult: controller.lastRefreshResult.value,
      snapshot: getDevicePageSnapshot()
    });
  } catch (error) {
    if(!samePage()||!sameDevice())return;
    lastActionText.value = t(formatBleErrorMessage(error, '设备信息读取失败'));
    appendDeviceDiagnosticLog('device-info-refresh-failed', {
      message: lastActionText.value,
      snapshot: getDevicePageSnapshot()
    });
    uni.showToast({ title: lastActionText.value, icon: 'none' });
  } finally {
    if(samePage()){busyText.value = '';await loadBoundInfo();}
  }
};

const refreshDeviceInfo = () => {
  if (refreshDeviceInfoPromise) {
    appendDeviceDiagnosticLog('device-info-refresh-single-flight-reuse', {
      snapshot: getDevicePageSnapshot()
    });
    return refreshDeviceInfoPromise;
  }
  const task = runDeviceInfoRefresh().finally(() => {
    if(refreshDeviceInfoPromise===task)refreshDeviceInfoPromise = null;
  });
  refreshDeviceInfoPromise=task;
  return task;
};

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

const waitForDeviceInfoSnapshot = async (since: number, timeoutMs: number) => {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const hasBattery = getBatteryReadingValue(findLatestSharedData(['battery'], since, () => true)) != null || batteryValue.value != null;
    const hasVersion = firmwareText.value !== '-' || softwareText.value !== '-';
    if (hasBattery && hasVersion) return;
    await sleep(200);
  }
};

const waitForDirectParsedData = (
  predicate: (parsed: Record<string, any>) => boolean,
  timeoutMs: number
): Promise<Record<string, any>> | null => {
  const waitForParsedData = (controller as unknown as {
    waitForParsedData?: (predicate: (parsed: Record<string, any>) => boolean, timeoutMs?: number) => Promise<Record<string, any>>;
  }).waitForParsedData;
  if (typeof waitForParsedData !== 'function') return null;
  const task = waitForParsedData(predicate, timeoutMs);
  task.catch(() => undefined);
  return task;
};

const waitForFirstSuccessful = async <T,>(tasks: Array<Promise<T> | null | undefined>, fallbackMessage: string) => {
  const pending = tasks.filter(Boolean) as Promise<T>[];
  if (pending.length === 0) throw new Error(fallbackMessage);

  return new Promise<T>((resolve, reject) => {
    let settled = false;
    let rejectedCount = 0;
    let lastError: unknown = null;

    pending.forEach((task) => {
      task
        .then((value) => {
          if (settled) return;
          settled = true;
          resolve(value);
        })
        .catch((error) => {
          rejectedCount += 1;
          lastError = error;
          if (settled || rejectedCount < pending.length) return;
          settled = true;
          reject(lastError instanceof Error ? lastError : new Error(fallbackMessage));
        });
    });
  });
};

const readBatteryOnly = async (options: { silent?: boolean; source?: string } = {}) => {
  if (isBusy.value) return;
  const silent = options.silent === true;
  if (!silent) {
    busyText.value = t('读取电量中');
    lastActionText.value = '';
  }
  const startedAt = Date.now();
  appendDeviceDiagnosticLog('battery-read-start', {
    source: options.source || 'device-manual-read',
    snapshot: getDevicePageSnapshot()
  });
  try {
    const ready = await ensureDeviceReady();
    if (!ready) throw new Error(t('设备未连接，请重新连接后再试'));
    const directWaiter = waitForDirectParsedData(
      (parsed) =>
        parsed.type === 'battery' &&
        (getBatteryReadingValue(parsed) != null ||
          isBatteryChargingLike(getBatteryReadingValue(parsed), getBatteryReadingStatus(parsed)) ||
          isBatteryChargedLike(getBatteryReadingValue(parsed)) ||
          isBatteryChargedLike(getBatteryReadingStatus(parsed))),
      9000
    );
    const sharedWaiter = waitForSharedBattery(startedAt, 9000);
    sharedWaiter.catch(() => undefined);
    await controller.sendBatteryCommand();
    const parsed = await waitForFirstSuccessful<Record<string, any>>([directWaiter, sharedWaiter], t('电量读取超时，请靠近戒指后重试'));
    const value = getBatteryReadingValue(parsed);
    const status = getBatteryReadingStatus(parsed);
    const displayValue = formatBatteryStatusForDisplay(value, status, '-');
    if (value == null && displayValue === '-') throw new Error(t('设备返回的电量格式无效'));
    singleReadResults.value = { ...singleReadResults.value, battery: displayValue };
    const source = options.source || 'device-manual-read';
    writeDevicePageBatteryCache(value, status, source);
    if (value != null) reportDevicePageBatteryLog(value, source);
    if (!silent) lastActionText.value = t('电量读取成功：{value}', { value: displayValue });
    appendDeviceDiagnosticLog('battery-read-result', {
      source,
      value,
      status,
      parsed,
      snapshot: getDevicePageSnapshot()
    });
  } catch (error) {
    const message = t(formatBleErrorMessage(error, '电量读取失败'));
    if (!silent) lastActionText.value = message;
    appendDeviceDiagnosticLog('battery-read-failed', {
      source: options.source || 'device-manual-read',
      message,
      snapshot: getDevicePageSnapshot()
    });
  } finally {
    if (!silent) busyText.value = '';
  }
};

const readVersionOnly = async () => {
  if (isBusy.value) return;
  busyText.value = t('读取版本中');
  lastActionText.value = '';
  appendDeviceDiagnosticLog('version-read-start', {
    snapshot: getDevicePageSnapshot()
  });
  try {
    const ready = await ensureDeviceReady();
    if (!ready) throw new Error(t('设备未连接，请重新连接后再试'));
    const versionCommands = [controller.sendFirmwareVersion(), controller.sendSoftwareVersion()];
    await Promise.allSettled(versionCommands);
    await waitForVersionSnapshot(8000);
    lastActionText.value = t('版本读取成功：{firmware} / {software}', {
      firmware: firmwareText.value || '-',
      software: softwareText.value || '-'
    });
    appendDeviceDiagnosticLog('version-read-result', {
      firmware: firmwareText.value,
      software: softwareText.value,
      snapshot: getDevicePageSnapshot()
    });
  } catch (error) {
    lastActionText.value = t(formatBleErrorMessage(error, '版本读取失败'));
    appendDeviceDiagnosticLog('version-read-failed', {
      message: lastActionText.value,
      snapshot: getDevicePageSnapshot()
    });
  } finally {
    busyText.value = '';
  }
};

const waitForVersionSnapshot = async (timeoutMs: number) => {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    if (firmwareText.value !== '-' || softwareText.value !== '-') return;
    await sleep(200);
  }
  throw new Error(t('版本读取超时，请靠近戒指后重试'));
};

const goConnect = () => {
  uni.navigateTo({ url: '/pagesA/mines/connectDevice' });
};

const clearFindRingStopTimer = () => {
  if (findRingStopTimer) {
    clearTimeout(findRingStopTimer);
    findRingStopTimer = null;
  }
};

const clearFindRingHintTimer = () => {
  if (findRingHintTimer) {
    clearTimeout(findRingHintTimer);
    findRingHintTimer = null;
  }
};

const setFindRingHint = (message: string, durationMs = FIND_RING_HINT_DURATION_MS) => {
  clearFindRingHintTimer();
  lastActionText.value = message;
  if (!message || durationMs <= 0) return;
  findRingHintTimer = setTimeout(() => {
    if (lastActionText.value === message) {
      lastActionText.value = '';
    }
    findRingHintTimer = null;
  }, durationMs);
};

const hasFindRingIdentity = (device: Record<string, any> | null | undefined) =>
  Boolean(
    device &&
      (device.deviceId || device.mac || device.uniMacId || device.protocol || device.advertis?.macInfo || device.serviceId)
  );

// ring.deviceInfo 在冷启动/断开时可能是空对象；空对象是 truthy，不能直接当
// 首个候选，否则会盖掉 boundInfo 里的 protocol/mac，导致找错命令通道。
const resolveDeviceIdentitySource = (): Record<string, any> => {
  const sources = [
    ring.deviceInfo.value,
    ringStore.deviceInfo,
    userStore.deviceInfo,
    boundInfo.value
  ] as Array<Record<string, any> | null | undefined>;
  return (sources.find((item) => hasFindRingIdentity(item)) || {}) as Record<string, any>;
};

const resolveCurrentFindRingDevice = (): RingDeviceInfo => resolveDeviceIdentitySource() as RingDeviceInfo;

const resolveCurrentFindRingProtocol = () => {
  const device = resolveCurrentFindRingDevice();
  return resolveRingProtocol(device);
};

const resolveCurrentFindRingName = () => {
  const sources = [
    ring.deviceInfo.value,
    ringStore.deviceInfo,
    userStore.deviceInfo,
    boundInfo.value
  ] as Array<Record<string, any> | null | undefined>;
  const nameFields = ['deviceName', 'name', 'localName', 'displayName', 'modelName', 'productName', 'model', 'modelKey'];
  for (const source of sources) {
    if (!source) continue;
    for (const field of nameFields) {
      const value = source[field];
      if (typeof value === 'string' && value.trim()) return value.trim();
    }
  }
  return '';
};

const resolveFindRingCommandMode = (): FindRingCommandMode => {
  const protocol = resolveCurrentFindRingProtocol();
  const name = resolveCurrentFindRingName().toUpperCase();
  if (protocol === 'rw' && !name.startsWith('QK') && !name.includes('L19')) return 'rw-health-control';
  return 'oxygen-measure';
};

const withFindRingCommandTimeout = <T,>(task: Promise<T>, timeoutMs = FIND_RING_COMMAND_TIMEOUT_MS) => {
  let timer: ReturnType<typeof setTimeout> | null = null;
  const timeout = new Promise<T>((_, reject) => {
    timer = setTimeout(() => reject(new Error(t('查找戒指指令超时'))), timeoutMs);
  });
  return Promise.race([task, timeout]).finally(() => {
    if (timer) clearTimeout(timer);
  });
};

const offerScanFindRing = (reason: string) => {
  appendDeviceDiagnosticLog('find-ring-scan-fallback-offer', {
    reason,
    snapshot: getDevicePageSnapshot()
  });
  setFindRingHint(reason, 5000);
  // 红灯依赖 PPG 测量，未佩戴/充电/未连接时不会亮；退回产品设计的蓝牙靠近查找。
  uni.showModal({
    title: t('戒指查找'),
    content: reason,
    confirmText: t('扫描查找'),
    cancelText: t('取消'),
    success: (result) => {
      // navigateTo 会触发本页 onHide，由 onHide 统一结束 30 秒查找窗口。
      if (result.confirm) goConnect();
    }
  });
};

const waitForFindRingOxygenStatus = () => {
  const waiter = waitForDirectParsedData(
    (parsed) => parsed.type === 'active_OxyGenMeasure' && Number.isFinite(Number(parsed.bloodOxygenStatus)),
    FIND_RING_STATUS_WAIT_MS
  );
  waiter?.catch(() => undefined);
  return waiter;
};

const handleFindRingOxygenStatus = (parsed: Record<string, any>) => {
  // 状态回包晚到时用户可能已经结束查找、正在解绑或离开页面，不要再用弹窗打扰。
  if (unbinding.value || findRingStopRequested || (!isFindingRing.value && !findRingBusy.value)) return;
  const status = Number(parsed.bloodOxygenStatus);
  appendDeviceDiagnosticLog('find-ring-oxygen-status', {
    status,
    statusText: parsed.status,
    snapshot: getDevicePageSnapshot()
  });
  if (status === 0x00) {
    offerScanFindRing(t('戒指未检测到佩戴，红灯可能不会亮起。请使用蓝牙扫描靠近查找。'));
  } else if (status === 0x02) {
    offerScanFindRing(t('戒指正在充电，无法亮灯。请取出戒指后再使用扫描查找。'));
  } else if (status === 0x04) {
    setFindRingHint(t('戒指正在处理其他任务，请稍后再试'), 5000);
  }
};

const sendFindRingRedLightCommand = async (enabled: boolean) => {
  const protocol = resolveCurrentFindRingProtocol();
  const deviceName = resolveCurrentFindRingName();
  const commandMode = enabled ? resolveFindRingCommandMode() : activeFindRingCommandMode || resolveFindRingCommandMode();
  // 关闭/自动结束不能走 ensureDeviceReady：它会尝试恢复连接，页面卸载或解绑
  // 过程中可能把刚断开的戒指又连回来。未就绪时没有可关闭的命令，直接跳过。
  const ready = enabled ? await ensureDeviceReady() : controller.isReady.value;
  if (!ready) {
    if (!enabled) {
      appendDeviceDiagnosticLog('find-ring-command-stop-skip', {
        reason: 'device-not-ready',
        protocol,
        deviceName,
        commandMode
      });
      return commandMode;
    }
    throw new Error(t('设备未连接，请重新连接后再查找戒指'));
  }
  appendDeviceDiagnosticLog('find-ring-command-send-start', {
    enabled,
    protocol,
    commandMode,
    deviceName,
    snapshot: getDevicePageSnapshot()
  });
  if (commandMode === 'oxygen-measure') {
    if (!enabled) {
      appendDeviceDiagnosticLog('find-ring-command-stop-skip', {
        reason: 'oxygen-measure has no explicit stop command',
        protocol,
        deviceName
      });
      return commandMode;
    }
    const statusWaiter = waitForFindRingOxygenStatus();
    await withFindRingCommandTimeout(controller.sendOxyGenCommand(), FIND_RING_COMMAND_TIMEOUT_MS);
    // 设备的状态回包可能早于写入结算到达；延迟到页面状态落定后再提示，
    // 避免“查找指令已发送”覆盖掉未佩戴/充电的提示。
    if (statusWaiter) {
      void statusWaiter
        .then((parsed) => {
          setTimeout(() => handleFindRingOxygenStatus(parsed), 0);
        })
        .catch(() => undefined);
    }
  } else {
    await withFindRingCommandTimeout(controller.controlRwHealthData('blood_oxygen', enabled), FIND_RING_COMMAND_TIMEOUT_MS);
  }
  appendDeviceDiagnosticLog('find-ring-command-send-result', {
    enabled,
    protocol,
    commandMode,
    deviceName,
    snapshot: getDevicePageSnapshot()
  });
  return commandMode;
};

const stopFindRingRedLight = async (options: { silent?: boolean; reason?: string } = {}) => {
  clearFindRingStopTimer();
  if (!isFindingRing.value && !findRingBusy.value) return;
  findRingStopRequested = true;
  isFindingRing.value = false;
  findRingBusy.value = true;
  appendDeviceDiagnosticLog('find-ring-red-light-stop-start', {
    reason: options.reason || 'manual',
    snapshot: getDevicePageSnapshot()
  });
  try {
    await sendFindRingRedLightCommand(false);
    if (!options.silent) {
      setFindRingHint(t('戒指查找已结束'));
      uni.showToast({ title: t('查找已结束'), icon: 'none' });
    }
    appendDeviceDiagnosticLog('find-ring-red-light-stop-result', {
      reason: options.reason || 'manual',
      snapshot: getDevicePageSnapshot()
    });
  } catch (error) {
    const message = t(formatBleErrorMessage(error, '关闭戒指红灯失败'));
    if (!options.silent) {
      lastActionText.value = message;
      uni.showToast({ title: message, icon: 'none' });
    }
    appendDeviceDiagnosticLog('find-ring-red-light-stop-failed', {
      reason: options.reason || 'manual',
      message,
      snapshot: getDevicePageSnapshot()
    });
  } finally {
    isFindingRing.value = false;
    findRingBusy.value = false;
    findRingStopRequested = false;
    activeFindRingCommandMode = null;
    if (options.silent) {
      setFindRingHint('');
    }
  }
};

const startFindRingRedLight = async () => {
  findRingStopRequested = false;
  clearFindRingStopTimer();
  clearFindRingHintTimer();
  findRingBusy.value = true;
  lastActionText.value = '';
  appendDeviceDiagnosticLog('find-ring-red-light-start', {
    durationMs: FIND_RING_RED_LIGHT_DURATION_MS,
    snapshot: getDevicePageSnapshot()
  });
  try {
    activeFindRingCommandMode = await sendFindRingRedLightCommand(true);
    if (!devicePageActive || findRingStopRequested) {
      // 页面已卸载或用户已结束查找：不要再把页面状态切回“查找中”。
      void stopFindRingRedLight({ silent: true, reason: 'start-canceled' });
      return;
    }
    isFindingRing.value = true;
    setFindRingHint(t('查找指令已发送，请观察戒指红灯，30秒后自动结束'));
    uni.showToast({ title: t('查找指令已发送'), icon: 'none' });
    findRingStopTimer = setTimeout(() => {
      void stopFindRingRedLight({ silent: true, reason: 'auto-timeout' });
    }, FIND_RING_RED_LIGHT_DURATION_MS);
    appendDeviceDiagnosticLog('find-ring-red-light-result', {
      durationMs: FIND_RING_RED_LIGHT_DURATION_MS,
      snapshot: getDevicePageSnapshot()
    });
  } catch (error) {
    isFindingRing.value = false;
    activeFindRingCommandMode = null;
    const message = t(formatBleErrorMessage(error, '查找戒指失败，请靠近戒指后重试'));
    appendDeviceDiagnosticLog('find-ring-red-light-failed', {
      message,
      ready: controller.isReady.value,
      snapshot: getDevicePageSnapshot()
    });
    if (unbinding.value) return;
    if (!controller.isReady.value) {
      // 戒指失联时根本发不出红灯命令，直接引导到蓝牙扫描查找。
      offerScanFindRing(t('戒指当前未连接，无法点亮红灯。请使用蓝牙扫描靠近查找。'));
      return;
    }
    setFindRingHint(message, 5000);
    uni.showToast({ title: message, icon: 'none' });
  } finally {
    findRingBusy.value = false;
  }
};

const jumpSearch = async () => {
  if (findRingBusy.value) return;
  if (isFindingRing.value) {
    await stopFindRingRedLight({ reason: 'manual-toggle' });
    return;
  }
  if (isBusy.value) {
    uni.showToast({ title: t('设备正在处理，请稍后再试'), icon: 'none' });
    return;
  }
  const history = getLegacyBleHistoryExclusiveSnapshot(resolveDeviceIdentitySource());
  if (history.active && ring.isConnected.value) {
    // 历史同步会独占命令通道，这里先提示，避免空等 10 秒命令超时。
    uni.showToast({ title: t('正在同步数据，请稍后再查找'), icon: 'none' });
    return;
  }
  await startFindRingRedLight();
};

const copyDeviceId = () => {
  const value = deviceMacText.value;
  if (!value || value === DEVICE_INFO_EMPTY_TEXT) {
    uni.showToast({ title: t('暂无设备ID'), icon: 'none' });
    return;
  }
  uni.setClipboardData({
    data: String(value),
    success: () => uni.showToast({ title: t('已复制'), icon: 'success' })
  });
};

const openFirmware=()=>uni.navigateTo({url:'/pagesA/mines/otaUpgrade'});
const resolveUnbindIdentity = () => resolveDeviceIdentitySource();
const openConfirmBind = () => {
  if(unbinding.value)return;
  appendRingDiagnosticLog('DEVICE BINDING', 'unbind-confirm-open', {
    snapshot: getDevicePageSnapshot()
  });
  // App 端 uv-modal 的 open/确认事件偶发不派发，解绑确认改用原生弹窗。
  uni.showModal({
    title: t('解除绑定'),
    content: content.value,
    confirmText: t('确定'),
    cancelText: t('取消'),
    success: (result) => {
      if (!result.confirm) return;
      void confirmBind();
    },
    fail: (error) => {
      appendRingDiagnosticLog('DEVICE BINDING', 'unbind-confirm-modal-failed', {
        message: formatBleErrorMessage(error, '解绑确认框打开失败')
      });
    }
  });
};

const confirmBind = async () => {
  if (unbinding.value) return;
  unbinding.value=true;
  const actionOwner=devicePageOwner();
  const history=getLegacyBleHistoryExclusiveSnapshot(resolveUnbindIdentity() as any);
  appendRingDiagnosticLog('DEVICE BINDING', 'unbind-confirmed', {
    historyActive: history.active,
    sessionId: history.sessionId,
    remainingMs: history.remainingMs
  });
  if (history.active && ring.isConnected.value) {
    // 历史同步期间解绑原来会被直接挡回；最多等 2.5 秒，仍不空闲就强制释放会话，
    // 避免后台冻结导致的存量会话永久挡住解绑。
    const idle = await waitForLegacyBleCommandSessionIdle(resolveUnbindIdentity(), 2500);
    if (!devicePageActive || actionOwner !== devicePageOwner()) {
      // 提前返回会绕过下面的 finally；这里显式复位，避免账号切换/页面销毁后
      // unbinding 标记残留，挡住后续自动重连。
      unbinding.value = false;
      userStore.updateIsUnbinding(false);
      return;
    }
    if (!idle) {
      releaseLegacyBleCommandSessions(resolveUnbindIdentity(), 'unbind-forced');
      appendRingDiagnosticLog('DEVICE BINDING', 'unbind-history-force-released', {
        sessionId: history.sessionId,
        remainingMs: history.remainingMs
      });
    }
  }
  deviceRefreshEpoch++;boundReadEpoch++;refreshDeviceInfoPromise=null;
  busyText.value = t('解绑中');
  // 取不到真实设备号时 deviceMacText 会给出占位符（'-'/'未连接' 等），必须跳过：
  // 否则请求会带着 mac='-' 发给后端，归一化后为空，直接报"设备 MAC 不能为空"。
  let mac =
    [
      getBoundRingIdentity(boundInfo.value),
      getDeviceIdentityCacheMacFromDevice(boundInfo.value),
      deviceMacText.value,
      userStore.normalMac,
      userStore.iosMacId,
      (boundInfo.value as Record<string, any> | null)?.deviceId,
      (ring.deviceInfo.value as Record<string, any> | null)?.deviceId,
      (userStore.deviceInfo as Record<string, any> | null)?.deviceId
    ].find((value) => normalizeDeviceInfoDisplayText(value) !== DEVICE_INFO_EMPTY_TEXT) || '';
  try {
    userStore.updateIsUnbinding(true);
    appendRingDiagnosticLog('DEVICE BINDING', 'unbind-start', { mac });
    if (!mac) {
      // 本机运行态可能已被清空（页面重进、进程恢复），但后端仍记着绑定关系。
      // 解绑以服务端绑定为准，再取一次绑定信息，避免用户卡在"未获取到设备号"。
      const confirmed = await getBindInfo({ refresh: true }).catch(() => null);
      mac =
        [
          getBoundRingIdentity(confirmed),
          getDeviceIdentityCacheMacFromDevice(confirmed),
          (confirmed as Record<string, any> | null)?.deviceId
        ].find((value) => normalizeDeviceInfoDisplayText(value) !== DEVICE_INFO_EMPTY_TEXT) || '';
      if (mac) {
        boundInfo.value = normalizeBoundInfoCommunicationDevice(confirmed || null);
        appendRingDiagnosticLog('DEVICE BINDING', 'unbind-mac-recovered', { mac });
      }
    }
    if (!mac) throw new Error(t('未获取到戒指设备号，请重新连接戒指后重试'));
    await prepareDeviceUnbind(()=>controller.disconnect(),()=>controller.stopScan(),reason=>appendRingDiagnosticLog('DEVICE BINDING','unbind-ble-cleanup',{mac,reason}));
    if(!devicePageActive||actionOwner!==devicePageOwner())return;
    await unbind({ mac });
    if(!devicePageActive||actionOwner!==devicePageOwner())return;
    // 后端解绑成功后，本机清理即使失败也不能再报"解绑失败"：绑定关系已经解除，
    // 把本地残留留着反而会让下次进入页面继续显示旧状态。清理失败只记日志。
    try {
      await clearFrontendRingBindingState(userStore, ringStore);
    } catch (cleanupError) {
      appendRingDiagnosticLog('DEVICE BINDING', 'unbind-local-cleanup-failed', {
        mac,
        message: formatBleErrorMessage(cleanupError, '本地绑定状态清理失败')
      });
      userStore.updateDeviceInfo({});
      userStore.updateIsConnected(false);
      userStore.updateReconnectingStatus('0');
      ringStore.setBoundDevice(null);
    }
    if(!devicePageActive||actionOwner!==devicePageOwner())return;
    boundInfo.value = null;
    singleReadResults.value = {};
    lastActionText.value = t('已解绑');
    appendRingDiagnosticLog('DEVICE BINDING', 'unbind-success', { mac });
    uni.showToast({ title: t('已解绑'), icon: 'success' });
  } catch (error) {
    if(!devicePageActive||actionOwner!==devicePageOwner())return;
    const message = t(formatBleErrorMessage(error, '解绑未完成，请重试'));
    appendRingDiagnosticLog('DEVICE BINDING', 'unbind-failed', { mac, message });
    lastActionText.value = message;
    uni.showModal({ title: t('解绑未完成'), content: message, showCancel: false });
  } finally {
    if(actionOwner===devicePageOwner()){unbinding.value=false;busyText.value = '';userStore.updateIsUnbinding(false);}
  }
};

const formatMetricValue = (value: unknown, suffix = '') => {
  if (value == null || value === '') return '-';
  const text = String(value).trim();
  if (suffix === '%') {
    if (isBatteryChargedLike(value)) return formatBatteryPercentForDisplay(100);
    return formatBatteryPercentForDisplay(value, '-');
  }
  if (!suffix || text.endsWith(suffix)) return text;
  return `${text}${suffix}`;
};

const getFirstMetricValue = (...values: any[]) => values.find((value) => value != null && value !== '');
const EMPTY_DEVICE_INFO_VALUE_TEXTS = new Set(['-', '--', '未连接', '未连接戒指']);
const SEPARATED_BLE_MAC_TEXT = /^[0-9a-fA-F]{2}([:-][0-9a-fA-F]{2}){2,5}$/;

const normalizeDeviceInfoDisplayText = (value: unknown) => {
  const text = String(value ?? '').trim();
  return text && !EMPTY_DEVICE_INFO_VALUE_TEXTS.has(text) ? text : DEVICE_INFO_EMPTY_TEXT;
};

const getFirstDeviceInfoValue = (...values: any[]) => {
  const value = values.find((item) => normalizeDeviceInfoDisplayText(item) !== DEVICE_INFO_EMPTY_TEXT);
  return normalizeDeviceInfoDisplayText(value);
};

const getSeparatedBleMacValue = (value: unknown) => {
  const text = normalizeDeviceInfoDisplayText(value);
  return SEPARATED_BLE_MAC_TEXT.test(text) ? text : '';
};

const getDeviceMacFromInfo = (device: Record<string, any> | null | undefined) =>
  getFirstDeviceInfoValue(
    device?.mac,
    device?.deviceMac,
    device?.macAddress,
    device?.bleMac,
    device?.bluetoothMac,
    device?.advertis?.macInfo,
    device?.advertis?.mac,
    device?.advertis?.macAddress,
    device?.raw?.mac,
    device?.raw?.deviceMac,
    device?.raw?.macAddress,
    device?.raw?.advertis?.macInfo,
    getSeparatedBleMacValue(device?.uniMacId),
    getSeparatedBleMacValue(device?.deviceId)
  );

const getDevicePageUserId = () => String(userStore.userInfo?.id ?? userStore.userInfo?.userId ?? userStore.userInfo?.user_id ?? '').trim();

const getDevicePageBatteryCacheMac = () => deviceMacText.value || getBoundRingIdentity(boundInfo.value) || userStore.normalMac || userStore.iosMacId || '';

function getDevicePageBatteryCacheRecord() {
  return readBatteryDisplayCache(getDevicePageUserId(), getDevicePageBatteryCacheMac());
}

const writeDevicePageBatteryCache = (battery: unknown, status: unknown, source: string) => {
  writeBatteryDisplayCache({
    userId: getDevicePageUserId(),
    mac: getDevicePageBatteryCacheMac(),
    battery,
    status,
    source
  });
};

const reportDevicePageBatteryLog = (battery: unknown, source = 'device-info') => {
  void reportRealBatteryLog({
    userId: getDevicePageUserId(),
    mac: deviceMacText.value,
    battery,
    source
  });
};


const getDeviceIdFromInfo = (device: Record<string, any> | null | undefined) =>
  getFirstDeviceInfoValue(device?.deviceId, device?.platformDeviceId, device?.wxDeviceId, device?.bleDeviceId, device?.bluetoothDeviceId);

const clearCommunicationDeviceIdFields = <T extends Record<string, any>>(device: T): T =>
  ({
    ...device,
    deviceId: '',
    platformDeviceId: '',
    wxDeviceId: '',
    bleDeviceId: '',
    bluetoothDeviceId: ''
  }) as T;

const normalizeBoundInfoCommunicationDevice = (device: Record<string, any> | null | undefined) => {
  if (!device) return null;
  const mac = getBoundRingIdentity(device) || getDeviceIdentityCacheMacFromDevice(device);
  const cachedDevice = applyDeviceIdentityCacheToDevice(device, { userId: getDevicePageUserId(), mac });
  const communicationDeviceId = getDeviceIdFromInfo(cachedDevice);
  const macKey = normalizeDeviceIdentityMac(mac);
  const communicationMacKey = normalizeDeviceIdentityMac(communicationDeviceId);
  if (macKey && communicationMacKey && communicationMacKey !== macKey) {
    appendDeviceDiagnosticLog('bound-info-device-id-conflict-cleared', {
      mac: macKey,
      communicationDeviceId,
      rawBoundDevice: summarizeDevice(device),
      cachedBoundDevice: summarizeDevice(cachedDevice)
    });
    return clearCommunicationDeviceIdFields(cachedDevice);
  }
  return cachedDevice;
};

const persistDeviceIdentityCacheFromRefresh = () => {
  const currentDevice = ring.deviceInfo.value as Record<string, any> | null | undefined;
  const storeDevice = ringStore.deviceInfo as Record<string, any> | null | undefined;
  const userDevice = userStore.deviceInfo as Record<string, any> | null | undefined;
  const mac =
    getBoundRingIdentity(boundInfo.value) ||
    getDeviceIdentityCacheMacFromDevice(boundInfo.value) ||
    deviceMacText.value ||
    getDeviceIdentityCacheMacFromDevice(currentDevice) ||
    getDeviceIdentityCacheMacFromDevice(storeDevice) ||
    getDeviceIdentityCacheMacFromDevice(userDevice);
  const deviceId = getFirstDeviceInfoValue(getDeviceIdFromInfo(currentDevice), getDeviceIdFromInfo(storeDevice), getDeviceIdFromInfo(userDevice));

  if (!mac || normalizeDeviceInfoDisplayText(mac) === DEVICE_INFO_EMPTY_TEXT || !deviceId || deviceId === DEVICE_INFO_EMPTY_TEXT) {
    appendDeviceDiagnosticLog('device-identity-cache-refresh-skip', {
      reason: 'missing-mac-or-device-id',
      mac,
      deviceId,
      snapshot: getDevicePageSnapshot()
    });
    return;
  }

  const record = markDeviceIdentityCacheConnected({
    userId: getDevicePageUserId(),
    mac,
    deviceId,
    name: deviceNameText.value,
    source: 'device-info-refresh'
  });
  appendDeviceDiagnosticLog('device-identity-cache-refresh-result', {
    mac: record?.mac,
    deviceId: record?.deviceId,
    platform: record?.platform,
    userId: record?.userId,
    source: record?.source
  });
};

const isBatteryChargedLike = (value: unknown) => {
  if (value == null || value === '') return false;
  const rawText = String(value).trim().toLowerCase();
  const normalizedText = normalizeHealthText(value, '').toLowerCase();
  const combined = `${rawText} ${normalizedText}`;
  return (
    /charged|charge[_\s-]?full|\bfull\b/.test(combined) ||
    rawText.includes('\u5145\u7535\u5b8c\u6210') ||
    rawText.includes('\u5df2\u5145\u6ee1')
  );
};

const getLatestDataTypeKeys = (item: Record<string, any>) =>
  [item?.type, item?.sourceType, item?.dataType].filter((value): value is string => typeof value === 'string' && value.length > 0);

const findLatestReceivedData = (type: string | string[]) => {
  const types = Array.isArray(type) ? type : [type];
  const sources = [ring.normalizedData.value, ring.receivedData.value, userStore.receivedData || []];
  for (const source of sources) {
    if (!Array.isArray(source)) continue;
    for (let index = source.length - 1; index >= 0; index -= 1) {
      const item = source[index] as Record<string, any>;
      if (getLatestDataTypeKeys(item).some((typeKey) => types.includes(typeKey))) return item;
    }
  }
  return null;
};

const getRealtimeDataTimestamp = (item: Record<string, any>) => {
  const value = getFirstMetricValue(
    item.collectedAt,
    item.receivedAt,
    item.parsedAt,
    item.timestamp,
    item.raw?.receivedAt,
    item.raw?.parsedAt,
    item.raw?.timestamp
  );
  const timestamp = Number(value);
  return Number.isFinite(timestamp) ? timestamp : 0;
};

const getBatteryReadingValue = (item: Record<string, any> | null) => {
  if (!item) return null;
  const rawValue = getFirstMetricValue(
    item.metrics?.battery,
    item.metrics?.batteryValue,
    item.metrics?.value,
    item.battery,
    item.batteryValue,
    item.value,
    item.raw?.battery,
    item.raw?.batteryValue,
    item.raw?.value
  );
  if (isBatteryChargedLike(rawValue)) return 100;
  const value = Number(String(rawValue ?? '').replace('%', '').trim());
  return Number.isFinite(value) && value >= 0 && value <= 100 ? value : null;
};

const getBatteryReadingStatus = (item: Record<string, any> | null) =>
  getFirstMetricValue(
    item?.metrics?.chargingStatusText,
    item?.metrics?.batteryStatus,
    item?.chargingStatusText,
    item?.chargeStatusText,
    item?.batteryStatus,
    item?.status,
    item?.raw?.chargingStatusText,
    item?.raw?.batteryStatus,
    item?.raw?.status
  );

const findLatestSharedData = (
  types: string[],
  since: number,
  predicate: (item: Record<string, any>) => boolean
) => {
  const sources = [ring.normalizedData.value, ring.receivedData.value, userStore.receivedData || []];
  for (const source of sources) {
    if (!Array.isArray(source)) continue;
    for (let index = source.length - 1; index >= 0; index -= 1) {
      const item = source[index] as Record<string, any>;
      if (!getLatestDataTypeKeys(item).some((typeKey) => types.includes(typeKey))) continue;
      if (getRealtimeDataTimestamp(item) < since) continue;
      if (predicate(item)) return item;
    }
  }
  return null;
};

const waitForSharedBattery = async (since: number, timeoutMs: number) => {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const parsed = findLatestSharedData(
      ['battery'],
      since,
      (item) => getBatteryReadingValue(item) != null || isBatteryChargingLike(getBatteryReadingValue(item), getBatteryReadingStatus(item))
    );
    if (parsed) return parsed;
    await sleep(200);
  }
  throw new Error(t('电量读取超时，请靠近戒指后重试'));
};

onShow(async () => {
  const owner=devicePageOwner();
  appendDeviceDiagnosticLog('page-show', {
    snapshot: getDevicePageSnapshot()
  });
  await loadBoundInfo();
  if(!devicePageActive||owner!==devicePageOwner())return;
  if (
    hasBoundRingIdentity(boundInfo.value) &&
    (batteryValue.value == null || firmwareText.value === '-' || ringSizeText.value === '-' || serialText.value === '-')
  ) {
    void refreshDeviceInfo();
    return;
  }
  if (
    hasBoundRingIdentity(boundInfo.value) &&
    ring.isConnected.value &&
    Date.now() - Number(unifiedBattery.observedAt.value || 0) >= DEVICE_INFO_BATTERY_PAGE_SHOW_INTERVAL_MS &&
    Date.now() - deviceInfoBatteryPageShowAt >= DEVICE_INFO_BATTERY_PAGE_SHOW_INTERVAL_MS
  ) {
    deviceInfoBatteryPageShowAt = Date.now();
    void readBatteryOnly({ silent: true, source: 'device-page-show' });
  }
  appendDeviceDiagnosticLog('page-show-ready', {
    snapshot: getDevicePageSnapshot()
  });
});

onHide(() => {
  // 离开设备页（跳扫描/切后台）时结束查找，避免 30 秒播放窗口继续占用命令通道。
  if (isFindingRing.value || findRingBusy.value) {
    void stopFindRingRedLight({ silent: true, reason: 'page-hide' });
  }
});

onUnload(() => {
  devicePageActive=false;boundReadEpoch++;deviceRefreshEpoch++;
  if (isFindingRing.value || findRingBusy.value) {
    void stopFindRingRedLight({ silent: true, reason: 'page-unload' });
    return;
  }
  clearFindRingStopTimer();
  clearFindRingHintTimer();
  activeFindRingCommandMode = null;
});
const operationsInfoOpen=ref(false),deviceDetailsOpen=ref(false);
const openSyncOverview=()=>uni.navigateTo({url:'/pagesA/mines/v2Center?section=sync'});
</script>

<template>
  <view class="p-30" :class="[{ 'v13-page v13-subpage v13-mine-detail': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <view v-if="isV13" class="v2-device-operations"><text class="operations-title">{{ t('我的戒指') }}</text></view>
    <view>
    <view>
      <view class="mb-50 fs-36 pl-40 pr-40 device-section-heading">{{ t('设备信息') }}</view>
      <view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30 fs-36">
          <view>{{ t('连接状态') }}</view>
          <view>{{ connectionText }}</view>
        </view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30 fs-36">
          <view>{{ t('电量') }}</view>
          <view>{{ batteryText }}</view>
        </view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30 fs-36">
          <view>{{ t('设备颜色') }}</view>
          <view>{{ t(deviceColorText) }}</view>
        </view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30 fs-36">
          <view>{{ t('戒指大小') }}</view>
          <view>{{ ringSizeText }}</view>
        </view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30 fs-36">
          <view>{{ t('设备版本') }}</view>
          <view>{{ deviceVersionText }}</view>
        </view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30 fs-36">
          <view>{{ t('固件版本') }}</view>
          <view>{{ firmwareText }}</view>
        </view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30 fs-36">
          <view>{{ t('序列号') }}</view>
          <view>{{ serialText }}</view>
        </view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30 fs-36">
          <view>{{ t('设备名称') }}</view>
          <view>{{ deviceNameText }}</view>
        </view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30 fs-36">
          <view>{{ t('MAC地址') }}</view>
          <view class="flex ai-center">
            <view>{{ macText }}</view>
            <view class="copy-button" @click.stop="copyDeviceId">{{ t('复制') }}</view>
          </view>
        </view>
        <view class="device-action">
          <uv-button
            :text="isBusy ? t('读取中') : t('刷新设备信息')"
            @click="refreshDeviceInfo"
            :loading="isBusy"
            :disabled="isBusy"
            shape="circle"
            :color="isV13 ? '#2459B8' : '#2E70FC'"
            :customTextStyle="{ 'font-size': '32rpx' }"
            :customStyle="{ padding: '40rpx 0' }"
          ></uv-button>
          <view v-if="readStatusText" class="device-status mt-20 fs-28 t-979797">{{ readStatusText }}</view>
        </view>
      </view>
    </view>
    <view class="mb-50">
      <view class="mb-50 fs-36 pl-40 pr-40 device-section-heading">{{ t('设置设备') }}</view>
      <view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center mb-30" :class="{ 'find-ring-active': isFindingRing }" @tap="jumpSearch">
          <view class="fs-36">{{ t('戒指查找') }}</view>
          <view class="flex ai-center">
            <view v-if="findRingStatusText" class="find-ring-status mr-20">{{ findRingStatusText }}</view>
            <uv-icon name="arrow-right" color="#010101" size="14"></uv-icon>
          </view>
        </view>
        <view class="device-info-row bg-white p-40 r-50 flex jc-between ai-center" @click="openConfirmBind">
          <view class="fs-36">{{ t('解除绑定') }}</view>
          <uv-icon name="arrow-right" color="#010101" size="14"></uv-icon>
        </view>
      </view>
    </view>

    <view v-if="isV13" class="v2-device-operations"><button @tap="openSyncOverview">{{ t('历史同步记录与状态') }} ›</button><button class="operations-link" :disabled="isBusy" @tap="openFirmware">{{ t('查看固件与更新状态') }} ›</button><text>{{ t('解除绑定须再次确认，不删除账号已有记录。') }}</text></view>

    </view>
  </view>
</template>

<style lang="scss" scoped>
.device-action {
  padding: 0 40rpx 40rpx;
}

.device-status {
  line-height: 40rpx;
  text-align: center;
}

.find-ring-active {
  box-shadow: 0 8rpx 20rpx rgba(46, 112, 252, 0.12);
}

.find-ring-status {
  color: #2e70fc;
  font-size: 28rpx;
}

.copy-button {
  margin-left: 16rpx;
  padding: 4rpx 14rpx;
  border: 1rpx solid #2e70fc;
  border-radius: 999rpx;
  color: #2e70fc;
  font-size: 24rpx;
  line-height: 36rpx;
}
</style>

<style scoped>.v2-device-operations{padding:24rpx 20rpx;color:#163348}.v2-device-operations text{display:block;font-size:var(--v2-caption-size,27rpx);line-height:1.85;margin:24rpx 0}.v2-device-operations .operations-title{font-size:var(--v2-heading-size,40rpx)}.v2-device-operations button{background:#d5e7f3;color:#225b83;font-size:var(--v2-body-size,30rpx);padding:24rpx;border-radius:24rpx;line-height:1.7;min-height:44px}.v2-device-operations button::after{border:0}</style>

<style scoped>.v2-device-operations .operations-title{font-weight:400;line-height:1.6}.v2-device-operations .operations-state{padding:8rpx 26rpx;background:rgba(255,255,255,.75);border-radius:24rpx;overflow-wrap:anywhere}.v2-device-operations button{height:auto;white-space:normal;width:100%}.v2-device-operations .operations-link{background:transparent;text-align:left;padding:16rpx 0}.v2-device-operations .operations-link[disabled]{opacity:.5}</style>

<style scoped>.device-details-toggle{background:transparent;color:#225b83;font-size:var(--v2-body-size,30rpx);min-height:44px;height:auto;line-height:1.7;text-align:left;padding:24rpx 20rpx;white-space:normal}.device-details-toggle::after{border:0}</style>

<style scoped>
.v13-mine-detail{padding:24rpx 32rpx!important}
.v13-mine-detail .v2-device-operations{padding:8rpx 8rpx}
.v13-mine-detail .v2-device-operations .operations-title{font-size:calc(32rpx * var(--v2-text-scale,1));margin:12rpx 0 20rpx;line-height:1.5}
.v13-mine-detail .device-section-heading{font-size:calc(28rpx * var(--v2-text-scale,1));padding:0 8rpx!important;margin:18rpx 0!important;line-height:1.5;color:#526b7c}
.v13-mine-detail .device-info-row{padding:20rpx 24rpx!important;margin-bottom:12rpx!important;border-radius:18rpx!important;min-height:88rpx;box-sizing:border-box;gap:20rpx;font-size:calc(28rpx * var(--v2-text-scale,1))!important;line-height:1.5}
.v13-mine-detail .device-info-row>.fs-36{font-size:inherit!important}
.v13-mine-detail .device-info-row>view:last-child{min-width:0;overflow-wrap:anywhere;text-align:right}
.v13-mine-detail .device-action{padding:8rpx 0 24rpx}
.v13-mine-detail .mb-50{margin-bottom:24rpx!important}
</style>
