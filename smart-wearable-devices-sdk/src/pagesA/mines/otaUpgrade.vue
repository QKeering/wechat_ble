<template>
  <view class="ota-container" :style="isV13?displayStyle:{}" :class="[{ 'v13-page v13-subpage v13-mine-detail': isV13 },isV13?motionClass:'']">
    <view v-if="isV13" class="operation-intro"><text class="operation-heading">{{ t('设备操作，') }}<br/>{{ t('先看真实状态。') }}</text><view v-if="!userStore.isConnected" class="operation-status">{{ t('当前未连接戒指，无法读取实时固件版本。已保存的版本与服务端更新信息不代表设备当前状态。') }}</view><button class="operation-explain" :aria-expanded="operationExplanation" @tap="operationExplanation=!operationExplanation">{{ t('更新、解绑与清除如何区分？') }} {{operationExplanation?'⌃':'⌄'}}</button><text v-if="operationExplanation" class="operation-note">{{ t('更新固件改变设备软件；解除绑定结束账号与设备的关联，不等于删除历史记录；清除设备数据是独立操作。请在设备管理中核对具体操作与确认提示。') }}</text><button class="operation-return" :disabled="otaState.isUpgrading" @tap="returnToDevices">{{ t('回到设备与同步 →') }}</button></view>
    <view class="card">
      <view class="header">
        <text class="title">{{ t('系统固件更新') }}</text>
        <text class="version">{{ hasUpgradePackage ? t('目标版本: {version}', { version: otaBaseInfo?.versionCode || '' }) : t(catalogLabel) }}</text>
      </view>

      <view v-if="hasUpgradePackage || otaState.isUpgrading" class="progress-section">
        <progress :percent="otaState.progress" stroke-width="12" activeColor="#007AFF" border-radius="6" />
        <text class="percent">{{ otaState.progress }}%</text>
      </view>

      <view class="status-box">
        <text class="status-text" :class="{ error: otaState.error, success: otaState.success }">
          {{ t(otaState.statusText) }}
        </text>
      </view>

      <button v-if="hasUpgradePackage" type="primary" :loading="otaState.isUpgrading" :disabled="otaState.isUpgrading" @tap="confirmStartOta">
        {{ otaState.isUpgrading ? t('升级中...') : t('开始安全升级') }}
      </button>
      <view v-else class="no-upgrade">{{ t(catalogLabel) }}</view><button v-if="!otaState.isUpgrading" :disabled="checkingCatalog" @tap="loadUpgradeInfo(routeOptions)">{{checkingCatalog?t('正在检查…'):t('重新检查固件')}}</button><text v-if="isV13" class="operation-note">{{ t('更新固件不等于解除绑定或删除账号记录。确认目标版本后再开始；升级期间请保持设备连接与电源稳定。') }}</text>

      <view class="footer-hint">
        <text class="hint-item">● {{ t('请保持手机蓝牙开启并靠近设备') }}</text>
        <text class="hint-item">● {{ t('升级过程中请勿关闭应用或断开电源') }}</text>
      </view>
    </view>
  </view>
</template>

<script setup>
import '@/pagesA/mines/i18n/pack';
import { useDisplayPreferences } from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { useAppearancePage } from '@/appearance/useAppearance';
const { isV13 } = useAppearancePage();
import { ref, onUnmounted, computed, watch } from 'vue';
import { onBackPress, onLoad } from '@dcloudio/uni-app';
import { useUserStore } from '@/stores/user';
import RingOTAManager from '@/composables/ring-ota-manager';
import { useRingBLE } from '@/composables/useRingBLE';
import { getOtaInfo, getBindInfo, reportOtaUpdate } from '@/common/api/device';
import { beginRingBackgroundCriticalTask, RING_BACKGROUND_TASK_OTA } from '@/utils/ringBackgroundTasks';
import { appendRingDiagnosticLog } from '@/utils/ringDiagnosticLog';
import { formatBleErrorMessage } from '@/utils/bleError';
import { getApiBase } from '@/utils/apiBase';
import { useI18n, usePageTitle } from '@/i18n';
import { inspectPhyHex } from './phyOtaDebug';

const { t } = useI18n();
usePageTitle(() => t('OTA升级'));
const userStore = useUserStore();
const operationExplanation=ref(false),confirmationPending=ref(false);
let pageDisposed=false;
const returnToDevices=()=>{if(!otaState.value.isUpgrading)uni.navigateBack({fail:()=>uni.redirectTo({url:'/pagesA/mines/device'})});};

// --- 配置常量 ---
const SERVICE_UUID = '5833FF01-9B8B-5191-6142-22A4536EF123';
const UUID_CMD = '5833FF02-9B8B-5191-6142-22A4536EF123';
// const FIRMWARE_URL = encodeURI('https://znzh.ydlweb.com/profile/ota/2026/01/15/2.8.8.3Z3G_20260115171902A002.hex16');
const FIRMWARE_URL = encodeURI('https://znzh.ydlweb.com/profile/ota/2026/03/11/BCL603S1L_2.8.8.6Z3G_20260311140417A001.hex16');
const OTA_TEST_FIRMWARE_DOWNLOAD_URL = 'https://sh.qkeering.com/api/uploads/ota/BCL603S1L_2.8.8.6.hex16';
const firmwareUrl = ref('');
// 扫描配置
const SCAN_CONFIG = {
  timeout: 15000, // 单次扫描超时 (ms)
  maxRetries: 5, // 最大重试次数
  retryDelay: 2000, // 重试间隔 (ms)
  appNamePrefixes: ['HR', 'R-03', 'QKeeRing', 'PP'] // APP 模式设备名前缀
};
const OTA_BOOT_DEVICE_NAME = 'PPLUSOTA';

// --- 状态管理 ---
const otaState = ref({
  isUpgrading: false,
  progress: 0,
  statusText: t('准备就绪'),
  error: false,
  success: false
});
const otaBaseInfo = ref({});
const bindInfo = ref({});
const isBootRecoveryMode = ref(false);
const catalogState=ref('loading'),checkingCatalog=ref(false);
const catalogLabel=computed(()=>({loading:t('正在检查固件'),available:t('有可用固件'),none:t('暂无可用更新'),missing_version:t('尚未读取到当前版本'),login:t('登录后检查固件'),error:t('固件状态尚未确认')}[catalogState.value]||t('固件状态尚未确认')));
let routeOptions={},catalogRevision=0;
const confirmStartOta=()=>{
 if(pageDisposed||confirmationPending.value||otaState.value.isUpgrading||checkingCatalog.value||!hasUpgradePackage.value)return;
 const token=userStore.token,device=userStore.deviceInfo?.deviceId,packageUrl=firmwareUrl.value,revision=catalogRevision;
 confirmationPending.value=true;
 try{uni.showModal({title:t('确认更新固件'),content:t('目标版本：{version}。请保持戒指靠近手机，升级过程中不要退出或断电。此操作不会代替解绑或删除账号记录。',{version:otaBaseInfo.value?.versionCode||t('以固件包为准')}),confirmText:t('开始更新'),success:result=>{
  if(pageDisposed)return;
  if(!result.confirm)return;
  if(revision!==catalogRevision||token!==userStore.token||device!==userStore.deviceInfo?.deviceId||packageUrl!==firmwareUrl.value||checkingCatalog.value){uni.showToast({title:t('账号或设备已变化，请重新检查'),icon:'none'});return;}
  void startOtaProcess();
 },complete:()=>{confirmationPending.value=false;}});}catch{confirmationPending.value=false;uni.showToast({title:t('无法打开更新确认，请重试'),icon:'none'});}
};
const hasUpgradePackage = computed(() => Boolean(firmwareUrl.value && otaBaseInfo.value?.fileUrl));
let otaScanDeviceFoundHandler = null;

