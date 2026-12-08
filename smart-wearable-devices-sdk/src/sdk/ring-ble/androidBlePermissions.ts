import { appendRingDiagnosticLog } from '@/utils/ringDiagnosticLog';

/**
 * Android 端 BLE 运行时权限的统一入口。
 *
 * **为什么 App 必须自己申请：** 小程序跑在微信宿主里，`BLUETOOTH_SCAN` / `BLUETOOTH_CONNECT` /
 * `ACCESS_FINE_LOCATION` 是**微信**持有的权限，小程序侧什么都不用做就能扫描；打包成独立 App 之后，
 * 这些权限归我们自己的 APK 所有，不申请就等于没授予。而 Android 12+ 在缺权限时
 * `openBluetoothAdapter` / `startBluetoothDevicesDiscovery` 既不报错也不走 fail 回调，
 * 只是永远返回空列表 —— 故障完全外显不出来，表现就是「扫描列表里什么都没有」。
 *
 * **所有**扫描/连接路径都必须先过这里。历史上只有 `rw/adapter.ts` 一家申请，而
 * 「未绑定设备时的首次扫描」走的是 legacy adapter（见 `composables/useRingBleSdk.ts`：
 * `if (!deviceInfo.value.deviceId) return startScanWithProtocol('legacy', input)`），
 * 于是 App 端第一次进「添加设备」永远搜不到戒指，而且因为申请代码在 rw 那边，
 * 连一句提示都不会弹 —— 症状与「扫描功能整个坏掉」完全一样。
 */

/** Android 12（API 31）起改用 BLUETOOTH_SCAN / BLUETOOTH_CONNECT；之前版本只需定位权限。 */
const ANDROID_12_API_LEVEL = 31;
const ANDROID_PERMISSION_GRANTED = 0;
/**
 * 权限回调在部分机型上可能很晚才到（甚至用户读完说明才点允许）。这里不能用短超时
 * 直接放行，否则扫描会在授权完成前启动，Android 12+ 会静默返回空列表。
 */
const ANDROID_PERMISSION_REQUEST_TIMEOUT_MS = 30000;

const ANDROID_BLUETOOTH_PERMISSIONS = ['android.permission.BLUETOOTH_SCAN', 'android.permission.BLUETOOTH_CONNECT'];
const ANDROID_LOCATION_PERMISSIONS = ['android.permission.ACCESS_FINE_LOCATION', 'android.permission.ACCESS_COARSE_LOCATION'];
/** 兼容导出：旧调用方若需要完整数组，仍可拿到 Android 12+ 的集合。 */
export const ANDROID_BLE_RUNTIME_PERMISSIONS = [...ANDROID_BLUETOOTH_PERMISSIONS, ...ANDROID_LOCATION_PERMISSIONS];

const DIAGNOSTIC_SOURCE = 'ANDROID BLE';

interface AndroidPermissionRequestResult {
  granted?: string[];
  deniedPresent?: string[];
  deniedAlways?: string[];
}

type PlusAndroid = {
  requestPermissions?: (permissions: string[], success?: (result?: AndroidPermissionRequestResult) => void, error?: () => void) => void;
  invoke?: (...args: any[]) => any;
  importClass?: (className: string) => any;
  runtimeMainActivity?: () => any;
};

const getPlusAndroid = (): PlusAndroid | undefined => (globalThis as typeof globalThis & { plus?: { android?: PlusAndroid } }).plus?.android;

type AndroidLocationServiceState = 'unknown' | 'disabled' | 'enabled';

/**
 * `manifest.json` 的 `permissions` 里**不能**给 BLUETOOTH_SCAN 加
 * `android:usesPermissionFlags="neverForLocation"`：打包器会自动注入一条同名的普通声明，
 * 两份同名但属性不同的 `<uses-permission>` 合不进同一个生成文件，云打包会直接失败
 * （`duplicated with element declared at AndroidManifest.xml`）。
 *
 * 少了这个标记，Android 12+ 会把 BLE 扫描结果当作「可推导位置」，于是要求「已授予定位权限」
 * **且**「手机定位服务处于开启状态」，否则同样是「不报错、永远空列表」。
 * 定位权限的申请由本模块负责，这里只把「定位服务没开」这个剩下的隐形原因暴露出来。
 */
const inspectAndroidLocationService = (): AndroidLocationServiceState => {
  // #ifdef APP-PLUS
  try {
    const android = getPlusAndroid();
    const activity = android?.runtimeMainActivity?.();
    if (typeof android?.invoke === 'function' && activity) {
      const manager = android.invoke(activity, 'getSystemService', 'location');
      if (manager) {
        const enabled = android.invoke(manager, 'isLocationEnabled');
        // 拿不到布尔值一律按「未知」处理，避免误报吓人
        if (enabled === true) return 'enabled';
        if (enabled === false) return 'disabled';
      }
    }
  } catch {
    // 反射失败只意味着查不到状态，不能影响扫描
  }
  // #endif
  return 'unknown';
};

const resolveAndroidSdkInt = (): number => {
  // #ifdef APP-PLUS
  try {
    const android = getPlusAndroid();
    const version = android?.importClass?.('android.os.Build$VERSION');
    const sdkInt = Number(version?.SDK_INT);
    if (Number.isFinite(sdkInt) && sdkInt > 0) return sdkInt;
  } catch {
    // 反射失败时用系统版本号兜底
  }
  try {
    // Android 12 = API 31；低版本只需定位权限，避免请求不存在的 BLUETOOTH_SCAN。
    const osVersion = Number.parseInt(`${uni.getSystemInfoSync().osVersion || ''}`, 10);
    if (Number.isFinite(osVersion) && osVersion > 0) {
      return osVersion >= 12 ? ANDROID_12_API_LEVEL : 30;
    }
  } catch {
    // 取不到版本号时按新版权限模型处理（manifest 已显式 targetSdkVersion 34）
  }
  // #endif
  return ANDROID_12_API_LEVEL;
};

