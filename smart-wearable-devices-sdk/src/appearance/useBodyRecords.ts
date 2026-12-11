import { getCurrentScope, onScopeDispose, ref, watch } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { getSleepOverview, getMotionOverview, getVitalSign } from '@/common/api/homeDetail';
import { getGoalInfo } from '@/common/api/user';
import { useUserStore } from '@/stores/user';
import { getSleepGoalMinutes } from '@/utils/goalSettings';
import { t } from '@/i18n';

export const localDate = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
};
const unwrap = (response:any) => {
  if(!response||typeof response!=='object'||Array.isArray(response)||('code' in response&&![0,200].includes(response.code)))throw Error(t('身体记录返回异常'));
  const value='data' in response?response.data:'result' in response?response.result:response;
  if(!value||typeof value!=='object'||Array.isArray(value))throw Error(t('身体记录返回异常'));
  return value;
};

/** Session/date-owned snapshots; never persist credentials or health records here. */
export const useBodyRecords = (initialDate=localDate()) => {
  const user = useUserStore();
  const date = ref(initialDate);
  const sleep = ref<Record<string, any>>({});
  const vital = ref<Record<string, any>>({});
  const activity = ref<Record<string, any>>({});
  const goal = ref<number | null>(null);
  const loading = ref(false);
  const error = ref('');
  const failed = ref({ sleep: false, vital: false, activity: false, goal: false });
  const session = () => JSON.stringify([user.userInfo?.id, user.token]);
  const key = () => `${session()}:${date.value}`;
  let version = 0;
  let owner = '';
  let disposed = false;
  let pending: { key: string; promise: Promise<void> } | null = null;
  const clear = () => {
    sleep.value = {}; vital.value = {}; activity.value = {}; goal.value = null;
    failed.value = { sleep: false, vital: false, activity: false, goal: false };
  };
  const load = (): Promise<void> => {
    if (disposed) return Promise.resolve();
    const requestKey = key();
    if (!user.token) {
      version += 1; pending = null; owner = ''; clear();
      loading.value = false; error.value = t('登录后查看你的身体记录');
      return Promise.resolve();
    }
    if (pending?.key === requestKey) return pending.promise;
    if (owner !== requestKey) { clear(); owner = requestKey; }
    const requestedDate = date.value;
    const request = ++version;
    loading.value = true; error.value = '';
    const config = { custom: { toast: false, catch: true } };
    const promise = Promise.allSettled([
      Promise.resolve().then(() => getSleepOverview({ date: requestedDate }, config)).then(unwrap),
      Promise.resolve().then(() => getVitalSign({ date: requestedDate }, config)).then(unwrap),
      Promise.resolve().then(() => getMotionOverview({ date: requestedDate }, config)).then(unwrap),
      Promise.resolve().then(() => getGoalInfo({}, config)).then(unwrap)
    ]).then(results => {
      if (disposed || request !== version || key() !== requestKey) return;
      const targets = [sleep, vital, activity];
      results.slice(0, 3).forEach((result, index) => {
        // A transient refresh failure may retain only this same session/date's
        // last successful section. Fulfilled empty data still clears that section.
        if (result.status === 'fulfilled') targets[index].value = result.value;
      });
      if (results[3].status === 'fulfilled') goal.value = getSleepGoalMinutes(results[3].value);
      failed.value = { sleep: results[0].status === 'rejected', vital: results[1].status === 'rejected', activity: results[2].status === 'rejected', goal: results[3].status === 'rejected' };
      if (results.some(result => result.status === 'rejected')) {
        error.value = t('部分记录更新失败；已加载的数据保留，点击重试');
      }
    }).finally(() => {
      if (request === version) { loading.value = false; pending = null; }
    });
    pending = { key: requestKey, promise };
    return promise;
  };
  // Invalidate synchronously: even a promise that resolves in this tick cannot
  // commit the previous date/account under the newly selected heading.
  watch([date, session], () => {
    version += 1; pending = null; owner = ''; clear(); error.value = '';
    void load();
  }, { flush: 'sync' });
  if (getCurrentScope()) onScopeDispose(() => { disposed = true; version += 1; pending = null; });
  onShow(load);
  return { date, sleep, vital, activity, goal, loading, error, failed, load };
};