const clearOtaScanDeviceFoundHandler = () => {
  if (!otaScanDeviceFoundHandler) return;
  // App 端可能没有 offBluetoothDeviceFound，裸调用会让 cleanup 后半段（停扫描）不执行。
  if (typeof uni.offBluetoothDeviceFound === 'function') {
    uni.offBluetoothDeviceFound(otaScanDeviceFoundHandler);
  }
  otaScanDeviceFoundHandler = null;
};

const pickText = (...values) => {
  for (const value of values) {
    if (value == null) continue;
    const text = String(value).trim();
    if (text) return text;
  }
  return '';
};

const pickObjectText = (source, keys) => {
  if (!source || typeof source !== 'object') return '';
  for (const key of keys) {
    const text = pickText(source[key]);
    if (text) return text;
  }
  return '';
};

const findReceivedMetricText = (...types) => {
  const normalizedTypes = types.map((type) => String(type).toLowerCase());
  for (const item of userStore.receivedData || []) {
    const sourceType = String(item?.type || item?.sourceType || '').toLowerCase();
    if (!normalizedTypes.includes(sourceType)) continue;
    const text = pickText(
      item?.value,
      item?.metrics?.value,
      item?.metrics?.firmwareVersion,
      item?.metrics?.hardwareVersion,
      item?.metrics?.softwareVersion,
      item?.metrics?.uiVersion
    );
    if (text) return text;
  }
  return '';
};

const findReceivedSoftwareVersionText = () => {
  for (const item of userStore.receivedData || []) {
    const sourceType = String(item?.type || item?.sourceType || '').toLowerCase();
    const text = pickText(
      item?.softwareVersion,
      item?.software_version,
      item?.uiVersion,
      item?.ui_version,
      item?.metrics?.softwareVersion,
      item?.metrics?.software_version,
      item?.metrics?.uiVersion,
      item?.metrics?.ui_version,
      item?.parsed?.softwareVersion,
      item?.parsed?.software_version,
      item?.parsed?.uiVersion,
      item?.parsed?.ui_version,
      sourceType === 'softwareversion' || sourceType === 'software_version' || sourceType === 'uiversion' || sourceType === 'ui_version'
        ? item?.value ?? item?.metrics?.value ?? item?.parsed?.value
        : undefined
    );
    if (text) return text;
  }
  return '';
};

const softwareVersionInfo = computed(() =>
  pickText(
    findReceivedSoftwareVersionText(),
    pickObjectText(userStore.latestMetrics, ['softwareVersion', 'software_version', 'uiVersion', 'ui_version']),
    pickObjectText(userStore.healthData, ['softwareVersion', 'software_version', 'uiVersion', 'ui_version']),
    pickObjectText(userStore.deviceInfo, ['softwareVersion', 'software_version', 'uiVersion', 'ui_version']),
    pickObjectText(bindInfo.value, ['softwareVersion', 'software_version', 'uiVersion', 'ui_version'])
  )
);

const legacyOtaVersionInfo = computed(() => {
  return pickText(
    findReceivedMetricText('firmware_version', 'firmwareVersion', 'hardwareVersion', 'hardware_version', 'softwareVersion', 'software_version'),
    pickObjectText(userStore.latestMetrics, [
      'firmwareVersion',
      'hardwareVersion',
      'softwareVersion',
      'uiVersion',
      'versionCode',
      'version'
    ]),
    pickObjectText(userStore.healthData, [
      'firmwareVersion',
      'firmware_version',
      'hardwareVersion',
      'hardware_version',
      'softwareVersion',
      'software_version',
      'uiVersion',
      'ui_version',
      'versionCode',
      'version'
    ]),
    pickObjectText(userStore.deviceInfo, [
      'firmwareVersion',
      'firmware_version',
      'hardwareVersion',
      'hardware_version',
      'softwareVersion',
      'software_version',
      'uiVersion',
      'ui_version',
      'versionCode',
      'version'
    ]),
    pickObjectText(bindInfo.value, [
      'firmwareVersion',
      'firmware_version',
      'hardwareVersion',
      'hardware_version',
      'softwareVersion',
      'software_version',
      'uiVersion',
      'ui_version',
      'versionCode',
      'version'
    ])
  );
});

const versionInfo = computed(() => {
  return pickText(softwareVersionInfo.value, legacyOtaVersionInfo.value);
});

const normalizeKnownOtaDeviceModel = (value) => {
  const raw = pickText(value);
  const normalized = raw.toLowerCase().replace(/[^a-z0-9]/g, '');
  if (normalized.startsWith('qkeeringd25')) return 'QKeeRingD25';
  if (normalized.startsWith('qkeeringl19') || normalized.startsWith('qkl19')) return 'QKeeRingL19';
  return '';
};

const deviceModel = computed(() => {
  const explicitModel = pickObjectText(userStore.deviceInfo, [
    'deviceModel',
    'modelKey',
    'model',
    'productId',
    'productCode',
    'modelName'
  ]) || pickObjectText(bindInfo.value, [
    'deviceModel',
    'modelKey',
    'model',
    'productId',
    'productCode',
    'modelName'
  ]);
  if (explicitModel) return explicitModel;

  return normalizeKnownOtaDeviceModel(
    pickObjectText(userStore.deviceInfo, ['name', 'deviceName', 'localName']) ||
      pickObjectText(bindInfo.value, ['name', 'deviceName', 'localName'])
  );
});

const decodeFirmwareUrl = (value) => {
  let decodedUrl = pickText(value);

  // 小程序路由会再次编码 query 参数。完整固件地址有时会以
  // https%253A... 传入，需先恢复成绝对地址再进行下载路径转换。
  for (let attempt = 0; attempt < 2 && /^https?%25?3a/i.test(decodedUrl); attempt += 1) {
    try {
      const nextUrl = decodeURIComponent(decodedUrl);
      if (nextUrl === decodedUrl) break;
      decodedUrl = nextUrl;
    } catch {
      break;
    }
  }

  return decodedUrl;
};