/** Android 12+ 才需要扫描/连接权限；旧版本用定位权限放行 BLE 扫描。 */
const resolveRequiredPermissions = (sdkInt: number): string[] => {
  if (sdkInt >= ANDROID_12_API_LEVEL) return [...ANDROID_BLUETOOTH_PERMISSIONS, ...ANDROID_LOCATION_PERMISSIONS];
  return [...ANDROID_LOCATION_PERMISSIONS];
};

const isAndroidPermissionGranted = (permission: string): boolean => {
  // #ifdef APP-PLUS
  try {
    const android = getPlusAndroid();
    const activity = android?.runtimeMainActivity?.();
    if (typeof android?.invoke === 'function' && activity) {
      return android.invoke(activity, 'checkSelfPermission', permission) === ANDROID_PERMISSION_GRANTED;
    }
  } catch {
    // 反射失败按未授予处理，交由 requestPermissions 再走一次
  }
  // #endif
  return false;
};

const reportLocationServiceIfNeeded = () => {
  const locationState = inspectAndroidLocationService();
  appendRingDiagnosticLog(DIAGNOSTIC_SOURCE, 'android-location-service-state', { state: locationState });
  if (locationState === 'disabled') {
    uni.showToast({ title: '请打开手机定位服务，否则搜不到设备', icon: 'none', duration: 3000 });
  }
};

/**
 * 权限被拒时 Android 12+ 会静默返回空扫描结果，用户看到的只是「搜索不到设备」，
 * 完全看不出原因；所以拒绝必须提示出来，否则故障不可见。
 *
 * @returns 权限是否齐全
 */
const reportAndroidBlePermissionResult = (result: AndroidPermissionRequestResult | undefined, required: string[]): boolean => {
  if (!result) return false;
  const granted = Array.isArray(result.granted) ? result.granted : [];
  const missing = required.filter((item) => !granted.includes(item));
  if (!missing.length) {
    appendRingDiagnosticLog(DIAGNOSTIC_SOURCE, 'android-ble-permission-granted', { granted });
    reportLocationServiceIfNeeded();
    return true;
  }
  const deniedAlways = Array.isArray(result.deniedAlways) ? result.deniedAlways : [];
  appendRingDiagnosticLog(DIAGNOSTIC_SOURCE, 'android-ble-permission-denied', { missing, deniedAlways });
  const missingBluetooth = missing.some((item) => ANDROID_BLUETOOTH_PERMISSIONS.includes(item));
  const message = deniedAlways.length
    ? '蓝牙权限已被永久拒绝，请在系统设置中开启后重试'
    : missingBluetooth
      ? '需要蓝牙权限才能搜索设备，请允许后重试'
      : '需要定位权限才能搜索蓝牙设备，请允许后重试';
  uni.showToast({ title: message, icon: 'none', duration: 3000 });
  return false;
};

/** 申请 Android BLE 运行时权限。非 App 平台（含小程序）直接放行。 */
export const ensureAndroidBleRuntimePermissions = (): Promise<void> => {
  // #ifdef APP-PLUS
  let platform = '';
  try {
    platform = uni.getSystemInfoSync().platform;
  } catch {
    // 无法确认平台时放行，交给 openBluetoothAdapter 报错
  }
  if (platform === 'android') {
    const required = resolveRequiredPermissions(resolveAndroidSdkInt());
    // 已授权时不要再等回调：部分机型对已授予的权限不触发 requestPermissions 回调。
    if (required.every(isAndroidPermissionGranted)) {
      appendRingDiagnosticLog(DIAGNOSTIC_SOURCE, 'android-ble-permission-already-granted', { required });
      reportLocationServiceIfNeeded();
      return Promise.resolve();
    }

    const requestPermissions = getPlusAndroid()?.requestPermissions;
    if (typeof requestPermissions === 'function') {
      return new Promise<void>((resolve) => {
        let settled = false;
        const finish = () => {
          if (settled) return;
          settled = true;
          resolve();
        };
        // 超时只作为兜底：重新检查系统授权状态并提示，避免用户没点按钮时流程永久卡住。
        const timeoutTimer = setTimeout(() => {
          if (settled) return;
          const grantedNow = required.filter(isAndroidPermissionGranted);
          appendRingDiagnosticLog(DIAGNOSTIC_SOURCE, 'android-ble-permission-timeout', {
            required,
            granted: grantedNow,
            elapsedMs: ANDROID_PERMISSION_REQUEST_TIMEOUT_MS
          });
          if (grantedNow.length === required.length) {
            reportLocationServiceIfNeeded();
          } else {
            uni.showToast({ title: '需要蓝牙/定位权限才能搜索设备，请在系统设置中开启后重试', icon: 'none', duration: 3000 });
          }
          finish();
        }, ANDROID_PERMISSION_REQUEST_TIMEOUT_MS);

        const handleResult = (result?: AndroidPermissionRequestResult) => {
          reportAndroidBlePermissionResult(result, required);
          clearTimeout(timeoutTimer);
          finish();
        };
        try {
          requestPermissions(required, handleResult, () => handleResult());
        } catch {
          clearTimeout(timeoutTimer);
          finish();
        }
      });
    }
  }
  // #endif
  return Promise.resolve();
};
