import { t } from '@/i18n';

declare const wx: any;

/** Native callback API: do not depend on host-specific uni.showModal Promise wrapping. */
export const confirmWechatAccountSwitch = (oldPhone: string, newPhone: string,
  report: (event: string) => void = () => {}) => new Promise<boolean>((resolve, reject) => {
  const api = typeof wx !== 'undefined' && typeof wx.showModal === 'function' ? wx : uni;
  let settled = false;
  const finish = (confirmed: boolean, error?: Error) => {
    if (settled) return;
    settled = true;
    clearTimeout(timer);
    report(error ? 'switch-modal-failed' : confirmed ? 'switch-modal-confirmed' : 'switch-modal-cancelled');
    if (error) reject(error); else resolve(confirmed);
  };
  const timer = setTimeout(() => finish(false, new Error(t('确认已超时，请重新点击快捷登录'))), 120000);
  // Let the loading overlay finish closing before displaying the native dialog.
  setTimeout(() => {
    if (settled) return;
    report('switch-modal-open');
    try {
      api.showModal({
        title: t('确认切换账号'),
        content: t('当前微信原关联 {oldPhone}，本次授权手机号为 {newPhone}。确认切换？原账号的设备和健康数据不会迁移或合并。', { oldPhone, newPhone }),
        confirmText: t('确认切换'), cancelText: t('取消'),
        success: (result: { confirm?: boolean }) => finish(result.confirm === true),
        fail: () => finish(false, new Error(t('确认窗口打开失败，请重新尝试')))
      });
    } catch {
      finish(false, new Error(t('确认窗口打开失败，请重新尝试')));
    }
  }, 100);
});