const buildFirmwareDownloadUrl = (url) => {
  const rawUrl = decodeFirmwareUrl(url);
  if (!rawUrl) return '';
  if (/^https?:\/\//i.test(rawUrl)) {
    const rewritten = rawUrl.replace(
      /^(https?:\/\/sh\.qkeering\.com)(\/(?:admin\/files|profile\/ota|uploads\/ota)\/)/i,
      '$1/api$2'
    );
    return encodeURI(rewritten);
  }

  const apiBase = getApiBase();
  let path = rawUrl.startsWith('/') ? rawUrl : `/${rawUrl}`;
  const isProdGateway = /^https:\/\/sh\.qkeering\.com$/i.test(apiBase);
  if (isProdGateway && (path.startsWith('/admin/files/') || path.startsWith('/profile/ota/') || path.startsWith('/uploads/ota/'))) {
    path = `/api${path}`;
  }

  return encodeURI(`${apiBase}${path}`);
};

const firmwareFileNameFromUrl = (url) => {
  const pathname = String(url || '').split(/[?#]/, 1)[0];
  const name = pathname.split('/').filter(Boolean).pop() || 'firmware.hex16';
  try {
    return decodeURIComponent(name);
  } catch {
    return name;
  }
};

// --- 工具方法 ---

// App 端的 BLE 回调可能既不回 success 也不回 fail；OTA 是长流程，
// 任何一个环节静默丢回调都会让进度条永远停在那里，所以每个调用都兜一层 JS 超时。
const OTA_CONNECT_CALL_TIMEOUT_MS = 15000;
const OTA_BLE_CALL_TIMEOUT_MS = 5000;
const OTA_CLOSE_CALL_TIMEOUT_MS = 2000;

const withOtaTimeout = (task, timeoutMs, message) =>
  new Promise((resolve, reject) => {
    let settled = false;
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      reject(new Error(message));
    }, timeoutMs);
    task.then(
      (value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        resolve(value);
      },
      (error) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        reject(error);
      }
    );
  });

/** 清理蓝牙监听器 */
// OTA 期间：App 切后台不立刻断连，并保持屏幕常亮。
let releaseOtaBackgroundTask = null;

const cleanup = () => {
  if (otaState.value.isUpgrading) {
    // 升级中离开页面（返回/卸载）时不能清监听器、停扫描或归还后台 token：
    // 闪写还在进行，清掉会直接打断升级。流程结束的 finally 会再清理。
    appendRingDiagnosticLog('RING OTA', 'ota-cleanup-skipped-upgrading', {
      progress: otaState.value.progress,
      statusText: otaState.value.statusText
    });
    return;
  }
  // OTA 独占链路结束，把自动恢复交还给 SDK（resume 只解除挂起，不会主动重连）。
  // 先 resume 再归还 token：反过来的话，token 释放到 resume 之间任何迟到的
  // 掉线事件都可能插进来触发一次自动重连。
  try {
    useRingBLE().resumeRuntimeRecovery();
  } catch (error) {
    void error;
  }
  // uni.offBLECharacteristicValueChange();
  releaseOtaBackgroundTask?.();
  releaseOtaBackgroundTask = null;
  try {
    uni.setKeepScreenOn({ keepScreenOn: false });
  } catch (error) {
    void error;
  }
  clearOtaScanDeviceFoundHandler();
  uni.stopBluetoothDevicesDiscovery();
};

/** 下载固件文件 */
const downloadFirmware = (url) => {
  return new Promise((resolve, reject) => {
    uni.request({
      url,
      method: 'GET',
      responseType: 'text',
      success: (res) => {
        if (res.statusCode !== 200) {
          reject(new Error(t('固件下载失败：HTTP {status}', { status: res.statusCode })));
          return;
        }
        const content = typeof res.data === 'string' ? res.data.replace(/^\uFEFF/, '') : '';
        const firstLine = content.split(/\r?\n/, 1)[0]?.trim() || '';
        if (!firstLine.startsWith(':')) {
          appendRingDiagnosticLog('RING OTA', 'ota-firmware-download-invalid-content', {
            url,
            statusCode: res.statusCode,
            contentType: res.header?.['content-type'] || res.header?.['Content-Type'] || '',
            contentLength: content.length,
            contentPrefix: content.slice(0, 32)
          });
          reject(new Error(t('固件文件内容无效，请检查后台上传路径')));
          return;
        }
        appendRingDiagnosticLog('RING OTA', 'ota-firmware-download-ready', {
          url,
          statusCode: res.statusCode,
          contentLength: content.length,
          firstRecordType: firstLine.slice(7, 9)
        });
        resolve(content);
      },
      fail: () => reject(new Error(t('网络请求异常')))
    });
  });
};

/** 发送蓝牙命令 */
const isIosAppPlusHost = () => {
  try {
    const info = uni.getSystemInfoSync() || {};
    const platform = `${info.uniPlatform || ''}`;
    return (platform === 'app-plus' || platform === 'app') && /ios/i.test(`${info.platform || ''} ${info.system || ''}`);
  } catch {
    return false;
  }
};
const isWriteTypeUnsupportedError = (error) =>
  Number(error?.errCode) === 10007 || /10007|write.*not\s*(supported|permitted)|not\s*permit/i.test(`${error?.errMsg || error?.message || ''}`);

const sendCommand = (deviceId, data) => {
  const writeOnce = (writeType) =>
    new Promise((resolve, reject) => {
      const options = {
        deviceId,
        serviceId: SERVICE_UUID,
        characteristicId: UUID_CMD,
        value: new Uint8Array(data).buffer,
        success: () => resolve(),
        fail: (err) => reject(err)
      };
      if (writeType) options.writeType = writeType;
      try {
        uni.writeBLECharacteristicValue(options);
      } catch (error) {
        reject(error);
        return;
      }
      // iOS App 的写回调可能完全不派发，但设备通常已收到并切到 BOOT；
      // 是否真的进入升级模式由后续 BOOT 设备扫描确认，这里不能空等超时。
      if (isIosAppPlusHost()) resolve();
    });

  return withOtaTimeout(
    writeOnce().catch((error) => {
      if (!isWriteTypeUnsupportedError(error)) {
        throw new Error(t('进入升级模式命令发送失败：{reason}', { reason: error?.errMsg || error?.errCode || error?.message || 'unknown' }));
      }
      // 命令特征只支持无回复写时，平台默认写会被本地以 10007 拒绝；数据尚未发出，可安全重试。
      console.warn('[BLE] 写入模式不被支持，改用 writeNoResponse 重试:', error);
      return writeOnce('writeNoResponse').catch((fallbackError) => {
        throw new Error(
          t('进入升级模式命令发送失败：{reason}', {
            reason: fallbackError?.errMsg || fallbackError?.errCode || fallbackError?.message || 'unknown'
          })
        );
      });
    }),
    OTA_BLE_CALL_TIMEOUT_MS,
    t('进入升级模式命令发送超时')
  );
};

