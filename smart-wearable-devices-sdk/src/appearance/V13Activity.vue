<script setup lang="ts">
import { useDisplayPreferences } from "./displayPreferences";
import { useI18n } from '@/i18n';
const {displayStyle,motionClass}=useDisplayPreferences();
const { t } = useI18n();
import { computed, ref, watch, onUnmounted } from 'vue';
import { updateGoalInfo } from '@/common/api/user';
import { useUserStore } from '@/stores/user';
import { USER_GOAL_UPDATED_EVENT } from '@/utils/goalSettings';
import { optionalNumber } from './preferences';
const props = defineProps<{ date: string; overview?: any; summary?: any; goal?: any; expanded: boolean; loading?: boolean; error?: string }>();
const emit = defineEmits<{ (event: 'calendar'): void; (event: 'expand'): void; (event: 'retry'): void }>();
const steps = computed(() => {const value=optionalNumber(props.overview?.step ?? props.summary?.todayStep);return value!=null&&Number.isSafeInteger(value)?value:null;});
const target = computed(() => {
  for (const value of [props.goal?.step, props.goal?.stepTarget, props.goal?.targetStep, props.overview?.targetStep]) {
    const number = optionalNumber(value); if (number && Number.isSafeInteger(number) && number > 0) return number;
  }
  return null;
});
const percent = computed(() => target.value && steps.value != null ? Math.round(steps.value / target.value * 100) : null);
const activityMinutes = computed(() => {const value=optionalNumber(props.overview?.motionTime ?? props.summary?.motionTime);return value!=null&&value<=1440?value:null;});
const user = useUserStore();
const goalDraft = ref(''), saving = ref(false), goalStatus = ref('');
const goalDirty = ref(false);
let live = true;
const syncGoalDraft = (value: number | null) => {
  if (!saving.value && !goalDirty.value) goalDraft.value = value == null ? '' : String(value);
};
watch(target, syncGoalDraft, { immediate: true });
watch(() => JSON.stringify([user.userInfo?.id,user.token]), () => { goalDirty.value = false; goalDraft.value = ''; goalStatus.value = ''; });
onUnmounted(() => { live = false; });
const saveGoal = async () => {
  if (saving.value) return;
  const step = Number(goalDraft.value);
  if (!/^\d+$/.test(goalDraft.value.trim()) || !Number.isSafeInteger(step) || step < 1) {
    goalStatus.value = t('请输入大于0的整数步数'); return;
  }
  const owner = user.token;
  const ownerId = user.userInfo?.id;
  if (!owner) { goalStatus.value = t('请先登录后设置目标'); return; }
  saving.value = true; goalStatus.value = '';
  try {
    // The existing endpoint updates supplied fields only; preserve all other goals.
    const receipt = await updateGoalInfo({ step }, { custom: { toast: false, catch: true } });
    if (!live || owner !== user.token || ownerId !== user.userInfo?.id) return;
    if (receipt !== true) throw new Error(t('目标保存结果未确认'));
    goalDraft.value = String(step); goalDirty.value = false;
    goalStatus.value = t('自定目标已保存');
    try { uni.$emit(USER_GOAL_UPDATED_EVENT, { step }); }
    catch { goalStatus.value = t('自定目标已保存，页面数据尚未刷新，可重新读取。'); }
  } catch {
    if (live && owner === user.token && ownerId === user.userInfo?.id) goalStatus.value = t('保存结果未确认，可重试本次目标');
  } finally { saving.value = false; }
};
const openDiary = () => uni.navigateTo({ url: `/pagesA/mines/v2Center?section=feelings&date=${encodeURIComponent(props.date)}` });
</script>

