import { t } from '@/i18n';

export function syncStatus(matched: boolean, connected: unknown, history: unknown, upload: unknown) {
  if (!matched) {
    return {
      failed: false,
      connection: t('尚未核对当前设备'),
      reading: t('尚未确认'),
      uploading: t('尚未确认')
    };
  }
  const reading =
    history === 'failed'
      ? t('读取失败')
      : history === 'success' || history === 'completed'
        ? t('本机读取已结束')
        : history === 'filtered'
          ? t('本次范围没有返回记录')
          : typeof history === 'string' && ['pending', 'requested', 'ready', 'file_list', 'uploading', 'last_package'].includes(history)
            ? t('正在读取')
            : t('尚未确认');
  const uploading = upload === 'failed' ? t('上传失败') : upload === 'uploading' ? t('正在上传') : upload === 'success' ? t('本机上传已结束，云端处理待核对') : t('尚未确认');
  const connection = connected === true ? t('已连接') : connected === false ? t('当前未连接') : t('连接状态尚未确认');
  return { failed: history === 'failed' || upload === 'failed', connection, reading, uploading };
}