/**
 * 从广播数据中提取真实 MAC 地址 (iOS 兼容)
 * 广播数据格式示例:
 * - BOOT: 0405150601f005b00000 → 后6字节反序 = B0:05:F0:01:06:15
 * - APP:  11ff140601f005b0     → 后6字节反序 = B0:05:F0:01:06:14
 */
const extractMacFromAdv = (advertisData) => {
  if (!advertisData || !advertisData.byteLength) return null;

  const bytes = new Uint8Array(advertisData);

  // APP 广播的 MAC 位于末尾 6 字节；BOOT 广播会在其后追加 00 00。
  // 逐窗匹配，避免把 BOOT 广播 0405850500F005B00000 错解为
  // 00:00:B0:05:F0:00，正确结果应为 B0:05:F0:00:05:85。
  for (let offset = 0; offset <= bytes.length - 6; offset += 1) {
    const macBytes = Array.from(bytes.slice(offset, offset + 6)).reverse();
    const mac = macBytes.map((b) => b.toString(16).toUpperCase().padStart(2, '0')).join(':');
    if (mac.startsWith('B0:05:F0')) {
      return mac;
    }
  }

  return null;
};

/** 断开蓝牙连接 */
const disconnectDevice = (deviceId) => {
  if (!deviceId) return Promise.resolve();
  return withOtaTimeout(
    new Promise((resolve) => {
      uni.closeBLEConnection({
        deviceId,
        complete: () => resolve()
      });
    }),
    OTA_CLOSE_CALL_TIMEOUT_MS,
    t('断开设备超时')
  ).catch(() => undefined);
};

/** 连接蓝牙设备 */
const connectDevice = (deviceId) => {
  return withOtaTimeout(
    new Promise((resolve, reject) => {
      uni.createBLEConnection({
        deviceId,
        timeout: 10000,
        success: () => {
          setTimeout(async () => {
            try {
              await withOtaTimeout(
                new Promise((res, rej) => {
                  uni.getBLEDeviceServices({ deviceId, success: res, fail: rej });
                }),
                OTA_BLE_CALL_TIMEOUT_MS,
                t('获取服务超时')
              );
              // 部分 App 基座要求先发现特征值才能订阅/写；失败时继续尝试直接按 UUID 操作。
              await withOtaTimeout(
                new Promise((res) => {
                  uni.getBLEDeviceCharacteristics({
                    deviceId,
                    serviceId: SERVICE_UUID,
                    success: () => res(undefined),
                    fail: () => res(undefined)
                  });
                }),
                OTA_BLE_CALL_TIMEOUT_MS,
                t('获取特征值超时')
              ).catch(() => undefined);
              resolve();
            } catch (e) {
              reject(new Error(t('获取服务失败')));
            }
          }, 1500);
        },
        fail: (err) => {
          // 已连接也视为成功
          if (err.errCode === 10006 || err.errMsg?.includes('already')) {
            resolve();
          } else {
            reject(new Error(t('连接失败：{reason}', { reason: err.errMsg || err.errCode })));
          }
        }
      });
    }),
    OTA_CONNECT_CALL_TIMEOUT_MS,
    t('连接设备超时')
  );
};

/**
 * 计算 MAC 地址偏移
 * @param {string} mac - 原始 MAC 地址
 * @param {number} offset - 偏移量 (+1 或 -1)
 */
const calculateMacOffset = (mac, offset) => {
  const cleanMac = mac.replace(/:/g, '');
  const prefix = cleanMac.slice(0, 10);
  const suffix = cleanMac.slice(10, 12);
  let val = (parseInt(suffix, 16) + offset + 256) % 256;
  const newSuffix = val.toString(16).toUpperCase().padStart(2, '0');
  return (prefix + newSuffix).match(/.{1,2}/g).join(':');
};

/** BOOT MAC = APP MAC + 1 */
const calculateBootMac = (appMac) => calculateMacOffset(appMac, 1);

/** APP MAC = BOOT MAC - 1 */
const calculateAppMac = (bootMac) => calculateMacOffset(bootMac, -1);

const isOtaBootDeviceName = (value) => String(value || '').trim().toUpperCase() === OTA_BOOT_DEVICE_NAME;

const isExpectedOtaMac = (device, targetMac) => {
  if (!targetMac) return false;
  const targetClean = targetMac.toUpperCase().replace(/:/g, '');
  const advertisMac = extractMacFromAdv(device.advertisData);
  if (advertisMac?.toUpperCase().replace(/:/g, '') === targetClean) return true;
  return (device.deviceId || '').toUpperCase().replace(/:/g, '') === targetClean;
};

/**
 * 通用蓝牙设备扫描连接函数
 * @param {Object} options - 扫描选项
 * @param {string} options.targetMac - 目标 MAC 地址
 * @param {string} options.mode - 'BOOT' | 'APP'
 * @param {boolean} options.rejectOnFail - 失败时是否 reject
 */