<template>
  <view :style="displayStyle" :class="motionClass" class="v13-page v13-activity">
    <view class="v13-activity__date" role="button" @tap="emit('calendar')"><text>{{ date }} · {{ t('当日记录') }}</text><uv-icon name="calendar" size="18" color="#526b7c" /></view>
    <text class="v13-copy">{{ t('已记录步数') }}</text>
    <text v-if="loading" class="v13-copy">{{ t('正在读取所选日期') }}</text>
    <button v-if="error" class="v13-activity__button" @tap="emit('retry')">{{ error }} · {{ t('重新读取') }}</button>
    <view class="v13-activity__steps">{{ steps ?? '—' }}<text v-if="steps != null">{{ t('步') }}</text></view>
    <text class="v13-copy v13-activity__coverage">{{ t('这是所选日期已同步的记录，不代表全天完整结果。同步时点未提供。') }}</text>
    <text class="v13-copy">{{ target ? t('自定目标{steps}步', { steps: target }) : t('暂无可用步数目标') }}{{ percent != null ? t(' · 完成约{percent}%', { percent }) : '' }}</text>
    <view v-if="percent != null" class="v13-activity__track"><view :style="{ width: `${Math.min(percent, 100)}%` }" /></view>
    <view v-if="target" class="v13-activity__scale"><text>0</text><text>{{ t('{steps}步', { steps: target }) }}</text></view>
    <view class="v13-copy v13-activity__time">{{ t('活动{duration}分钟 · 目标由你设定，不代表医疗建议。', { duration: activityMinutes ?? '—' }) }}</view>
    <label class="v13-copy" for="activity-goal">{{ t('修改自定目标 / 步') }}</label>
    <input id="activity-goal" v-model="goalDraft" class="v13-activity__input" type="number" :disabled="saving" :placeholder="t('输入自定目标')" @input="goalDirty = true" />
    <text v-if="goalStatus" class="v13-copy" aria-live="polite">{{ goalStatus }}</text>
    <button class="v13-activity__button" :disabled="saving" @tap="saveGoal">{{ saving ? t('正在保存') : t('确认自定目标') }}</button>
    <button class="v13-activity__button v13-activity__button--secondary" @tap="openDiary">{{ t('记录所选日期的感受') }}</button>
    <view class="v13-row" role="button" @tap="emit('expand')"><text>{{ expanded ? t('收起详细记录') : t('查看消耗、强度与详细记录') }}</text><uv-icon :name="expanded ? 'arrow-up' : 'arrow-down'" size="16" color="#225b83" /></view>
    <text class="v13-copy">{{ t('设备记录，以最近同步为准。当日数据不一定是全天结果；缺测保留为空。') }}</text>
  </view>
</template>

<style scoped>
.v13-activity { min-height: 0; padding: 28rpx 46rpx 54rpx; }
.v13-activity__date { display: flex; justify-content: space-between; align-items: center; min-height: 44px; color: #526b7c; font-size: 26rpx; }
.v13-activity__steps { font-family: inherit; margin-top: 36rpx; }
.v13-activity__coverage { display: block; margin: 12rpx 0 32rpx; }
.v13-activity__steps text { font-family: 'PingFang SC', sans-serif; margin-left: 8rpx; }
.v13-activity__track { height: 12rpx; border-radius: 8rpx; background: #dce3ea; margin-top: 24rpx; overflow: hidden; }
.v13-activity__track view { height: 100%; background: #225b83; border-radius: 8rpx; }
.v13-activity__scale { display: flex; justify-content: space-between; color: #526b7c; margin-top: 20rpx; }
.v13-activity__time { margin: 28rpx 0 44rpx; }
.v13-activity__time view { font-family: inherit; font-size: 52rpx; margin-top: 20rpx; }
.v13-activity__time text { font-family: 'PingFang SC', sans-serif; font-size: 25rpx; margin-left: 6rpx; }
.v13-activity__button { min-height: 44px; border-radius: 28rpx; margin-top: 36rpx; }
.v13-activity__input { min-height: 48px; padding: 12rpx 20rpx; background: #fff; border-radius: 20rpx; font-size: var(--v2-body-size,32rpx); margin-top: 16rpx; }
.v13-activity__button::after { border: 0; }
</style>

<style scoped>.v13-page{background:linear-gradient(160deg,#e0edf4 0rpx,#edf5f8 450rpx,#f7fafb 1140rpx);color:#163348}.v13-activity__button{background:#d5e7f3;color:#163348}.v13-habit__line{flex-wrap:wrap}.v13-habit__score,.v13-activity__steps{color:#225b83}</style>
<style scoped>.v13-activity__steps{color:#163348}.v13-activity__button--secondary{background:transparent;border:1px solid #c3d5e0;white-space:normal;line-height:1.5;padding:20rpx}</style>

<style scoped>.v13-activity__steps{display:flex;align-items:baseline;flex-wrap:wrap;font-size:var(--v2-data-size,112rpx);line-height:1.4;font-variant-numeric:tabular-nums}.v13-activity__steps text{font-size:var(--v2-caption-size,26rpx)}.v13-activity__button{white-space:normal;height:auto;line-height:1.8;padding:22rpx 28rpx;font-size:var(--v2-body-size,32rpx)}.v13-activity__scale{flex-wrap:wrap;gap:12rpx;font-size:var(--v2-caption-size,26rpx)}</style>
