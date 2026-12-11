import { t } from '@/i18n';

declare const wx: any;
const EMPTY_MESSAGES = new Set(['', 'undefined', 'null', '[object Object]']);

const DEVICE_STATE_CHANGED_RE = /Cannot read properties of (null|undefined)|reading ['"]?[^'"]+['"]?/i;
const BLE_UNAVAILABLE_RE =
  /bluetooth.*(not\s*available|unavailable|disable|off)|adapter.*(not\s*available|unavailable)|openBluetoothAdapter.*not\s*available|startBluetoothDevicesDiscovery.*not\s*available|\b10001\b|蓝牙.*(未打开|不可用|未开启)/i;
const EXPECTED_BLE_RUNTIME_RE =
  /timeout|timed out|wait .*timeout|parsed data wait|not ready|not available|unavailable|already connect|internal error|setBLEMTU.*internal|fail:internal|property not support|fail to write descriptor|Cannot read properties of (null|undefined)|reading ['"]?[^'"]+['"]?|超时/i;
const BLE_ALREADY_CONNECTED_RE = /already connect|already connected/i;
const BLE_CREATE_CONNECTION_RE = /create\s*ble\s*connection|createbleconnection/i;
const BLUETOOTH_ADAPTER_ALREADY_OPEN_RE = /(?:openBluetoothAdapter|bluetooth\s+adapter).*\balready\s+open(?:ed)?\b/i;
const BLE_TIMEOUT_RE = /timeout|timed out|wait .*timeout|超时/i;
const BLE_INTERNAL_RE = /internal error|setBLEMTU.*internal|fail:internal/i;
const NETWORK_ERROR_RE = /request:fail|net::|err_connection|network|网络请求|网络连接/i;
const NETWORK_TIMEOUT_RE = /err_connection_timed_out|timeout|time\s*out|超时/i;
const BLUETOOTH_PRIVACY_RE = /api\s+scope\s+is\s+not\s+declared\s+in\s+the\s+privacy\s+agreement|scope\.bluetooth.*privacy|privacy.*scope\.bluetooth/i;
const PERMISSION_DENIED_RE = /permission\s+denied|auth\s+deny|access\s+denied|not\s+authorized|unauthorized/i;
const DEVICE_NOT_FOUND_RE = /device.*not\s+found|no\s+device|not\s+found.*device/i;
const CONNECTION_FAILED_RE = /connect(?:ion)?.*(?:fail|failed|closed|disconnect)|disconnected/i;
const SERVICE_NOT_READY_RE = /service.*not\s+found|characteristic.*not\s+found|no\s+service|no\s+characteristic/i;
const INVALID_PARAMETER_RE = /invalid\s+(?:param|parameter|argument)|parameter\s+error/i;
const USER_FACING_ALLOWED_ENGLISH_RE = /\b(?:AI|BLE|MAC|HRV|OTA|SDK|ID|URL|JSON|iOS|QKeer|L19|RW|SN|bpm|cm|kg|MB)\b/gi;

export const BLUETOOTH_PRIVACY_ERROR_HINT = '请先同意小程序隐私保护指引后使用蓝牙';

// 后端绑定冲突的错误码。设备归属是单账号的，用户要么换原账号登录，
// 要么先在原账号解绑；把 reasonCode 映射成可执行提示，而不是"请重试"。
const BIND_REASON_CODE_MESSAGES: Record<string, string> = {
  DEVICE_BOUND_BY_OTHER: '戒指已被其他账号绑定，请用原账号登录，或先在原账号解绑后再试',
  BOUND_TO_OTHER_USER: '戒指已被其他用户绑定，请先解除原绑定后再试',
  USER_HAS_ACTIVE_DEVICE: '当前账号已绑定其他戒指，请先解绑原戒指或确认替换设备',
  NO_ACTIVE_BINDING: '当前没有有效的绑定设备，请重新连接后再试',
  DEVICE_BIND_FAILED: '绑定失败，请稍后重试'
};

const getBleReasonCode = (error: unknown) => {
  if (!error || typeof error !== 'object') return '';
  const record = error as Record<string, any>;
  const candidate = record.reasonCode ?? record.data?.reasonCode ?? record.response?.data?.data?.reasonCode;
  return String(candidate || '')
    .trim()
    .toUpperCase();
};

export const isBluetoothSystemPermissionError = (error: unknown) =>
  /(?:openBluetoothAdapter|Bluetooth|蓝牙).*(?:system\s*permission|permission\s*denied)|system\s*permission|unauthori[sz]ed|not\s*authori[sz]ed|CBManagerStateUnauthorized/i.test(
    pickErrorMessage(error)
  );

