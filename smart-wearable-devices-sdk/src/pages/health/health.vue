<script setup lang="ts">
import V13Body from '@/appearance/V13Body.vue';
import MetabolicEntry from '@/components/MetabolicEntry.vue';
import V13HabitReport from '@/appearance/V13HabitReport.vue';
import { useAppearancePage } from '@/appearance/useAppearance';
const { isV13 } = useAppearancePage();
const showHabitReport = ref(false);
let v13ReportOriginScroll = 0;
const openV13HabitReport = () => {
  v13ReportOriginScroll = scrollTop.value;
  showHabitReport.value = true;
  uni.hideTabBar({ animation: false, fail: () => {} });
  nextTick(() => uni.pageScrollTo({ scrollTop: 0, duration: 0 }));
};
const closeV13HabitReport = () => {
  showHabitReport.value = false;
  uni.showTabBar({ animation: false, fail: () => {} });
  nextTick(() => uni.pageScrollTo({ scrollTop: v13ReportOriginScroll, duration: 0 }));
};

// Android 物理返回键：报告是全屏子视图，先关报告而不是直接退出健康 Tab。
onBackPress(() => {
  if (showHabitReport.value) {
    closeV13HabitReport();
    return true;
  }
  return false;
});
const v13Body = ref<any>(null);
onShow(() => { if (isV13.value && showHabitReport.value) uni.hideTabBar({ animation: false, fail: () => {} }); });
onHide(() => { if (showHabitReport.value) uni.showTabBar({ animation: false, fail: () => {} }); });
import { ref, onMounted, computed, nextTick, watch } from 'vue';
import { onLoad, onPageScroll, onShow, onHide, onPullDownRefresh, onBackPress } from '@dcloudio/uni-app';
import { useHealthSummarySnapshot } from '@/appearance/useHealthSummarySnapshot';
import { getHealthSummary } from '@/common/api/heatlthSummary';
import type { HabitAnalysisData } from '@/types/api/healthSummary';
import { createHabitOption } from '@/pages/health/echartOptions';
import ScoreProgressBar from '@/components/scoreProgressBar.vue';
import { useUserStore } from '@/stores/user';
import { useRingStore } from '@/stores';
import { useRingBLE } from '@/composables/useRingBLE';
import { getBindInfo } from '@/common/api/device';
import { formatBleErrorMessage } from '@/utils/bleError';
import { normalizeHealthLevel } from '@/utils/healthText';
import { formatHealthDateRangeText, formatHealthTrendText } from '@/utils/healthOverviewText';
import { clearFrontendRingBindingState, hasBoundRingIdentity } from '@/utils/ringBinding';
import { isAnyDeviceSyncSessionRunning } from '@/utils/deviceSyncSession';
import { useI18n } from '@/i18n';

