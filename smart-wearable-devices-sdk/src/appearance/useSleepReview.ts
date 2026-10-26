import { getCurrentScope, onScopeDispose, ref, watch } from 'vue';
import { getSleepOverview, getSleepSegment } from '@/common/api/homeDetail';
import { useUserStore } from '@/stores/user';
import { useRingStore } from '@/stores';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { isSuspiciousRwSleepRecord } from '@/utils/sleepDataQuality';
import { reviewDates, validReviewMinutes, type SleepReviewRow } from './sleepReview';

export const useSleepReview = (date: () => string) => {
  const user = useUserStore();
  const ring = useRingStore();
  const rows = ref<SleepReviewRow[]>([]);
  const loading = ref(false);
  const error = ref('');
  const key = () => JSON.stringify([user.userInfo?.id, user.token, date()]);
  const unwrap = (value: any) => value?.data ?? value?.result ?? value ?? {};
  let version = 0;
  let owner = '';
  let disposed = false;
  let pending: { key: string; promise: Promise<void> } | null = null;
  const load = (): Promise<void> => {
    if (disposed) return Promise.resolve();
    const requestKey = key();
    if (!user.token) { version += 1; pending = null; rows.value = []; loading.value = false; error.value = '登录后查看睡眠趋势'; return Promise.resolve(); }
    if (pending?.key === requestKey) return pending.promise;
    if (owner !== requestKey) rows.value = [];
    owner = requestKey;
    const id = ++version;
    const dates = reviewDates(date());
    const protocol = resolveRingProtocol(ring.boundDevice || ring.deviceInfo || user.deviceInfo || {});
    loading.value = true; error.value = '';
    const promise = (async () => {
      const result: SleepReviewRow[] = [];
      for (let offset = 0; offset < dates.length; offset += 2) {
        if (disposed || id !== version || key() !== requestKey) return;
        const chunk = await Promise.all(dates.slice(offset, offset + 2).map(async day => {
          const config = { custom: { toast: false, catch: true } };
          const [overview, segment] = await Promise.allSettled([
            Promise.resolve().then(() => getSleepOverview({ date: day }, config)),
            Promise.resolve().then(() => getSleepSegment({ date: day }, config))
          ]);
          const record = overview.status === 'fulfilled' ? unwrap(overview.value) : {};
          const data = segment.status === 'fulfilled' ? unwrap(segment.value) : {};
          const suspect = isSuspiciousRwSleepRecord({ protocol, durationMinutes: record.sleepDuration, awakeCount: record.awakeCount });
          return { date: day, minutes: suspect ? null : validReviewMinutes(record.sleepDuration), start: String(data.startTime || ''), end: String(data.endTime || ''), failed: overview.status === 'rejected', intervalFailed: segment.status === 'rejected' };
        }));
        if (disposed || id !== version || key() !== requestKey) return;
        result.push(...chunk);
      }
      rows.value = result;
      if (result.some(row => row.failed || row.intervalFailed)) error.value = '部分记录或时段加载失败，点击重试；平均值仅依据已加载的有效睡眠记录';
    })().finally(() => { if (id === version) { loading.value = false; pending = null; } });
    pending = { key: requestKey, promise };
    return promise;
  };
  watch([date, () => JSON.stringify([user.userInfo?.id, user.token])], () => {
    version += 1; pending = null; owner = ''; rows.value = []; error.value = '';
    void load();
  }, { flush: 'sync' });
  if (getCurrentScope()) onScopeDispose(() => { disposed = true; version += 1; pending = null; });
  return { rows, loading, error, load };
};