const scanAndConnect = ({
  targetMac = null,
  mode = 'BOOT',
  rejectOnFail = true,
  timeoutMs = SCAN_CONFIG.timeout,
  maxRetries = SCAN_CONFIG.maxRetries,
  retryDelayMs = SCAN_CONFIG.retryDelay
}) => {
  return new Promise((resolve, reject) => {
    const isBootMode = mode === 'BOOT';
    otaState.value.statusText = isBootMode ? t('正在搜索升级设备...') : t('正在搜索设备...');

    let found = false;
    let retryCount = 0;

    /** 判断是否为目标设备 */
    const isTargetDevice = (device) => {
      const name = (device.name || device.localName || '').trim();
      const nameUpper = name.toUpperCase();
      const isBootDevice = isOtaBootDeviceName(nameUpper);

      if (!isBootMode) {
        // APP 模式：排除 PPLUSOTA，匹配名称前缀
        if (isBootDevice) return false;
        for (const prefix of SCAN_CONFIG.appNamePrefixes) {
          if (name.startsWith(prefix)) return true;
        }
      }

      if (targetMac) {
        // iOS 从广播数据、Android 从 deviceId 精确匹配真实 BOOT MAC。
        if (isExpectedOtaMac(device, targetMac)) return true;

        // 升级中断后，设备会保留在 PPlusOTA BOOT 模式。部分手机会
        // 随机化 BLE deviceId 或省略广播 MAC，不能因为 MAC 不可见而
        // 把唯一可恢复的升级设备过滤掉。此兜底仅在 OTA 的 BOOT 扫描中生效。
        if (isBootMode && isBootDevice) return true;
        return false;
      }

      return isBootMode && isBootDevice;
    };

    // 每次重试都用新的扫描超时；旧的定时器只会由它自己触发或被 fail 清掉。
    let scanTimeout = null;
    let scanRetryTimeout = null;
    let scanPollTimeout = null;
    // 每轮扫描一个代际号：上一轮迟到的失败回调不能清掉新一轮的 watchdog/handler。
    let scanInvocation = 0;

    const clearScanPoll = () => {
      if (scanPollTimeout) {
        clearTimeout(scanPollTimeout);
        scanPollTimeout = null;
      }
    };

    /** 部分 Android 基座不派发广播事件，用整表轮询兜底（与 legacy adapter 一致）。 */
    const pollScannedDevices = (invocation) => {
      if (invocation !== scanInvocation || found) return;
      try {
        uni.getBluetoothDevices({
          success: (res) => {
            if (invocation !== scanInvocation || found) return;
            if (Array.isArray(res?.devices) && res.devices.length) {
              handleOtaDeviceFound({ devices: res.devices });
            }
          },
          complete: () => {
            if (invocation !== scanInvocation || found) return;
            scanPollTimeout = setTimeout(() => pollScannedDevices(invocation), 1500);
          }
        });
      } catch {
        if (invocation === scanInvocation && !found) {
          scanPollTimeout = setTimeout(() => pollScannedDevices(invocation), 1500);
        }
      }
    };

    const handleOtaDeviceFound = (res) => {
      if (found) return;

      for (const device of res.devices) {
        const name = (device.name || device.localName || '').trim();
        if (name) console.log('[BLE] 发现:', name, device.deviceId);

        if (isTargetDevice(device)) {
          const matchedByBootNameFallback =
            isBootMode && isOtaBootDeviceName(name) && Boolean(targetMac) && !isExpectedOtaMac(device, targetMac);
          found = true;
          if (scanTimeout) clearTimeout(scanTimeout);
          scanTimeout = null;
          clearScanPoll();
          clearOtaScanDeviceFoundHandler();
          uni.stopBluetoothDevicesDiscovery();

          console.log(`[BLE] ✅ 匹配 ${mode}:`, name, device.deviceId, JSON.stringify(device));
          appendRingDiagnosticLog('RING OTA', 'ota-scan-target-matched', {
            mode,
            targetMac,
            platformDeviceId: device.deviceId,
            name,
            advertisMac: extractMacFromAdv(device.advertisData),
            matchStrategy: matchedByBootNameFallback ? 'boot-name-fallback' : 'exact-mac'
          });
          const adv = device.advertisData;
          console.log('[BOOT] adv byteLength =', adv ? adv.byteLength : null);
          if (adv && adv.byteLength) {
            const u8 = new Uint8Array(adv);
            console.log(
              '[BOOT] adv hex =',
              Array.from(u8)
                .map((b) => b.toString(16).padStart(2, '0'))
                .join('')
            );
          }
          otaState.value.statusText = t('正在连接设备...');

          connectDevice(device.deviceId)
            .then(() => resolve(isBootMode ? device.deviceId : { deviceId: device.deviceId, name }))
            .catch((e) => (rejectOnFail ? reject(e) : resolve(null)));
          return;
        }
      }
    };

    const startScan = () => {
      const invocation = ++scanInvocation;
      clearOtaScanDeviceFoundHandler();
      clearScanPoll();

      // 监听必须在 start 之前注册：App 端 startBluetoothDevicesDiscovery 存在
      // 「success/fail 都不回」的静默情况，此时 native 其实已经在扫描，
      // 把注册放进 success 会让整轮扫描永远收不到设备广播。
      otaScanDeviceFoundHandler = handleOtaDeviceFound;
      uni.onBluetoothDeviceFound(handleOtaDeviceFound);

      scanTimeout = setTimeout(() => {
        if (invocation !== scanInvocation || found) return;
        clearScanPoll();
        clearOtaScanDeviceFoundHandler();
        uni.stopBluetoothDevicesDiscovery();

        if (++retryCount < maxRetries) {
          otaState.value.statusText = t('搜索重试（{retry}/{max}）...', {
            retry: retryCount,
            max: maxRetries
          });
          scanRetryTimeout = setTimeout(startScan, retryDelayMs);
        } else if (rejectOnFail) {
          appendRingDiagnosticLog('RING OTA', 'ota-scan-target-not-found', {
            mode,
            targetMac,
            retries: retryCount,
            timeoutMs
          });
          reject(new Error(t('未找到设备，请确保设备处于正确模式')));
        } else {
          resolve(null);
        }
      }, timeoutMs);

      // Android 的 stop 是异步的，紧接着 start 可能返回 already start 而让整轮失败；
      // 等 stop 回调后再启动，并用一次性守卫防止 complete 与兜底定时器重复启动。
      let startRequested = false;
      const startDiscovery = () => {
        if (startRequested || invocation !== scanInvocation || found) return;
        startRequested = true;
        uni.startBluetoothDevicesDiscovery({
          allowDuplicatesKey: true,
          powerLevel: 'high',
          success: () => {
            console.log(`[BLE] 扫描 ${mode} 设备...`, targetMac ? `目标: ${targetMac}` : '');
            scanPollTimeout = setTimeout(() => pollScannedDevices(invocation), 1500);
          },
          fail: (err) => {
            // 上一轮扫描的失败回调可能在新一轮开始后才迟到，不能清掉新一轮的状态。
            if (invocation !== scanInvocation) return;
            if (/already\s*start/i.test(`${err?.errMsg || ''}`)) {
              // 系统已经在扫描，沿用这轮监听即可。
              scanPollTimeout = setTimeout(() => pollScannedDevices(invocation), 1500);
              return;
            }
            console.error('[BLE] 扫描失败:', err);
            if (scanTimeout) clearTimeout(scanTimeout);
            scanTimeout = null;
            if (scanRetryTimeout) clearTimeout(scanRetryTimeout);
            scanRetryTimeout = null;
            clearScanPoll();
            clearOtaScanDeviceFoundHandler();
            rejectOnFail ? reject(new Error(t('蓝牙扫描失败'))) : resolve(null);
          }
        });
      };

      try {
        uni.stopBluetoothDevicesDiscovery({
          complete: () => setTimeout(startDiscovery, 80)
        });
      } catch {
        // stop 调用异常时仍要继续尝试启动扫描
      }
      // complete 在部分基座不回调，兜底继续启动（守卫保证只启动一次）。
      setTimeout(startDiscovery, 600);
    };

    startScan();
  });
};

/** 进入 BOOT 模式 */
const enterBootMode = async (deviceId) => {
  otaState.value.statusText = t('正在进入升级模式...');

  try {
    await connectDevice(deviceId);
    await new Promise((r) => setTimeout(r, 500));
    await sendCommand(deviceId, [0x01, 0x02]);
    console.log('[OTA] 已发送 BOOT 命令');
  } catch (e) {
    console.warn('[OTA] BOOT 命令异常:', e);
    appendRingDiagnosticLog('RING OTA', 'ota-enter-boot-failed', {
      platformDeviceId: deviceId,
      error: e?.message || String(e)
    });
    throw e;
  }

  otaState.value.statusText = t('等待设备重启...');
  // 尽快开始扫描，避免错过部分固件较短的 BOOT 广播窗口。
  await new Promise((r) => setTimeout(r, 1500));
  await disconnectDevice(deviceId);
};

// --- OTA 主流程 ---