import echarts from '@/utils/echarts';
const { t, tt, locale } = useI18n();
const userStore = useUserStore();
const ringStore = useRingStore();
const {
  connectedDeviceId,
  deviceInfo: ringDeviceInfo,
  normalMac,
  iosMacId,
  autoConnectLastDevice
} = useRingBLE();
const scrollTop = ref(0);
const { summary: healthSummary, loading: reportLoading, error: reportError, updatedAt: reportUpdatedAt, load: loadSummary } = useHealthSummarySnapshot();
const chartRef1 = ref<any>(null);
type itemType = {
  name: string;
  score: number;
  level: string;
  path: string;
  type?: string;
  avg?: number | null;
  current?: number | null;
};
const pullDownRefresh = ref(false);
const pullDownProgress = ref(0);
// 趋势文案由后端拼成中文，这里按 trendValue + 当前语言重新拼。
const habitTrendDisplay = computed(() => formatHealthTrendText(healthSummary.value?.habitScore));
const healthDateRangeDisplay = computed(() => formatHealthDateRangeText(healthSummary.value?.dateRange));
const normalizeIndicatorScore = (value: unknown): number | null => {
  if (value === null || value === undefined || value === '') return null;
  const score = Number(value);
  if (!Number.isFinite(score) || score < 0 || score > 100) return null;
  return score;
};
const getIndicatorLevel = (current: unknown) => {
  const score = normalizeIndicatorScore(current);
  return score == null ? '--' : normalizeHealthLevel('', score);
};
const sleepIndicators = computed<itemType[]>(() => [
  {
    name: '睡前准备',
    score: healthSummary.value?.sleep?.preparation?.score || 0,
    level: getIndicatorLevel(healthSummary.value?.sleep?.preparation?.current),
    path: '/pagesA/healths/indicatorDetail',
    type: 'sleepPrep',
    avg: normalizeIndicatorScore(healthSummary.value?.sleep?.preparation?.avg),
    current: normalizeIndicatorScore(healthSummary.value?.sleep?.preparation?.current)
  },
  {
    name: '睡眠节律',
    score: healthSummary.value?.sleep?.rhythm?.score || 0,
    level: getIndicatorLevel(healthSummary.value?.sleep?.rhythm?.current),
    path: '/pagesA/healths/indicatorDetail',
    type: 'sleepRhythm',
    avg: normalizeIndicatorScore(healthSummary.value?.sleep?.rhythm?.avg),
    current: normalizeIndicatorScore(healthSummary.value?.sleep?.rhythm?.current)
  },
  {
    name: '睡眠过程恢复',
    score: healthSummary.value?.sleep?.recovery?.score || 0,
    level: getIndicatorLevel(healthSummary.value?.sleep?.recovery?.current),
    path: '/pagesA/healths/indicatorDetail',
    type: 'sleepRecovery',
    avg: normalizeIndicatorScore(healthSummary.value?.sleep?.recovery?.avg),
    current: normalizeIndicatorScore(healthSummary.value?.sleep?.recovery?.current)
  },
  {
    name: '睡眠激活',
    score: healthSummary.value?.sleep?.activation?.score || 0,
    level: getIndicatorLevel(healthSummary.value?.sleep?.activation?.current),
    path: '/pagesA/healths/indicatorDetail',
    type: 'wakeUpBoost',
    avg: normalizeIndicatorScore(healthSummary.value?.sleep?.activation?.avg),
    current: normalizeIndicatorScore(healthSummary.value?.sleep?.activation?.current)
  }
]);

const activityIndicators = computed<itemType[]>(() => [
  {
    name: '久坐风险',
    score: healthSummary.value?.activity?.sedentaryRisk?.score || 0,
    level: getIndicatorLevel(healthSummary.value?.activity?.sedentaryRisk?.current),
    path: '/pagesA/healths/indicatorDetail',
    type: 'sedentaryRisk',
    avg: normalizeIndicatorScore(healthSummary.value?.activity?.sedentaryRisk?.avg),
    current: normalizeIndicatorScore(healthSummary.value?.activity?.sedentaryRisk?.current)
  },
  {
    name: '活动强度',
    score: healthSummary.value?.activity?.activityRisk?.score || 0,
    level: getIndicatorLevel(healthSummary.value?.activity?.activityRisk?.current),
    path: '/pagesA/healths/indicatorDetail',
    type: 'activityIntensity',
    avg: normalizeIndicatorScore(healthSummary.value?.activity?.activityRisk?.avg),
    current: normalizeIndicatorScore(healthSummary.value?.activity?.activityRisk?.current)
  },
  {
    name: '运动规律性',
    score: healthSummary.value?.activity?.exerciseRegularity?.score || 0,
    level: getIndicatorLevel(healthSummary.value?.activity?.exerciseRegularity?.current),
    path: '/pagesA/healths/indicatorDetail',
    type: 'exerciseRegularity',
    avg: normalizeIndicatorScore(healthSummary.value?.activity?.exerciseRegularity?.avg),
    current: normalizeIndicatorScore(healthSummary.value?.activity?.exerciseRegularity?.current)
  }
]);

// 初始化图表
let habitChartInstance: any = null;
const initHabitChart = async () => {
  if (!chartRef1.value) return;

  try {
    // 切换语言只需要重绘，重复 init 会在同一画布上再建一个实例。
    if (!habitChartInstance) habitChartInstance = await chartRef1.value.init(echarts);
    const option = createHabitOption();
    option.series[0].data[0].value = healthSummary.value?.habitScore?.score || 0;
    habitChartInstance.setOption(option, true);
  } catch (error) {
  }
};
// 图表文案是命令式写入 canvas 的，模板重新渲染不会带回语言变化，需要显式重绘。
watch(locale, () => {
  void initHabitChart();
});
// 跳转详情页
const jumpDetail = (item: itemType) => {
  const params = item.type ? { type: item.type, title: item.name } : undefined;
  (uni as any).$uv.route(item.path, params);
};
const hasRuntimeRingDevice = () =>
  Boolean(
    connectedDeviceId.value ||
      normalMac.value ||
      iosMacId.value ||
      userStore.deviceInfo?.deviceId ||
      userStore.normalMac ||
      userStore.iosMacId
  );
