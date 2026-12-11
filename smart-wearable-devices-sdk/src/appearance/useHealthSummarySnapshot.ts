import { getCurrentScope, onScopeDispose, ref, watch } from 'vue';
import { getHealthSummary } from '@/common/api/heatlthSummary';
import { useUserStore } from '@/stores/user';
import type { HabitAnalysisData } from '@/types/api/healthSummary';
import { localDate } from './useBodyRecords';
import { t } from '@/i18n';

const CACHE_MAX_AGE_MS = 5 * 60 * 1000;
/** A cache is a dated, bounded fallback, not an alternate scoring source. */
export const useHealthSummarySnapshot = () => {
  const user = useUserStore();
  const summary = ref<HabitAnalysisData>();
  const loading = ref(false);
  const error = ref('');
  const updatedAt = ref(0);
  const account = () => String(user.userInfo?.id || (user.userInfo as any)?.userId || (user.userInfo as any)?.user_id || '');
  const identity = () => JSON.stringify([account(), user.token, localDate()]);
  // One bounded slot per account; the envelope's day rejects yesterday's data.
  const cacheKey = () => `qkeer:health-summary:v2:${account()}`;
  let owner = identity();
  let version = 0;
  let disposed = false;
  let pending: { key: string; promise: Promise<boolean> } | null = null;
  const reset = () => { summary.value = undefined; updatedAt.value = 0; error.value = ''; };
  const restore = () => {
    if (!user.token || !account()) return;
    try {
      const cached = uni.getStorageSync(cacheKey());
      const age = Date.now() - Number(cached?.savedAt);
      if (cached?.day === localDate() && cached?.userId === account() && age >= 0 && age <= CACHE_MAX_AGE_MS && cached?.summary && typeof cached.summary === 'object') {
        summary.value = cached.summary; updatedAt.value = Number(cached.savedAt);
      }
    } catch { /* A missing or unavailable cache never becomes a zero score. */ }
  };
  restore();
  const load = (): Promise<boolean> => {
    const requestKey = identity();
    if (disposed) return Promise.resolve(false);
    if (!user.token || !account()) { version += 1; pending = null; reset(); loading.value = false; return Promise.resolve(false); }
    if (pending?.key === requestKey) return pending.promise;
    if (owner !== requestKey) { reset(); restore(); owner = requestKey; }
    const request = ++version;
    const targetKey = cacheKey(), userId = account(), day = localDate();
    loading.value = true; error.value = '';
    const promise = Promise.resolve().then(() => getHealthSummary({}, { custom: { toast: false, catch: true } })).then(data => {
      if (disposed || request !== version || identity() !== requestKey) return false;
      summary.value = data; updatedAt.value = Date.now();
      try { uni.setStorageSync(targetKey, { userId, day, savedAt: updatedAt.value, summary: data }); } catch { /* HTTP result remains usable. */ }
      return true;
    }).catch(() => {
      if (!disposed && request === version && identity() === requestKey) {
        error.value = summary.value ? t('报告更新失败，仍显示下方时间已加载的记录，点击重试') : t('生活习惯报告暂未加载，点击重试');
      }
      return false;
    }).finally(() => { if (request === version) { loading.value = false; pending = null; } });
    pending = { key: requestKey, promise };
    return promise;
  };
  watch(() => JSON.stringify([account(), user.token]), () => {
    version += 1; pending = null; reset(); owner = identity(); restore();
    void load();
  }, { flush: 'sync' });
  if (getCurrentScope()) onScopeDispose(() => { disposed = true; version += 1; pending = null; });
  return { summary, loading, error, updatedAt, load };
};
