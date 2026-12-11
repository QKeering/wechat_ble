<script setup lang="ts">
import '@/pagesA/healths/i18n/pack';
import { ref, watch, onScopeDispose } from 'vue';
import { useI18n } from '@/i18n';
import { onShow } from '@dcloudio/uni-app';
import { getMetabolicHistory, type MetabolicReport } from '@/api/metabolic';
import { useMetabolicObservation } from '@/composables/useMetabolicObservation';
import { isMetabolicReportReadable } from '@/utils/metabolicDisplay';
const { t } = useI18n();
const { capabilities, readable, load, user, error } = useMetabolicObservation(false);
const items = ref<MetabolicReport[]>([]), nextCursor = ref<number | null>(0), busy = ref(false), message = ref('');
const owner = () => JSON.stringify([user.userInfo?.id, user.token]);
let version = 0, disposed = false;
watch(owner, () => { ++version; items.value = []; nextCursor.value = 0; busy.value = false; message.value = ''; }, { flush: 'sync' });
onScopeDispose(() => { disposed = true; ++version; items.value = []; });
const fetchPage = async (reset = false) => {
  if (busy.value || disposed) return;
  const requestedOwner = owner(), request = ++version;
  busy.value = true; message.value = '';
  if (reset) { items.value = []; nextCursor.value = 0; }
  try {
    await load();
    if (disposed || owner() !== requestedOwner || request !== version) return;
    if (!readable.value) { items.value = []; message.value = t('需要有效授权后查看评估历史'); return; }
    if (nextCursor.value == null) return;
    const cursor = nextCursor.value;
    const result = await getMetabolicHistory(cursor);
    if (disposed || owner() !== requestedOwner || request !== version) return;
    if (result.sortOrder !== 'asc' || !Array.isArray(result.items) || (result.nextCursor != null && (!Number.isInteger(result.nextCursor) || result.nextCursor <= cursor))) throw new Error(t('历史分页状态异常，请刷新后重试'));
    const ids = new Set(items.value.map(item => item.assessmentId));
    for (const item of result.items) {
      if (isMetabolicReportReadable({ state: 'ready', report: item }, capabilities.value) && !ids.has(item.assessmentId)) { items.value.push(item); ids.add(item.assessmentId); }
    }
    nextCursor.value = result.nextCursor ?? null;
  } catch (e) { if (owner() === requestedOwner && request === version) { items.value = []; message.value = e instanceof Error ? e.message : t('历史读取失败'); } }
  finally { if (owner() === requestedOwner && request === version) busy.value = false; }
};
onShow(() => fetchPage(true));
const open = (id?: string) => { if (id) uni.navigateTo({ url: `/pagesA/healths/metabolic/report?assessmentId=${encodeURIComponent(id)}` }); };
</script>
<template><view class="history-page"><text class="title">{{ t('评估历史') }}</text><text>{{ t('按评估时间从早到晚排列，每项对应独立快照。') }}</text>
  <text v-if="error || message">{{ error || message }}</text>
  <view v-for="item in items" :key="item.assessmentId" class="record" role="button" @tap="open(item.assessmentId)"><text>{{ item.assessmentAt || t('未提供评估时间') }}</text><text>{{ item.resultKind === 'public_reference_ppg' ? t('人群参考与PPG研究估计') : item.resultKind === 'formula_simulation' ? t('公式模拟 · 非健康检测报告') : item.dataKind === 'synthetic' ? t('模拟联调') : t('真实记录') }}</text><text>{{ item.assessmentId }}</text><text>{{ t('查看此评估 ›') }}</text></view>
  <text v-if="readable && !busy && !items.length && !message">{{ t('暂无评估记录') }}</text>
  <button v-if="nextCursor != null && readable && !message" :disabled="busy" @tap="fetchPage(false)">{{ busy ? t('读取中…') : t('加载更多') }}</button>
  <button :disabled="busy" @tap="fetchPage(true)">{{ t('重新加载') }}</button>
</view></template>
<style scoped>.history-page{padding:32rpx;background:#faf8f4;min-height:100vh;color:#102640}.history-page text{display:block;font-size:26rpx;line-height:1.8;overflow-wrap:anywhere}.title{font-size:38rpx!important;font-weight:600;margin-bottom:24rpx}.record{padding:28rpx;border-radius:24rpx;background:white;margin:24rpx 0}.record text:last-child{color:#2459b8;margin-top:12rpx}button{font-size:28rpx;border-radius:24rpx;margin-top:24rpx}</style>