const getHealthPageSyncIdentity = () => {
  const userInfo = userStore.userInfo || {};
  const userId = String(userInfo.id || (userInfo as any).userId || (userInfo as any).user_id || 'anonymous');
  const mac = String(
    normalMac.value ||
      iosMacId.value ||
      (ringDeviceInfo.value as any)?.mac ||
      (ringDeviceInfo.value as any)?.uniMacId ||
      userStore.normalMac ||
      userStore.iosMacId ||
      ''
  );
  return { userId, mac };
};
const isHealthPageDeviceSyncRunning = () => {
  const { userId, mac } = getHealthPageSyncIdentity();
  return isAnyDeviceSyncSessionRunning(userId, mac) || isAnyDeviceSyncSessionRunning(userId);
};
const refreshBoundRingBusinessData = async () => {
  const ownerToken=userStore.token;
  let boundDevice: any = null;
  try {
    boundDevice = await getBindInfo();
  } catch {
    return;
  }

  if(userStore.token!==ownerToken)return;
  if (!hasBoundRingIdentity(boundDevice)) return;

  try {
    if (!hasRuntimeRingDevice()) {
      void autoConnectLastDevice().catch(() => {});
    }
  } catch {
  }
};
const loadHealthPageSnapshot = async (options: { waitForRing?: boolean } = {}) => {
  const deviceSyncActive = isHealthPageDeviceSyncRunning();
  // Health data comes from the backend and must remain available while the
  // home page owns BLE. Only suppress the competing BLE restore operation.
  const ringRefresh = deviceSyncActive ? Promise.resolve() : refreshBoundRingBusinessData();
  const loaded = await loadSummary();
  if (options.waitForRing) {
    await ringRefresh;
  }
  if (!loaded) throw new Error(reportError.value || t('报告暂未加载'));
};
const jumpMeasureDetail = async () => {
  const entryToken=userStore.token;
  let boundDevice: any = null;
  try {
    boundDevice = await getBindInfo();
  } catch {
    if(userStore.token!==entryToken)return;
    uni.showToast({title:t('绑定状态暂未读取成功，请稍后重试'),icon:'none'});
    return;
  }

  if(userStore.token!==entryToken)return;
  if (!hasBoundRingIdentity(boundDevice)) {
    await clearFrontendRingBindingState(userStore, ringStore);
    uni.showToast({
      title: t('请先配对戒指'),
      icon: 'none',
      duration: 2000
    });
    return;
  }

  const hasRuntimeDevice = Boolean(
    connectedDeviceId.value ||
      normalMac.value ||
      iosMacId.value ||
      userStore.deviceInfo?.deviceId ||
      userStore.normalMac ||
      userStore.iosMacId
  );
  if (hasRuntimeDevice) {
    (uni as any).$uv.route('/pagesA/healths/deviceData');
    return;
  }

  if (hasBoundRingIdentity(boundDevice)) {
    (uni as any).$uv.route('/pagesA/healths/deviceData');
    return;
  }

  uni.showToast({
    title: t('请先配对戒指'),
    icon: 'none',
    duration: 2000
  });
  userStore.updateDeviceInfo({});
  userStore.updateReceivedData([]);
};

