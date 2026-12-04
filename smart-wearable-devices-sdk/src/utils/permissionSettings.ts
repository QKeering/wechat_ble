/**
 * 打开当前应用的权限设置入口：App 端跳到系统设置页，小程序走授权设置页。
 * 仅在用户拒绝过相机/相册等权限后调用。
 */
export const openPermissionSettings = (): void => {
  // #ifdef APP-PLUS
  // uni-app 官方 API 直接打开本应用的授权设置页，iOS/Android 都可用；
  // 老版本基座没有该 API 时再走平台兜底。
  const appApi = uni as any;
  if (typeof appApi.openAppAuthorizeSetting === 'function') {
    try {
      appApi.openAppAuthorizeSetting({ fail: () => undefined });
      return;
    } catch {
      // 继续走下面的平台兜底
    }
  }
  try {
    if (typeof plus !== 'undefined' && plus.os?.name === 'Android') {
      // `app-settings:` 是 iOS 专用 scheme，Android 上会直接抛错；
      // 用 Intent 打开本应用的系统详情页，用户才能看到权限开关。
      const Intent = plus.android.importClass('android.content.Intent') as any;
      const Uri = plus.android.importClass('android.net.Uri') as any;
      const main = plus.android.runtimeMainActivity() as any;
      const intent = new Intent('android.settings.APPLICATION_DETAILS_SETTINGS');
      intent.setData(Uri.fromParts('package', String(main.getPackageName()), null));
      main.startActivity(intent);
      return;
    }
    plus.runtime.openURL('app-settings:');
    return;
  } catch {
    // 系统设置打不开时保持静默，调用方已经给过提示
  }
  // #endif

  // #ifndef APP-PLUS
  uni.openSetting();
  // #endif
};
