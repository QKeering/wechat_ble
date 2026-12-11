// Mutation and PDF flows belong to the metabolic subpackage, not the main tab bundle.
import { computed, onScopeDispose, ref, watch, type Ref } from 'vue';
import { t } from '@/i18n';
import { useUserStore } from '@/stores/user';
import { createMetabolicAssessment, getMetabolicPreparation, getMetabolicRequest, revokeMetabolicConsent,
  metabolicPdfUrl, MetabolicApiError, type MetabolicCapabilities, type MetabolicOperation, type MetabolicPreparation } from '@/api/metabolic';
import { hasMetabolicAccess } from '@/utils/metabolicDisplay';

export const useMetabolicActions = (cap: Ref<MetabolicCapabilities | null>, refresh: () => Promise<void>, clearReport: () => void) => {
  const user = useUserStore();
  const busy = ref(false), message = ref('');
  const preparation = ref<MetabolicPreparation | null>(null);
  const pending = ref<{ operationKey: string; requestId?: string; retryable?: boolean } | null>(null);
  let activeKind = String(cap.value?.dataKind || '');
  const session = () => JSON.stringify([user.userInfo?.id, user.token, activeKind]);
  const storageKey = () => user.userInfo?.id && ['real', 'synthetic'].includes(String(cap.value?.dataKind))
    ? `qkeer:metabolic-operation:${user.userInfo.id}:${cap.value?.dataKind}` : '';
  let disposed = false;
  const files = new Set<string>();
  const removeFile = (filePath: string) => { files.delete(filePath); try { uni.getFileSystemManager().unlink({ filePath, fail: () => {} }); } catch {} };
  const removeFiles = () => {
    for (const filePath of files) { try { uni.getFileSystemManager().unlink({ filePath, fail: () => {} }); } catch {} }
    files.clear();
  };
  const restore = () => {
    if (!user.token || !storageKey()) { pending.value = null; return; }
    const item = uni.getStorageSync(storageKey());
    pending.value = item && typeof item.operationKey === 'string' && /^[A-Za-z0-9_-]{8,100}$/.test(item.operationKey)
      ? { operationKey: item.operationKey, requestId: typeof item.requestId === 'string' ? item.requestId : undefined, retryable: typeof item.retryable === 'boolean' ? item.retryable : undefined } : null;
  };
  const allowed = (action: string) => hasMetabolicAccess(cap.value) && cap.value?.consentState === 'granted' && Array.isArray(cap.value.allowedActions) && cap.value.allowedActions.includes(action);
  const store = () => { const key = storageKey(); if (!key) return; if (pending.value) uni.setStorageSync(key, pending.value); else uni.removeStorageSync(key); };
  const run = async (action: () => Promise<void>) => {
    if (busy.value || disposed) return;
    const owner = session(); busy.value = true; message.value = '';
    try { await action(); }
    catch (e) { if (!disposed && owner === session()) {
      message.value = e instanceof Error ? e.message : t('操作暂未完成，请重试');
      if (e instanceof MetabolicApiError && e.status === 403) { clearReport(); await refresh(); }
    } }
    finally { if (!disposed && owner === session()) busy.value = false; }
  };
  const prepare = () => run(async () => {
    if (!allowed('prepare')) return;
    const owner = session();
    const result = await getMetabolicPreparation();
    if (!disposed && owner === session()) preparation.value = result;
  });
  const apply = async (result: MetabolicOperation) => {
    if (pending.value && result.requestId?.startsWith('metreq-')) pending.value.requestId = result.requestId;
    if (pending.value) pending.value.retryable = result.retryable;
    if (result.state === 'succeeded') { pending.value = null; message.value = t('观察记录已生成'); }
    else if (result.state === 'cancelled') { pending.value = null; message.value = t('授权已变化，本次操作已停止'); }
    else message.value = result.state === 'action_required' ? t('本次请求需要核查，请联系支持；不会自动新建评估') : t('结果暂未确认，可查询或继续本次请求');
    store();
    await refresh();
  };
  const assess = (retry = false) => run(async () => {
    if (!allowed('assess')) return;
    if (!retry && (pending.value || !preparation.value?.canAssess)) return;
    if (retry && pending.value?.retryable === false) return;
    if (!pending.value) pending.value = { operationKey: `met-${Date.now()}-${Math.random().toString(36).slice(2, 12)}` };
    store(); // Persist only operation identifiers, never health data or tokens.
    const owner = session(), key = pending.value.operationKey;
    const result = await createMetabolicAssessment(key);
    if (!disposed && owner === session()) await apply(result);
  });
  const recover = () => run(async () => {
    if (!allowed('assess') || !pending.value?.requestId) return;
    const owner = session();
    const result = await getMetabolicRequest(pending.value.requestId);
    if (!disposed && owner === session()) await apply(result);
  });
  const revoke = async () => {
    if (busy.value || disposed) return;
    const owner = session();
    const confirmed = await new Promise<boolean>(resolve => uni.showModal({ title: t('撤回代谢数据授权'),
      content: t('撤回后停止代谢资料上传与评估，相关资料和报告将失效。已另存或转发的文件无法召回。是否确认撤回？'),
      success: result => resolve(result.confirm), fail: () => resolve(false) }));
    if (!confirmed || disposed || owner !== session()) return;
    await run(async () => {
      clearReport(); removeFiles(); preparation.value = null;
      const result = await revokeMetabolicConsent();
      if (disposed || owner !== session()) return;
      pending.value = null; store();
      message.value = result.state === 'succeeded' ? t('授权已撤回') : t('撤回正在处理中，相关记录暂不展示，请稍后重试确认');
      await refresh();
    });
  };
  const download = (assessmentId: string) => run(async () => {
    if (!allowed('pdf') || !assessmentId) return;
    const owner = session(), token = user.token;
    const filePath = await new Promise<string>((resolve, reject) => uni.downloadFile({
      url: metabolicPdfUrl(assessmentId), header: { Authorization: token, token }, timeout: 90000,
      success: result => {
        if (result.tempFilePath) files.add(result.tempFilePath);
        if (result.statusCode !== 200 || !result.tempFilePath) { if (result.tempFilePath) removeFile(result.tempFilePath); reject(new MetabolicApiError(result.statusCode === 403 ? t('报告授权已失效，请重新确认状态') : t('报告下载失败，评估记录仍然保留'), result.statusCode)); return; }
        if (disposed || owner !== session()) { removeFile(result.tempFilePath); reject(new Error(t('账号已变化'))); return; }
        const file = result.tempFilePath;
        uni.getFileSystemManager().readFile({ filePath: file, position: 0, length: 5,
          success: result => {
            const signature = typeof result.data === 'string' ? result.data : String.fromCharCode(...new Uint8Array(result.data));
            if (signature !== '%PDF-') { removeFile(file); reject(new Error(t('报告文件格式无效'))); return; }
            resolve(file);
          }, fail: () => { removeFile(file); reject(new Error(t('无法读取报告文件'))); }
        });
      }, fail: () => reject(new Error(t('报告下载失败，请稍后重试，评估记录仍然保留')))
    }));
    if (disposed || owner !== session()) { removeFile(filePath); return; }
    await new Promise<void>((resolve, reject) => uni.openDocument({ filePath, fileType: 'pdf', showMenu: false,
      success: () => resolve(), fail: () => reject(new Error(t('无法打开PDF，请更新微信后重试'))) }));
  });
  watch(session, () => { pending.value = null; preparation.value = null; busy.value = false; message.value = ''; removeFiles(); restore(); }, { flush: 'sync' });
  watch(() => cap.value?.dataKind, kind => {
    if (!kind) return;
    if (kind !== activeKind) { activeKind = kind; preparation.value = null; pending.value = null; busy.value = false; message.value = ''; removeFiles(); }
    restore();
  }, { flush: 'sync' });
  onScopeDispose(() => { disposed = true; removeFiles(); });
  return { busy, message, preparation, pending, restore, prepare, assess, recover, revoke, download,
    canAssess: computed(() => allowed('assess') && preparation.value?.canAssess === true && !pending.value),
    canPdf: computed(() => allowed('pdf')) };
};
