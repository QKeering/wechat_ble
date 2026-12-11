import { getCurrentScope, onScopeDispose, ref, watch } from 'vue';
import { getSleepOverview, getSleepSegment } from '@/common/api/homeDetail';
import { useUserStore } from '@/stores/user';
import { useRingStore } from '@/stores';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { isSuspiciousRwSleepRecord } from '@/utils/sleepDataQuality';
import { reviewDates, validReviewMinutes, type SleepReviewRow } from './sleepReview';
import { t } from '@/i18n';

export const useSleepReview = (date: () => string, days: () => number = () => 7) => {
  const user = useUserStore();
  const ring = useRingStore();
  const rows = ref<SleepReviewRow[]>([]);
  const loading = ref(false);
  const error = ref('');
  const key = () => JSON.stringify([user.userInfo?.id, user.token, date(), days()]);
  const unwrap = (value: any) => {
    if (!value || typeof value !== 'object' || Array.isArray(value) || ('code' in value && ![0,200].includes(value.code))) throw new Error(t('睡眠记录返回异常'));
    const record = 'data' in value ? value.data : 'result' in value ? value.result : value;
    if (!record || typeof record !== 'object' || Array.isArray(record)) throw new Error(t('睡眠记录返回异常'));
    return record;
  };
  let version = 0;
  let owner = '';
  let disposed = false;
  let pending: { key: string; promise: Promise<void> } | null = null;
  const load = (): Promise<void> => {
    if (disposed) return Promise.resolve();
    const requestKey = key();
    if (!user.token) { version += 1; pending = null; rows.value = []; loading.value = false; error.value = t('登录后查看睡眠趋势'); return Promise.resolve(); }
    if (pending?.key === requestKey) return pending.promise;
    if (owner !== requestKey) rows.value = [];
    owner = requestKey;
    const id = ++version;
    const dates = reviewDates(date(),days());
    if(dates.length!==days()||![7,30].includes(days())){rows.value=[];loading.value=false;error.value=t('日期无效，请重新选择历史日期');return Promise.resolve();}
    const protocol = resolveRingProtocol(ring.boundDevice || ring.deviceInfo || user.deviceInfo || {});
    loading.value = true; error.value = '';
    const promise = (async () => {
      const result: SleepReviewRow[] = [];
      for (let offset = 0; offset < dates.length; offset += 2) {
        if (disposed || id !== version || key() !== requestKey) return;
        const chunk = await Promise.all(dates.slice(offset, offset + 2).map(async day => {
          const config = { custom: { toast: false, catch: true } };
          const [overview, segment] = await Promise.allSettled([
            Promise.resolve().then(() => getSleepOverview({ date: day }, config)).then(unwrap),
            days()===7?Promise.resolve().then(() => getSleepSegment({ date: day }, config)).then(unwrap):Promise.resolve({})
          ]);
          const record = overview.status === 'fulfilled' ? overview.value : {};
          const data = segment.status === 'fulfilled' ? segment.value : {};
          const suspect = isSuspiciousRwSleepRecord({ protocol, durationMinutes: record.sleepDuration, awakeCount: record.awakeCount });
          return { date: day, suspicious:suspect, minutes: suspect ? null : validReviewMinutes(record.sleepDuration), start: String(data.startTime || ''), end: String(data.endTime || ''), failed: overview.status === 'rejected', intervalFailed: segment.status === 'rejected' };
        }));
        if (disposed || id !== version || key() !== requestKey) return;
        result.push(...chunk);
      }
      rows.value = result;
      if (result.some(row => row.failed || row.intervalFailed)) error.value = t('部分记录或时段加载失败，点击重试；平均值仅依据已读取的可用时长');
    })().finally(() => { if (id === version) { loading.value = false; pending = null; } });
    pending = { key: requestKey, promise };
    return promise;
  };
  watch([date,days, () => JSON.stringify([user.userInfo?.id, user.token])], () => {
    version += 1; pending = null; owner = ''; rows.value = []; error.value = '';
    void load();
  }, { flush: 'sync' });
  if (getCurrentScope()) onScopeDispose(() => { disposed = true; version += 1; pending = null; });
  return { rows, loading, error, load };
};