const startOtaProcess = async () => {
  if (otaState.value.isUpgrading) return;
  if (otaState.value.success) {
    uni.showToast({
      title: hasUpgradePackage.value ? t('升级已完成') : t('已是最新版本'),
      icon: 'none'
    });
    return;
  }
  if (firmwareUrl.value === '' || firmwareUrl.value == null) {
    uni.showToast({
      title: t('未配置固件下载地址，请先在后台上传'),
      icon: 'none'
    });
    return;
  }

  const currentDevice = userStore.deviceInfo || {};
  const currentDeviceId = currentDevice.deviceId;
  const currentDeviceName = (currentDevice.name || '').toUpperCase().trim();
  const isAlreadyInBootMode = isOtaBootDeviceName(currentDeviceName);
  // 微信 BLE API 使用平台 deviceId；BOOT 扫描匹配必须使用戒指真实 MAC。
  // 鸿蒙/iOS 的 platform deviceId 可能是随机地址，绝不能用于 MAC +1。
  const isFullBleMac = (value) => /^[0-9a-f]{2}(:[0-9a-f]{2}){5}$/i.test(String(value || '').trim());
  const canonicalDeviceMac = pickText(
    currentDevice.uniMacId,
    currentDevice.mac,
    currentDevice.canonicalDeviceMac,
    bindInfo.value?.uniMacId,
    bindInfo.value?.mac,
    bindInfo.value?.canonicalDeviceMac,
    currentDeviceId
  );
  // uniMacId 有时是后端序列号而不是 MAC；直接拿去 +1 会扫不到 BOOT 设备。
  const validCanonicalDeviceMac = isFullBleMac(canonicalDeviceMac) ? String(canonicalDeviceMac).trim().toUpperCase() : '';
  const boundCanonicalMac = pickText(
    bindInfo.value?.uniMacId,
    bindInfo.value?.mac,
    bindInfo.value?.canonicalDeviceMac
  );
  const validBoundCanonicalMac = isFullBleMac(boundCanonicalMac) ? String(boundCanonicalMac).trim().toUpperCase() : '';
  const originalAppMac = isAlreadyInBootMode
    ? validBoundCanonicalMac || (validCanonicalDeviceMac ? calculateAppMac(validCanonicalDeviceMac) : '')
    : validCanonicalDeviceMac;

  console.log('[OTA] 设备:', currentDeviceName, currentDeviceId, '| 模式:', isAlreadyInBootMode ? 'BOOT' : 'APP');

  const otaStartedAt = Date.now();

  // 重置状态
  releaseOtaBackgroundTask?.();
  releaseOtaBackgroundTask = beginRingBackgroundCriticalTask(RING_BACKGROUND_TASK_OTA);
  // OTA 全程独占链路（还会切到 BOOT 设备）：暂停 SDK 的自动恢复，
  // 否则 APP 链路一断，自动重连就会和 BOOT 扫描/连接抢同一个戒指。
  try {
    useRingBLE().suspendRuntimeRecovery();
  } catch (error) {
    appendRingDiagnosticLog('RING OTA', 'ota-suspend-recovery-failed', {
      error: error?.message || String(error)
    });
  }
  try {
    uni.setKeepScreenOn({ keepScreenOn: true });
  } catch (error) {
    void error;
  }
  Object.assign(otaState.value, { isUpgrading: true, error: false, success: false, progress: 0 });
  appendRingDiagnosticLog('RING OTA', 'ota-process-start', {
    platformDeviceId: currentDeviceId,
    canonicalDeviceMac: validCanonicalDeviceMac,
    currentDeviceName,
    recoveryMode: isBootRecoveryMode.value,
    targetVersion: otaBaseInfo.value?.versionCode || '',
    firmwareUrl: firmwareUrl.value
  });

  // 断开 APP 链路时 SDK 会把运行时 deviceInfo 清空；OTA 结束要写回设备身份，
  // 所以先把开始时的身份快照留下来，避免只剩一个 deviceId。
  const originalDeviceSnapshot = { ...currentDevice };
  let bootDeviceId = '';

  try {
    // 1. 下载固件
    otaState.value.statusText = t('正在下载固件...');
    const hexContent = await downloadFirmware(firmwareUrl.value);
    console.log('[OTA] 固件大小:', hexContent.length);
    otaState.value.statusText = t('正在校验固件结构...');
    const firmwareReport = inspectPhyHex(firmwareFileNameFromUrl(firmwareUrl.value), hexContent);
    if (firmwareReport.issues.length) {
      throw new Error(t('固件结构校验失败：{issues}', { issues: firmwareReport.issues.slice(0, 3).join('；') }));
    }
    appendRingDiagnosticLog('RING OTA', 'ota-firmware-structure-verified', {
      fileName: firmwareReport.fileName,
      lineCount: firmwareReport.lineCount,
      dataBytes: firmwareReport.dataBytes,
      partitions: firmwareReport.partitions,
      targetVersion: otaBaseInfo.value?.versionCode || '',
      firmwareUrl: firmwareUrl.value
    });
    otaState.value.progress = 8;

    // 2. 连接 BOOT 设备
    // 本页的扫描/连接直接走 uni BLE API，不经过 SDK 的连接流程；
    // App 端必须先确保适配器已打开（iOS 还会触发系统蓝牙授权），否则扫描会静默为空。
    try {
      await useRingBLE().initBluetooth();
    } catch (bleInitError) {
      throw new Error(t('蓝牙初始化失败，请检查蓝牙权限后重试：{reason}', {
        reason: formatBleErrorMessage(bleInitError, t('蓝牙初始化失败'))
      }));
    }
    if (isAlreadyInBootMode && currentDeviceId) {
      console.log('[OTA] 已在 BOOT 模式');
      bootDeviceId = currentDeviceId;
      otaState.value.progress = 15;
    } else if (currentDeviceId) {
      if (!originalAppMac) {
        throw new Error(t('未获取到戒指设备号，请重新连接戒指后重试'));
      }
      const targetBootMac = calculateBootMac(originalAppMac);
      console.log('[OTA] 切换到 BOOT 模式, 目标:', targetBootMac);
      try {
        await enterBootMode(currentDeviceId);
      } catch (bootCommandError) {
        // A previous failed attempt may already have left the ring in
        // PPlusOTA mode. Fall through to an exact BOOT-MAC scan so the user
        // can resume without first restoring APP mode.
        appendRingDiagnosticLog('RING OTA', 'ota-enter-boot-command-fallback-scan', {
          platformDeviceId: currentDeviceId,
          targetBootMac,
          error: bootCommandError?.message || String(bootCommandError)
        });
      }
      otaState.value.progress = 10;
      bootDeviceId = await scanAndConnect({ targetMac: targetBootMac, mode: 'BOOT' });
    } else {
      bootDeviceId = await scanAndConnect({ mode: 'BOOT' });
    }

    console.log('[OTA] 已连接 BOOT:', bootDeviceId);
    otaState.value.progress = 15;

    // 3. 执行 OTA 升级
    const otaManager = new RingOTAManager();
    await otaManager.start(bootDeviceId, hexContent, (percent, step) => {
      // 固件传输的最后一个确认不等于升级流程结束；设备仍需重启。
      // 100% 只在页面最终给出成功结果时显示，避免用户误以为卡住。
      otaState.value.progress = percent >= 100 ? 96 : Math.min(percent, 95);
      otaState.value.statusText = percent >= 100 ? t('固件已写入，正在重启设备...') : step;
    });

    const transferCompletedAt = Date.now();
    otaState.value.progress = 96;
    otaState.value.statusText = t('固件已写入，正在重启设备...');
    appendRingDiagnosticLog('RING OTA', 'ota-transfer-complete', {
      platformDeviceId: bootDeviceId,
      targetVersion: otaBaseInfo.value?.versionCode || '',
      transferDurationMs: transferCompletedAt - otaStartedAt
    });
    console.log('[OTA] 固件传输完成，等待设备重启');

    // 4. 固件传输完成后更新本地版本信息
    const targetVersion = pickText(otaBaseInfo.value?.versionCode, otaBaseInfo.value?.version);
    const packageId = otaBaseInfo.value?.id;
    if (targetVersion) {
      const versionPatch = { softwareVersion: targetVersion, uiVersion: targetVersion };
      userStore.updateDeviceInfo({ ...userStore.deviceInfo, ...versionPatch });
      bindInfo.value = { ...bindInfo.value, ...versionPatch };
    }
    if (packageId && originalAppMac) {
      try {
        await reportOtaUpdate({
          packageId,
          mac: originalAppMac,
          versionKind: 'software'
        });
        appendRingDiagnosticLog('RING OTA', 'ota-version-cache-updated', {
          packageId,
          mac: originalAppMac,
          targetVersion,
          versionKind: 'software'
        });
      } catch (error) {
        // OTA has already completed successfully. A cache update failure must
        // not turn a successful device upgrade into a user-visible failure.
        appendRingDiagnosticLog('RING OTA', 'ota-version-cache-update-failed', {
          packageId,
          mac: originalAppMac,
          targetVersion,
          error: error?.message || String(error)
        });
      }
    }
    await disconnectDevice(bootDeviceId);

    const appMac = originalAppMac || calculateAppMac(bootDeviceId);
    console.log('[OTA] 目标 APP MAC:', appMac);

    // 5. 等待设备重启并尝试快速重连。重连只是便利流程，不能让
    // 已完成的固件传输额外等待五轮扫描。
    otaState.value.statusText = t('等待设备重启...');
    await new Promise((r) => setTimeout(r, 8000));

    otaState.value.statusText = t('正在重新连接设备...');
    otaState.value.progress = 97;
    const reconnectStartedAt = Date.now();
    appendRingDiagnosticLog('RING OTA', 'ota-reconnect-start', {
      targetMac: appMac,
      timeoutMs: 10000
    });
    let reconnected = false;

    try {
      const deviceInfo = await scanAndConnect({
        targetMac: appMac,
        mode: 'APP',
        rejectOnFail: false,
        timeoutMs: 10000,
        maxRetries: 1
      });
      if (deviceInfo?.deviceId) {
        console.log('[OTA] ✅ 已重连:', deviceInfo.name, deviceInfo.deviceId);

        userStore.updateDeviceInfo({ ...originalDeviceSnapshot, deviceId: deviceInfo.deviceId, name: deviceInfo.name });
        // userStore.updateIsConnected(true);

        try {
          const { discoverServicesAndChars } = useRingBLE();
          await discoverServicesAndChars(deviceInfo.deviceId);
          userStore.updateIsConnected(true);
          reconnected = true;
        } catch (err) {
          console.warn('[OTA] discover 服务/特征失败:', err);
          userStore.updateDeviceInfo({ ...originalDeviceSnapshot, deviceId: deviceInfo.deviceId }); // 可回滚 name 或清理
          userStore.updateIsConnected(false);
        }
      }
    } catch (e) {
      console.warn('[OTA] 重连失败:', e);
    }

    if (!reconnected) {
      userStore.updateDeviceInfo({ ...originalDeviceSnapshot, deviceId: appMac });
      userStore.updateIsConnected(false);
    }
    appendRingDiagnosticLog('RING OTA', 'ota-reconnect-finished', {
      targetMac: appMac,
      reconnected,
      durationMs: Date.now() - reconnectStartedAt
    });

    // 6. 完成
    otaState.value.progress = 100;
    otaState.value.success = true;
    otaState.value.statusText = reconnected ? t('✅ 升级完成，设备已连接！') : t('✅ 固件升级成功！');

    uni.showModal({
      title: t('升级成功'),
      content: reconnected ? t('固件已更新，设备已重新连接') : t('固件已更新，请手动重新连接设备'),
      showCancel: false,
      confirmText: t('返回'),
      success: () =>
        uni.switchTab({
          url: '/pages/mine/mine'
        })
    });
  } catch (err) {
    console.error('[OTA] 失败:', err);
    appendRingDiagnosticLog('RING OTA', 'ota-process-failed', {
      platformDeviceId: currentDeviceId,
      canonicalDeviceMac: validCanonicalDeviceMac,
      progress: otaState.value.progress,
      statusText: otaState.value.statusText,
      error: err?.message || String(err)
    });
    otaState.value.error = true;
    otaState.value.statusText = t('升级失败：{reason}', {
      reason: formatBleErrorMessage(err, t('请稍后重试'))
    });
  } finally {
    otaState.value.isUpgrading = false;
    // 失败/中断时 BOOT 链路可能还连着：不关掉的话戒指会停在升级模式，
    // 后续业务连接也连不上。close 自身有超时，不会把 finally 挂住。
    if (bootDeviceId) {
      try {
        await disconnectDevice(bootDeviceId);
      } catch (error) {
        void error;
      }
    }
    cleanup();
  }
};