/**
 * App 端（iOS/Android）蓝牙权限属于本应用，提示文案不能沿用“微信”口径。
 */
const isAppPlusPlatform = () => {
  try {
    const info = uni.getSystemInfoSync() as { uniPlatform?: string };
    return info.uniPlatform === 'app-plus' || info.uniPlatform === 'app';
  } catch {
    return typeof (globalThis as { plus?: unknown }).plus !== 'undefined';
  }
};

/**
 * WeChat may report a second openBluetoothAdapter call as a failure even
 * though the adapter is already usable. Callers must continue instead of
 * surfacing the raw platform message to the user.
 */
export const isBluetoothAdapterAlreadyOpenError = (error: unknown) => BLUETOOTH_ADAPTER_ALREADY_OPEN_RE.test(pickErrorMessage(error));

export const bluetoothPermissionGuide = (platform: string) => {
  const system = platform.toLowerCase();
  if (isAppPlusPlatform()) {
    if (system.includes('ios')) return t('请打开手机「设置 → 隐私与安全性 → 蓝牙」，允许「QKeer」使用蓝牙。');
    if (/ohos|harmony/.test(system)) return t('请打开手机「设置 → 应用和服务 → 应用管理 → QKeer → 权限」，允许蓝牙或附近设备权限。');
    return t('请打开手机「设置 → 应用 → 应用管理 → QKeer → 权限」，允许附近设备或蓝牙权限；若系统另有定位权限提示，请按提示允许。');
  }
  if (system.includes('ios')) return t('请打开手机「设置 → 隐私与安全 → 蓝牙 → 微信」，允许微信使用蓝牙。部分版本也可在「设置 → 应用 → 微信」中开启蓝牙。');
  if (/ohos|harmony/.test(system)) return t('请打开手机「设置 → 应用和服务 → 应用管理 → 微信 → 权限」，允许蓝牙或附近设备权限。');
  return t('请打开手机「设置 → 应用 → 应用管理 → 微信 → 权限」，允许附近设备或蓝牙权限；若系统另有定位权限提示，请按提示允许。');
};

let bluetoothPermissionPromptVisible = false;
export const showBluetoothSystemPermissionGuide = (error: unknown) => {
  if (!isBluetoothSystemPermissionError(error)) return false;
  if (bluetoothPermissionPromptVisible) return true;
  let platform = '';
  try {
    platform = String(uni.getSystemInfoSync().platform || '');
  } catch {}
  bluetoothPermissionPromptVisible = true;
  uni.hideLoading();
  uni.showModal({
    title: isAppPlusPlatform() ? t('蓝牙权限未开启') : t('微信蓝牙权限未开启'),
    content: t('{guide}\n\n不同手机菜单名称可能略有不同。确认手机蓝牙已打开，设置后返回本页，点击“重新查找”。', { guide: bluetoothPermissionGuide(platform) }),
    showCancel: true,
    cancelText: t('暂不开启'),
    confirmText: t('去设置'),
    success: (result) => {
      if (!result.confirm) return;
      const fallback = () => {
        setTimeout(
          () =>
            uni.showModal({
              title: t('请手动打开设置'),
              content: t('{guide}\n\n设置完成后返回本页，点击“重新查找”。', { guide: bluetoothPermissionGuide(platform) }),
              showCancel: false,
              confirmText: t('我知道了')
            }),
          80
        );
      };
      // System permissions belong to WeChat, not the mini-program scope settings.
      const api = typeof wx !== 'undefined' ? (wx as any) : (uni as any);
      if (typeof api.openAppAuthorizeSetting !== 'function') {
        fallback();
        return;
      }
      try {
        api.openAppAuthorizeSetting({ fail: fallback });
      } catch {
        fallback();
      }
    },
    complete: () => {
      bluetoothPermissionPromptVisible = false;
    }
  });
  return true;
};