onLoad(async () => {});
onShow(() => {
  if (!userStore.token) {
    userStore.updateDeviceInfo({});
    userStore.updateReceivedData([]);
    return;
  }
  // Do not make tab activation wait for HTTP, chart work, or the BLE session.
  // Cached content is immediately interactive; a normal idle visit refreshes
  // it in the background. During a device sync we intentionally keep it stable.
  void (async () => {
    pullDownRefresh.value = true;
    pullDownProgress.value = 50;
    try {
      await loadHealthPageSnapshot();
      pullDownProgress.value = 80;
      await initHabitChart();
      pullDownProgress.value = 100;
    } catch {
      // Snapshot state supplies the retry message; no unhandled background rejection.
    } finally {
      pullDownRefresh.value = false;
      pullDownProgress.value = 0;
    }
  })();
});
onPageScroll((e) => {
  scrollTop.value = e.scrollTop;
});
onPullDownRefresh(async () => {
  if (isV13.value && !showHabitReport.value) {
    try { await v13Body.value?.refresh(); }
    finally { uni.stopPullDownRefresh(); }
    return;
  }
  try {
    pullDownRefresh.value = true;
    pullDownProgress.value = 0; // 重置进度为0
    pullDownProgress.value = 30;
    await loadHealthPageSnapshot({ waitForRing: true });
    pullDownProgress.value = 60;
    await initHabitChart();
    pullDownProgress.value = 80;
    pullDownProgress.value = 100;
  } catch (error) {
    uni.showToast({
      title: t(formatBleErrorMessage(error, '刷新失败，请稍后再试')),
      icon: 'none',
      duration: 2000
    });
  } finally {
    pullDownRefresh.value = false;
    pullDownProgress.value = 0;
    uni.stopPullDownRefresh();
  }
});
</script>

