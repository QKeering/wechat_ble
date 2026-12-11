import { computed, onScopeDispose, ref, watch } from 'vue';
import { t } from '@/i18n';
import { useUserStore } from '@/stores/user';
import { getMetabolicCapabilities, getMetabolicOverview, getMetabolicReport, MetabolicApiError, type MetabolicCapabilities, type MetabolicOverview } from '@/api/metabolic';
import { canReadMetabolic, hasMetabolicAccess, isMetabolicReportReadable } from '@/utils/metabolicDisplay';

/** Memory-only, session-owned results; capabilities must precede health reads. */
export const useMetabolicObservation = (includeReport = true, selectedId: () => string = () => '') => {
  const user = useUserStore();
  const capabilities = ref<MetabolicCapabilities | null>(null);
  const overview = ref<MetabolicOverview | null>(null);
  const loading = ref(false);
  const error = ref('');
  const requestId = ref('');
  let version = 0, disposed = false;
  let pending: { owner: string; promise: Promise<void> } | null = null;
  const session = () => JSON.stringify([user.userInfo?.id, user.token, selectedId()]);
  const clear = () => { capabilities.value = null; overview.value = null; error.value = ''; requestId.value = ''; };
  const load = () => {
    if (disposed) return Promise.resolve();
    if (!user.token) { ++version; pending = null; clear(); loading.value = false; return Promise.resolve(); }
    const owner = session();
    if (pending?.owner === owner) return pending.promise;
    const current = ++version;
    clear(); loading.value = true;
    const valid = () => !disposed && current === version && session() === owner;
    const promise = Promise.resolve().then(() => valid() ? getMetabolicCapabilities() : null).then(async cap => {
      if (!valid() || !cap) return;
      capabilities.value = cap;
      if (!includeReport || !canReadMetabolic(cap)) return;
      const result = selectedId() ? await getMetabolicReport(selectedId()) : await getMetabolicOverview();
      if (!valid()) return;
      requestId.value = result.requestId || '';
      // Fail closed for revoked/unknown states even if a stale report is attached.
      overview.value = isMetabolicReportReadable(result, cap) ? result : { state: result.state === 'ready' ? 'unavailable' : result.state, report: null };
    }).catch(e => {
      if (!valid()) return;
      overview.value = null;
      if (e instanceof MetabolicApiError && [401, 403].includes(e.status)) capabilities.value = null;
      error.value = e instanceof Error ? e.message : t('暂时无法获取状态');
      requestId.value = e instanceof MetabolicApiError ? e.requestId : '';
    }).finally(() => { if (valid()) { loading.value = false; pending = null; } });
    pending = { owner, promise };
    return promise;
  };
  watch(session, () => { ++version; pending = null; clear(); loading.value = false; void load(); }, { flush: 'sync' });
  onScopeDispose(() => { disposed = true; ++version; pending = null; clear(); });
  return { capabilities, overview, loading, error, requestId, load, user,
    accessible: computed(() => hasMetabolicAccess(capabilities.value)),
    readable: computed(() => canReadMetabolic(capabilities.value)) };
};