export const formatBleErrorMessage = (error: unknown, fallback = '设备暂时无响应，请重试') => {
  const message = pickErrorMessage(error);
  const localizedFallback = localizeFallback(fallback);
  if (!message) return localizedFallback;
  if (isBluetoothSystemPermissionError(error)) {
    return isAppPlusPlatform() ? t('蓝牙权限未开启，请在系统设置中允许本应用使用蓝牙') : t('微信蓝牙权限未开启，请在手机设置中允许微信使用蓝牙');
  }

  const reasonCode = getBleReasonCode(error) || message.toUpperCase();
  const reasonMessage = BIND_REASON_CODE_MESSAGES[reasonCode];
  if (reasonMessage) return t(reasonMessage);

  const errorCode = getBleErrorCode(error);
  if (errorCode === '112' || BLUETOOTH_PRIVACY_RE.test(message)) {
    return t(BLUETOOTH_PRIVACY_ERROR_HINT);
  }

  if (DEVICE_STATE_CHANGED_RE.test(message)) {
    return t('设备状态已变化，请重新搜索后再连接');
  }

  if (NETWORK_ERROR_RE.test(message)) {
    if (/^网络/.test(message)) return t(message);
    if (NETWORK_TIMEOUT_RE.test(message)) return t('网络请求超时，请稍后重试');
    return t('网络连接异常，请稍后重试');
  }

  if (BLE_ALREADY_CONNECTED_RE.test(message)) {
    return t('设备已连接，请勿重复连接');
  }

  if (isBluetoothAdapterAlreadyOpenError(error)) {
    return t('蓝牙已开启');
  }

  if (BLE_UNAVAILABLE_RE.test(message)) {
    return t('蓝牙未打开或不可用，请打开手机蓝牙后重试');
  }

  // 建链阶段的超时/拒绝与"命令发出后无回包"是两回事。建链失败最常见的真实
  // 原因是戒指正被另一台手机上的 App/小程序连着（BLE 同一时刻只接受一个中心）。
  if (BLE_CREATE_CONNECTION_RE.test(message) || /连接超时/.test(message)) {
    return BLE_TIMEOUT_RE.test(message)
      ? t('连接超时，戒指可能正被其他设备连接或距离过远，请先断开其他设备的连接后重试')
      : t('戒指连接失败，可能正被其他设备连接，请先断开其他设备后重试');
  }

  if (BLE_TIMEOUT_RE.test(message)) {
    return t('设备命令已发出但未收到回包，请靠近戒指后重试');
  }

  if (BLE_INTERNAL_RE.test(message)) {
    return t('设备通信参数协商失败，请重连后重试');
  }

  if (PERMISSION_DENIED_RE.test(message)) {
    return t('操作权限未开启，请在系统设置中允许后重试');
  }

  if (DEVICE_NOT_FOUND_RE.test(message)) {
    return t('未找到设备，请重新搜索后重试');
  }

  if (SERVICE_NOT_READY_RE.test(message)) {
    return t('设备服务未就绪，戒指可能正被其他设备占用，请断开其他连接后重试');
  }

  if (CONNECTION_FAILED_RE.test(message)) {
    return t('设备连接失败，请靠近戒指后重试');
  }

  if (INVALID_PARAMETER_RE.test(message)) {
    return t('提交的信息无效，请检查后重试');
  }

  return hasUntranslatedEnglish(message) ? localizedFallback : message;
};

export const isExpectedBleRuntimeError = (error: unknown) => {
  const message = pickErrorMessage(error);
  return Boolean(message && (EXPECTED_BLE_RUNTIME_RE.test(message) || isBluetoothAdapterAlreadyOpenError(error)));
};

export const getBleRuntimeLogMessage = (error: unknown, fallback?: string) => {
  return formatBleErrorMessage(error, fallback);
};

const pickErrorMessage = (error: unknown): string => {
  if (typeof error === 'string') return normalizeMessage(error);
  if (error instanceof Error) return normalizeMessage(error.message);
  if (!error || typeof error !== 'object') return '';

  const record = error as Record<string, any>;
  const candidates = [
    record.message,
    record.msg,
    record.rawMsg,
    record.rawError,
    record.errMsg,
    record.errmsg,
    record.errorMessage,
    record.data?.message,
    record.data?.msg,
    record.response?.data?.message,
    record.response?.data?.msg
  ];

  for (const candidate of candidates) {
    const message = normalizeMessage(candidate);
    if (message) return message;
  }

  try {
    return normalizeMessage(JSON.stringify(record));
  } catch {
    return '';
  }
};

const getBleErrorCode = (error: unknown) => {
  if (!error || typeof error !== 'object') return '';
  const record = error as Record<string, any>;
  return String(record.errno ?? record.errCode ?? record.code ?? record.rawError?.errno ?? record.rawError?.errCode ?? '').trim();
};

const normalizeMessage = (value: unknown): string => {
  if (value == null) return '';
  const message = String(value).trim();
  if (EMPTY_MESSAGES.has(message)) return '';
  return message;
};

const hasUntranslatedEnglish = (message: string) => {
  const withoutAllowedTerms = message.replace(USER_FACING_ALLOWED_ENGLISH_RE, '');
  return /[A-Za-z]{2,}/.test(withoutAllowedTerms);
};

const localizeFallback = (fallback: string) => {
  const normalized = normalizeMessage(fallback);
  if (!normalized || hasUntranslatedEnglish(normalized)) {
    return t('操作未完成，请稍后重试');
  }
  return t(normalized);
};