<template>
  <template v-if="isV13">
    <V13Body v-show="!showHabitReport" id="v13-body" ref="v13Body" @report="openV13HabitReport" @measure="jumpMeasureDetail" />
    <V13HabitReport v-if="showHabitReport" id="v13-habit-report" :summary="healthSummary" :loading="reportLoading" :error="reportError" :updated-at="reportUpdatedAt" @refresh="loadSummary" :sleep-indicators="sleepIndicators" :activity-indicators="activityIndicators" @back="closeV13HabitReport" @select="jumpDetail" />
  </template>
  <view v-else style="position: relative">
    <uv-navbar placeholder leftIcon="" :title="t('健康')" :bgColor="scrollTop > 0 ? '#f1f3f6' : 'rgba(255, 255, 255, 0)'"></uv-navbar>
    <view style="position: absolute; top: 0; left: 0; width: 100%">
      <uv-image src="/static/images/bg01.png" width="100%" mode="widthFix"></uv-image>
    </view>
    <view class="pt-30 pr-30 pb-100 pl-30 relative" style="z-index: 1; box-sizing: border-box">
      <view class="flex fd-c ai-center">
        <view class="report-period flex fd-c ai-center jc-center">
          <view class="period-date">{{ healthDateRangeDisplay }}</view>
          <view class="period-label fs-24">{{ t('本周') }}</view>
        </view>
      </view>

      <view class="score-card mt-30 r-50 bg-white p-40">
        <view class="score-title fs-36 mb-50">{{ t('生活习惯评分') }}</view>
        <view class="score-chart flex ai-center jc-center">
          <l-echart ref="chartRef1" @finished="initHabitChart" style="width: 524rpx; height: 262rpx"></l-echart>
        </view>
        <view class="score-trend flex fd-c ai-center">
          <view class="trend-text fs-36">{{ habitTrendDisplay }}</view>
          <view class="trend-compare mt-10 t-979797">{{ t('相比前四周') }}</view>
        </view>
        <score-progress-bar
          :current-score="normalizeIndicatorScore(healthSummary?.habitScore?.score) ?? 0"
          :avg-score="normalizeIndicatorScore((healthSummary?.habitScore?.score ?? 0) - (healthSummary?.habitScore?.trendValue ?? 0)) ?? 0"
          :show-current-icon="normalizeIndicatorScore(healthSummary?.habitScore?.score) != null"
          :show-avg-icon="normalizeIndicatorScore(healthSummary?.habitScore?.score) != null"
        />
      </view>

      <view class="measure-guide mt-30 r-50 bg-white p-40">
        <view class="guide-title fs-36">{{ t('全面测量') }}</view>
        <view class="guide-desc mt-40 fs-32" style="color: #3d3d3d">{{ t('我将从运动、皮肤温度、睡眠、心率、心率变异性、血氧、压力各项指标全面开始测量。') }}</view>
        <view class="guide-action mt-90 flex jc-center ai-center relative" @click="jumpMeasureDetail">
          <view class="absolute center-xy flex fd-c ai-center" style="z-index: 1">
            <view class="t-white fs-60">{{ t('测量') }}</view>
            <view class="fs-24 mt-10" style="color: #ffffff80">{{ t('点击开始') }}</view>
          </view>
          <view class="circle-shadow-btn">
            <uv-image src="/static/images/icon13.png" width="280rpx" height="280rpx"></uv-image>
          </view>
        </view>
      </view>

      <MetabolicEntry classic />

      <view class="module sleep-module mt-40">
        <view class="module-header flex jc-between ai-center">
          <view class="module-title fs-36">{{ t('睡眠') }}</view>
          <view class="module-legend flex ai-center">
            <view class="legend-item flex ai-center mr-20">
              <uv-image src="/static/images/icon11.png" width="16rpx" height="16rpx"></uv-image>
              <view class="legend-label ml-10">{{ t('前四周平均') }}</view>
            </view>
            <view class="legend-item flex ai-center">
              <uv-image src="/static/images/icon12.png" width="28rpx" height="28rpx"></uv-image>
              <view class="legend-label ml-10">{{ t('当前') }}</view>
            </view>
          </view>
        </view>

        <view class="indicator-list">
          <view v-for="(item, index) in sleepIndicators" :key="index" class="indicator-item r-50 bg-white p-40 mt-30">
            <view class="indicator-header">
              <view class="indicator-name flex jc-between ai-center" @tap="jumpDetail(item)">
                <text class="fs-36">{{ t(item.name) }}</text>
                <uv-icon name="arrow-right" color="#010101" size="14"></uv-icon>
              </view>
              <view class="indicator-score mt-50">
                <!-- <text class="fs-48">{{ item.score > 0 ? '+' + item.score : item.score }}</text> -->
                <text class="score-level fs-36 ml-10">{{ tt(item.level) }}</text>
              </view>
            </view>
            <score-progress-bar
              :styleVersion="2"
              :current-score="item.current ?? 0"
              :avg-score="item.avg ?? 0"
              :show-current-icon="item.current != null"
              :show-avg-icon="item.avg != null"
            />
          </view>
        </view>
      </view>

      <view class="module sleep-module mt-40">
        <view class="module-header flex jc-between ai-center">
          <view class="module-title fs-36">{{ t('活动') }}</view>
          <view class="module-legend flex ai-center">
            <view class="legend-item flex ai-center mr-20">
              <uv-image src="/static/images/icon11.png" width="16rpx" height="16rpx"></uv-image>
              <view class="legend-label ml-10">{{ t('前四周平均') }}</view>
            </view>
            <view class="legend-item flex ai-center">
              <uv-image src="/static/images/icon12.png" width="28rpx" height="28rpx"></uv-image>
              <view class="legend-label ml-10">{{ t('当前') }}</view>
            </view>
          </view>
        </view>

        <view class="indicator-list">
          <view v-for="(item, index) in activityIndicators" :key="index" class="indicator-item r-50 bg-white p-40 mt-30">
            <view class="indicator-header">
              <view class="indicator-name flex jc-between ai-center" @tap="jumpDetail(item)">
                <text class="fs-36">{{ t(item.name) }}</text>
                <uv-icon name="arrow-right" color="#010101" size="14"></uv-icon>
              </view>
              <view class="indicator-score mt-50">
                <!-- <text class="fs-48">{{ item.score > 0 ? '+' + item.score : item.score }}</text> -->
                <text class="score-level fs-36 ml-10">{{ tt(item.level) }}</text>
              </view>
            </view>
            <score-progress-bar
              :styleVersion="3"
              :current-score="item.current ?? 0"
              :avg-score="item.avg ?? 0"
              :show-current-icon="item.current != null"
              :show-avg-icon="item.avg != null"
            />
          </view>
        </view>
      </view>
    </view>
  </view>
</template>

<style>
.report-period {
  border: 2rpx solid #ffffff;
  background: #3475ff05;
  backdrop-filter: blur(122rpx);
  width: 392rpx;
  height: 106rpx;
  border-radius: 53rpx;
}
.circle-shadow-btn {
  box-shadow:
    inset 0 0 60rpx 0 #2e70fc,
    0 16rpx 40rpx 0 #2e70fc4d;
  border-radius: 50%;
}
.wave-progress-wrapper {
  padding: 0; /* 移除上下padding，让波浪只在填充部分显示 */
  background: rgba(255, 255, 255, 0.1);
  border-radius: 2rpx;
  overflow: hidden; /* 确保波浪不会溢出到容器外 */
}
</style>