// --- 生命周期 ---
const loadUpgradeInfo=async (options={})=>{
  if(checkingCatalog.value||otaState.value.isUpgrading)return;
  const revision=++catalogRevision,token=userStore.token;
  checkingCatalog.value=true;catalogState.value='loading';firmwareUrl.value='';otaBaseInfo.value={};
  otaState.value.success=false;otaState.value.error=false;otaState.value.statusText=t('正在检查固件信息');
  // Querying availability never starts an upgrade.

  if (!userStore.token) {catalogState.value='login';checkingCatalog.value=false;return;}
  try {
    const binding=await getBindInfo();
    if(revision!==catalogRevision||token!==userStore.token)return;
    bindInfo.value = binding || {};
    const isBleOtaTest = options.otaTest === '1';
    isBootRecoveryMode.value = options.otaRecovery === '1';
    const testFirmwareUrl = isBleOtaTest ? OTA_TEST_FIRMWARE_DOWNLOAD_URL : buildFirmwareDownloadUrl(options.firmwareUrl);
    if (testFirmwareUrl) {
      catalogState.value='available';
      firmwareUrl.value = testFirmwareUrl;
      otaBaseInfo.value = {
        fileUrl: testFirmwareUrl,
        versionCode: pickText(options.version, '2.8.8.6'),
        source: options.source || (isBleOtaTest ? 'ble-preflight' : '')
      };
      Object.assign(otaState.value, {
        isUpgrading: false,
        progress: 0,
        statusText: isBootRecoveryMode.value
          ? t('已载入恢复固件；开始后将直接搜索 PPlusOTA 升级设备')
          : t('已载入 BLE 页面通过前置检查的测试固件'),
        error: false,
        success: false
      });
      cleanup();
      return;
    }
    const currentVersion = versionInfo.value;
    const currentDeviceModel = deviceModel.value;
    console.log('当前版本信息:', currentVersion, '设备型号:', currentDeviceModel || '-');

    if (!currentVersion) {
      catalogState.value='missing_version';
      firmwareUrl.value = '';
      otaBaseInfo.value = {};
      Object.assign(otaState.value, {
        isUpgrading: false,
        progress: 0,
        statusText: t('未获取到当前固件版本'),
        error: false,
        success: false
      });
      return;
    }

    const res = await getOtaInfo(
      { currentVersion, deviceModel: currentDeviceModel },
      {
        custom: {
          returnAll: true
        }
      }
    );
    if(revision!==catalogRevision||token!==userStore.token)return;
    if (res?.code !== 200 || !res?.data) throw Error(res?.msg||t('固件检查结果不完整'));

    const otaData = res.data;
    otaBaseInfo.value = otaData;

    if (otaData.fileUrl) {
      catalogState.value='available';otaState.value.statusText=t('已读取可用固件，确认后开始更新');
      firmwareUrl.value = buildFirmwareDownloadUrl(otaData.fileUrl);
      cleanup();
    } else {
      if(otaData.hasUpdate!==false)throw Error(t('尚未获得明确的更新状态'));
      catalogState.value='none';
      firmwareUrl.value = '';
      Object.assign(otaState.value, {
        isUpgrading: false,
        progress: 0,
        statusText: t('暂无可升级固件'),
        error: false,
        success: false
      });
    }
  } catch (err) {
    if(revision!==catalogRevision||token!==userStore.token)return;
    catalogState.value='error';otaState.value.error=true;otaState.value.success=false;otaState.value.statusText=formatBleErrorMessage(err,t('固件检查失败，请重试'));
    uni.showToast({
      title: formatBleErrorMessage(err, t('获取升级信息失败，请稍后重试')),
      icon: 'none',
      duration: 3000
    });
  } finally {if(revision===catalogRevision)checkingCatalog.value=false;}
};
// 升级中禁止返回，避免用户以为退出即中止、或把页面留在无 UI 的闪写状态。
onBackPress(() => {
  if (!otaState.value.isUpgrading) return false;
  uni.showToast({
    title: t('升级进行中，请勿退出页面'),
    icon: 'none'
  });
  return true;
});
watch(()=>[userStore.token,userStore.deviceInfo?.deviceId],()=>{if(otaState.value.isUpgrading)return;catalogRevision++;checkingCatalog.value=false;catalogState.value='error';firmwareUrl.value='';otaBaseInfo.value={};otaState.value.success=false;otaState.value.statusText=t('账号或设备已变化，请重新检查固件');},{flush:'sync'});
onLoad(options=>{routeOptions=options||{};void loadUpgradeInfo(routeOptions);});
onUnmounted(() => {pageDisposed=true;catalogRevision++;cleanup();});
</script>

