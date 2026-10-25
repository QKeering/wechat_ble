import { ref } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { getSleepOverview, getMotionOverview, getVitalSign } from '@/common/api/homeDetail';
import { getGoalInfo } from '@/common/api/user';
import { useUserStore } from '@/stores/user';
import { getSleepGoalMinutes } from '@/utils/goalSettings';

export const localDate = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
};
const unwrap = (response: any) => response?.data ?? response?.result ?? response ?? {};

/** Read existing production APIs. No demo values and no cross-account cache. */
export const useBodyRecords = () => {
  const user = useUserStore();
  const date = ref(localDate());
  const sleep = ref<Record<string, any>>({});
  const vital = ref<Record<string, any>>({});
  const activity = ref<Record<string, any>>({});
  const goal = ref<number | null>(null);
  const loading = ref(false);
  const error = ref('');
  let version = 0;
  let account = '';
  let pendingKey = '';
  const load = async () => {
    const currentAccount = String(user.userInfo?.id || user.token || '');
    const key = `${currentAccount}:${date.value}`;
    if (loading.value && pendingKey === key) return;
    pendingKey = key;
    if (account !== currentAccount) {
      sleep.value = {}; vital.value = {}; activity.value = {}; goal.value = null;
    }
    account = currentAccount;
    const request = ++version;
    if (!user.token) { loading.value = false; error.value = '登录后查看你的身体记录'; return; }
    loading.value = true; error.value = '';
    const config = { custom: { toast: false, catch: true } };
    const results = await Promise.allSettled([
      getSleepOverview({ date: date.value }, config), getVitalSign({ date: date.value }, config),
      getMotionOverview({ date: date.value }, config), getGoalInfo({}, config)
    ]);
    if (request !== version) return;
    if (String(user.userInfo?.id || user.token || '') !== currentAccount) {
      sleep.value = {}; vital.value = {}; activity.value = {}; goal.value = null;
      loading.value = false;
      return;
    }
    // Clear failed sections instead of showing yesterday's data under a new date.
    const value = (index: number) => results[index].status === 'fulfilled' ? unwrap((results[index] as PromiseFulfilledResult<any>).value) : {};
    sleep.value = value(0); vital.value = value(1); activity.value = value(2);
    goal.value = results[3].status === 'fulfilled' ? getSleepGoalMinutes((results[3] as PromiseFulfilledResult<any>).value) : null;
    if (results.slice(0, 3).some(result => result.status === 'rejected')) error.value = '部分记录暂未加载，点击重试';
    loading.value = false;
  };
  onShow(load);
  return { date, sleep, vital, activity, goal, loading, error, load };
};