<style scoped>
.ota-container {
  padding: 40rpx;
  background-color: #f2f2f7;
  min-height: 100vh;
}

.card {
  background: #ffffff;
  border-radius: 32rpx;
  padding: 60rpx 40rpx;
  box-shadow: 0 8rpx 30rpx rgba(0, 0, 0, 0.05);
}

.header {
  text-align: center;
  margin-bottom: 60rpx;
}

.title {
  font-size: 36rpx;
  font-weight: bold;
  color: #1c1c1e;
}

.version {
  font-size: 24rpx;
  color: #8e8e93;
  margin-top: 10rpx;
  display: block;
}

.progress-section {
  margin: 60rpx 0;
  position: relative;
}

.percent {
  position: absolute;
  right: 0;
  top: -46rpx;
  font-size: 32rpx;
  font-weight: bold;
  color: #007aff;
}

.status-box {
  min-height: 100rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20rpx;
}

.status-text {
  font-size: 28rpx;
  color: #3a3a3c;
  text-align: center;
  line-height: 1.5;
}

.error {
  color: #ff3b30;
  font-weight: bold;
}

.success {
  color: #34c759;
  font-weight: bold;
}

button {
  margin-top: 40rpx;
  height: 94rpx;
  line-height: 94rpx;
  border-radius: 47rpx;
  background: #007aff;
  font-weight: bold;
  color: white;
}

.no-upgrade {
  margin-top: 40rpx;
  height: 88rpx;
  border-radius: 44rpx;
  background: #f2f4f8;
  color: #8e8e93;
  font-size: 28rpx;
  line-height: 88rpx;
  text-align: center;
}

.footer-hint {
  margin-top: 50rpx;
}

.hint-item {
  font-size: 22rpx;
  color: #aeaeb2;
  display: block;
  line-height: 1.6;
}
</style>

<style scoped>
.v13-page.ota-container{background:linear-gradient(160deg,#e0edf4,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348;box-sizing:border-box}
.v13-page .card{background:transparent;border-radius:0;box-shadow:none;padding:24rpx 6rpx}
.v13-page .header{align-items:flex-start;gap:20rpx;flex-wrap:wrap}.v13-page .title{font-size:var(--v2-heading-size,40rpx);font-weight:500}.v13-page .version,.v13-page .status-text,.v13-page .no-upgrade{font-size:var(--v2-body-size,30rpx);line-height:1.8;overflow-wrap:anywhere}
.v13-page button{background:#d5e7f3;color:#225b83;min-height:44px;line-height:1.7;font-size:var(--v2-body-size,30rpx);border-radius:24rpx;padding:24rpx;margin:24rpx 0}
.v13-page .hint-item,.operation-note{display:block;color:#526b7c;font-size:var(--v2-caption-size,26rpx);line-height:1.8;margin:20rpx 0}
</style>

<style scoped>
.operation-intro{padding:28rpx 6rpx}
.operation-heading{display:block;font-size:var(--v2-heading-size,44rpx);line-height:1.6;font-weight:600;color:#163348;margin:20rpx 0 36rpx}
.operation-status{padding:32rpx;border-radius:30rpx;background:rgba(255,255,255,.78);font-size:var(--v2-body-size,32rpx);line-height:1.8;color:#163348}
.v13-page .operation-explain{background:transparent;text-align:left;padding:16rpx 0;font-size:var(--v2-body-size,32rpx)}
.v13-page .operation-return{background:#d5e7f3;color:#163348;font-weight:600}
</style>
