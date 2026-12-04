<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import { useI18n } from '@/i18n';
import { onBeforeUnmount } from 'vue';
import { ref, computed, watch, nextTick } from 'vue';
import { onLoad, onPageScroll, onShow, onUnload } from '@dcloudio/uni-app';
import { applyVitalSignsLineStyle, baseOption } from '@/homeDetail/vitalSigns/echartOptions';
import MetricYAxisLabels from './MetricYAxisLabels.vue';
import {
  applyMetricSleepRangeAxisStyle,
  buildMetricSleepTimelineAxis,
  compactMetricTimelineTicks,
  getMetricTimelineTicks,
  normalizeTimelineLabel
} from '@/homeDetail/vitalSigns/metricSleepTimelineAxis';
import { useRingBleStoreSdk } from '@/composables/useRingBleStoreSdk';
import { stopLegacyBloodOxygen } from '@/utils/stopLegacyBloodOxygen';
import { useRingBLE } from '@/composables/useRingBLE';
import { useUserStore } from '@/stores/user';
import { useRingStore } from '@/stores';
import { submitData } from '@/common/api/homeDetail';
import type { heartRateDetail, Point, sleepSegment } from '@/types/api/homeDetail';
import { cloneDeep } from 'lodash-es';
import Action from '@/components/action.vue';
import { formatBleErrorMessage } from '@/utils/bleError';
import { appendRingDiagnosticLog } from '@/utils/ringDiagnosticLog';
import {
  formatMetricRecordTime,
  getLatestSpo2Reading,
  getSubmitDeviceMac,
  isValidBloodOxygenValue,
  requestMetricRefresh
} from '@/composables/useRingMetricReadings';
import { useRwForegroundMeasurement } from '@/composables/useRwForegroundMeasurement';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import {
  getRemainingVitalMeasurementMs,
  MIN_VITAL_MEASUREMENT_DURATION_MS,
  MAX_VITAL_MEASUREMENT_DURATION_MS
} from '@/utils/measurementDuration';
import {
  ensureRingWornBeforeMeasurement,
  getRingMeasurementRecords,
  resolveRingWearState,
  showRingWearGuidance,
  type RingWearState
} from '@/utils/ringWearGate';
import { showRingConnectionTroubleshootingPrompt } from '@/utils/ringConnectionTroubleshooting';
import { notifyMeasurementSubmitted } from '@/utils/healthMetricsRefresh';
import {
  beginMeasurementIntent,
  endMeasurementIntent,
  ensureRingReadyForMeasurement,
  isMeasurementIntentPending
} from '@/composables/useRingMeasurementGate';

const { t } = useI18n();
const userStore = useUserStore();
const stopSdk = useRingBleStoreSdk();
const stopPending = ref(false);
const ringStore = useRingStore();
const {
  sendOxyGenCommand,
  refreshHealthData,
  waitForParsedData,
  queryCurrentWearState,
  isVitalMeasurementLocked,
  vitalMeasurementLockKind,
  isVitalMeasurementLockTokenActive,
  acquireVitalMeasurementLock,
  releaseVitalMeasurementLock,
  completeVitalMeasurement,
  syncVitalMeasurementLockWithLegacyBusy
} = useRingBLE();
const { runRwForegroundMeasurement, stopActiveRwMeasurement } = useRwForegroundMeasurement();
import echarts from '@/utils/echarts';
const props = defineProps({
  oxyGenData: {
    type: Object as () => heartRateDetail,
    default: () => ({})
  },
  isHeartTate: {
    type: Boolean,
    default: true
  },
  sleepSegmentObj: {
    type: Object as () => sleepSegment,
    default: () => ({})
  }
});
const popup = ref<any>(null);
const measurePopup = ref<any>(null);
const chartRef = ref<any>(null);
const oxyGen = ref(0);
const agreementChecked = ref(false);
// 测量状态：'idle' | 'measuring' | 'completed'
const measureStatus = ref('idle');
let vitalMeasurementLockToken = '';
// 是否为iOS的计算属性
const isIOS = computed(() => {
  const systemInfo = uni.getSystemInfoSync();
  return systemInfo.platform.toLowerCase().includes('ios');
});
const waitMeasurePopupClosed = () => new Promise<void>((resolve) => setTimeout(resolve, 80));
const showMeasureWaitingPopup = async () => {
  measurePopup.value?.close?.();
  await nextTick();
  await waitMeasurePopupClosed();
  popup.value?.open?.();
};
const metricAxisTicks = computed(() => {
  const chartData = Array.isArray(props.oxyGenData?.chartData) ? props.oxyGenData.chartData : [];
  return getMetricTimelineTicks(
    chartData,
    props.sleepSegmentObj,
    !props.isHeartTate,
    props.isHeartTate ? props.oxyGenData?.axisEndTime : undefined
  );
});
const visibleMetricAxisTicks = computed(() => compactMetricTimelineTicks(metricAxisTicks.value, props.isHeartTate ? 5 : 6));
const metricChartKey = computed(() => {
  const chartData = Array.isArray(props.oxyGenData?.chartData) ? props.oxyGenData.chartData : [];
  const lastPoint = chartData[chartData.length - 1] as any;
  const tickKey = visibleMetricAxisTicks.value.map((item) => item.label).join('|');
  return `${props.isHeartTate ? 'oxygen' : 'sleep-oxygen'}-${chartData.length}-${lastPoint?.time || ''}-${lastPoint?.value || ''}-${tickKey}`;
});
const formatIntegerStat = (value: unknown, fallback = '00') => {
  const numeric = Number(String(value ?? '').replace(/[^\d.-]/g, ''));
  return Number.isFinite(numeric) && numeric > 0 ? String(Math.round(numeric)) : fallback;
};
const formatIntegerRangeStat = (value: unknown, fallback = '00') => {
  const parts = String(value ?? '')
    .split('-')
    .map((item) => formatIntegerStat(item, ''));
  const validParts = parts.filter(Boolean);
  return validParts.length === 2 ? `${validParts[0]}-${validParts[1]}` : formatIntegerStat(value, fallback);
};
// 添加watch监听props变化
watch(
  () => [props.oxyGenData, props.sleepSegmentObj],
  async (newVal, oldVal) => {
    if (newVal !== oldVal) {
      // 当sleepDetailObj变化时，重新初始化图表
      await initChart();
    }
  },
  { deep: true }
);
const getProcessedOption = () => {
  const newOption = cloneDeep(baseOption);
  const chartData = Array.isArray(props.oxyGenData?.chartData) ? props.oxyGenData.chartData : [];
  const axisData = buildMetricSleepTimelineAxis(
    chartData,
    props.sleepSegmentObj,
    !props.isHeartTate,
    props.isHeartTate ? props.oxyGenData?.axisEndTime : undefined
  );
  let fullXData: string[] = [];
  let fullSeriesData: (number | null)[] = [];
  if (props.isHeartTate) {
    fullXData = axisData.xData;
    fullSeriesData = axisData.seriesData;
  } else if (chartData.length > 0) {
    // 有数据时使用实际数据
    fullXData = chartData.map((item: Point) => normalizeTimelineLabel(item.time));
    // fullSeriesData = props.oxyGenData?.chartData?.map((item: Point) => Number(item.value)) || [];
    fullSeriesData =
      chartData.map((item: Point) => {
        const value = Number(item.value);
        // 将0值替换为null，让ECharts跳过这些点
        return value === 0 ? null : value;
      }) || [];
  } else {
    // 没有数据时生成24小时的默认数据
    fullXData = Array.from({ length: 24 }, (_, i) => {
      const hour = i.toString().padStart(2, '0');
      return `${hour}:00`;
    });
  }
  // 1. 根据数据生成完整的x轴数据
  // const fullXData = props.oxyGenData?.chartData?.map((item: Point) => item.time?.toString() || '00:00') || [];
  // 2. 生成24小时完整的series数据（数值类型）
  // const fullSeriesData = props.oxyGenData?.chartData?.map((item: Point) => Number(item.value)) || [];
  // const fullSeriesData = [62, 60, 58, 59, 61, 63, 70, 75, 80, 78, 76, 72, 78, 82, 85, 83, 80, 77, 75, 73, 70, 68, 65, 63];
  // 3. 替换xAxis.data和series.data为完整数据
  // 波形仍使用接口原始点位；睡眠区间只用于外置时间轴标签，避免重采样导致折线消失。
  newOption.xAxis.data = fullXData;
  newOption.series[0].data = fullSeriesData as any;
  // 超过100，则y轴最大刻度显示120，6个刻度
  if (props.oxyGenData?.chartData && props.oxyGenData.chartData.length > 0) {
    // 过滤掉null值，计算有效数据的最大值
    const validData = fullSeriesData.filter((value) => value !== null && !isNaN(value)) as number[];
    if (validData.length > 0) {
      const maxValue = Math.max(...validData);

      // 如果最大值超过100，则动态调整Y轴最大值
      if (maxValue > 100) {
        // 直接设置Y轴最大值为120，使用6个刻度
        newOption.yAxis.max = 120;
        newOption.yAxis.splitNumber = 6;
      }
    }
  }
  newOption.yAxis = {
    ...newOption.yAxis,
    min: 60,
    max: 100,
    splitNumber: 4
  };
  // 4. 控制x轴只显示指定刻度（00:00/06:00/12:00/18:00/24:00）
  // 设置x轴
  newOption.xAxis.axisLabel = {
    ...newOption.xAxis.axisLabel,
    interval: 0,
    formatter: (value: string, index: number) => {
      const dataLength = newOption.xAxis.data.length;
      // 如果数据长度为24，则只显示指定刻度
      if (dataLength === 24) {
        return [0, 6, 12, 18, 23].includes(index) ? value : '';
      } else {
        // 数据长度不为24时，显示两端和部分中间刻度
        const firstIndex = 0;
        const lastIndex = dataLength - 1;

        // 总是显示第一个和最后一个刻度
        if (index === firstIndex || index === lastIndex) {
          return value;
        }
        // 根据数据长度决定中间显示几个刻度
        if (dataLength <= 5) {
          // 数据很少时，显示所有刻度
          return value;
        } else if (dataLength <= 10) {
          // 中等长度数据，显示中间1个刻度
          const midIndex = Math.floor(dataLength / 2);
          return index === midIndex ? value : '';
        } else {
          // 较长数据，显示中间2个刻度（四等分点）
          const midIndex = Math.floor(dataLength / 2);
          const quarter1 = Math.floor(dataLength / 4);
          const quarter3 = Math.floor((dataLength * 3) / 4);
          return index === quarter1 || index === quarter3 || index === midIndex ? value : '';
        }
      }
    }
  } as any;
  applyMetricSleepRangeAxisStyle(newOption, axisData);
  // 时间轴先确定布局，再统一套用新版折线样式，避免 grid 被旧配置覆盖。
  applyVitalSignsLineStyle(newOption, '#ff5a5f', 'bloodOxygen');
  return newOption;
};
const initChart = async () => {
  if (!chartRef.value) return;
  try {
    const pie = await chartRef.value.init(echarts);
    pie.setOption(getProcessedOption(), true);
  } catch {
    // 图表失败时保持页面可用，避免体验版输出原始运行时错误。
  }
};

let measureTimeout: any = null;
let measureCompleteTimer: any = null;
let isMeasureCompletePending = false;
let isMeasurementFinalizing = false;
let measureStartedAt = 0;
let measurementDeadlineAt = 0;
let measurementFlowStartedAt = 0;
let completedMeasurementReading: any = null;
let spo2FallbackReading: any = null;
let spo2FallbackLogged = false;
let wearGatePending = false;
let measurementRunToken = 0;
let pageAlive = true;
const measureReadyRetry = ref(false);
let wearConfirmedForRun = false;
const isRwDevice = () => resolveRingProtocol(userStore.deviceInfo as any) === 'rw';
const getBloodOxygenDiagnosticContext = (extra: Record<string, unknown> = {}) => {
  const deviceInfo = (userStore.deviceInfo || {}) as Record<string, any>;
  return {
    entry: 'realtime_blood_oxygen',
    occurredAt: new Date().toISOString(),
    userId: Number(userStore.userInfo?.id) || undefined,
    deviceMac:
      getSubmitDeviceMac(userStore, isIOS.value) || deviceInfo.mac || deviceInfo.uniMacId || deviceInfo.deviceId || '',
    deviceName: deviceInfo.name || '',
    protocol: resolveRingProtocol(deviceInfo),
    connected: Boolean(userStore.isConnected),
    measureStatus: measureStatus.value,
    wearConfirmedForRun,
    lockKind: vitalMeasurementLockKind.value,
    elapsedMs: measurementFlowStartedAt ? Date.now() - measurementFlowStartedAt : 0,
    measureElapsedMs: measureStartedAt ? Date.now() - measureStartedAt : 0,
    currentSpo2: getLatestSpo2ReadingFromStores()?.bloodOxygen ?? null,
    fallbackSpo2: spo2FallbackReading?.bloodOxygen ?? null,
    ...extra
  };
};
const logBloodOxygenAnomaly = (event: string, extra: Record<string, unknown> = {}) => {
  appendRingDiagnosticLog('VITAL OXYGEN', event, getBloodOxygenDiagnosticContext(extra));
};
const describeDiagnosticError = (error: unknown) => {
  if (error instanceof Error) return `${error.name}: ${error.message}`;
  return String(error ?? 'unknown error');
};
const stopRwBloodOxygenMeasurement = async (reason: string) => {
  try {
    await stopActiveRwMeasurement('RW VITAL');
  } catch (error) {
    logBloodOxygenAnomaly('blood-oxygen-release-error', {
      reason,
      error: describeDiagnosticError(error)
    });
  }
};
const showVitalMeasurementBusy = () => {
  uni.showToast({ title: t('设备正在测量，请稍候'), icon: 'none' });
};
const settleOwnVitalMeasurementLock = (reason: string) => {
  if (!vitalMeasurementLockToken) return;
  if (!isRwDevice() && syncVitalMeasurementLockWithLegacyBusy(vitalMeasurementLockToken) > 0) return;
  releaseVitalMeasurementLock(vitalMeasurementLockToken, reason);
  vitalMeasurementLockToken = '';
};
const completeOwnVitalMeasurement = () => {
  if (!vitalMeasurementLockToken) return;
  completeVitalMeasurement(vitalMeasurementLockToken);
  vitalMeasurementLockToken = '';
};
// 血氧命令包含完整采集窗口；第一帧只记录候选值，戒指熄灯并结束采集前
// 不关闭弹层、不跳转结果页，也不释放 BLE 独占锁。
const getMeasurementMinimumDurationMs = () => MIN_VITAL_MEASUREMENT_DURATION_MS;
const getLatestSpo2ReadingFromStores = () =>
  getLatestSpo2Reading(userStore, measureStartedAt) || getLatestSpo2Reading(ringStore, measureStartedAt);
const captureSpo2FallbackReading = () => {
  const latestStoredReading = getLatestSpo2Reading(userStore, 0) || getLatestSpo2Reading(ringStore, 0);
  if (latestStoredReading) {
    return { ...latestStoredReading };
  }
  const pageValue = Number(props.oxyGenData?.newValue);
  if (!isValidBloodOxygenValue(Number.isFinite(pageValue) ? pageValue : null)) return null;
  return {
    bloodOxygen: pageValue,
    timestamp: Date.now()
  };
};
const getCurrentBloodOxygenWearState = () => {
  if (isRwDevice()) return wearConfirmedForRun ? 'worn' : 'unknown';
  const userMeasurementRecords = getRingMeasurementRecords(userStore.receivedData || [], measureStartedAt);
  const ringMeasurementRecords = getRingMeasurementRecords(ringStore.receivedData || [], measureStartedAt);
  const normalizedMeasurementRecords = getRingMeasurementRecords(ringStore.normalizedData || [], measureStartedAt);
  const state = resolveRingWearState([...userMeasurementRecords, ...ringMeasurementRecords, ...normalizedMeasurementRecords]);
  if (state === 'not_worn' || state === 'charging') return state;
  return state === 'worn' || wearConfirmedForRun ? 'worn' : state;
};
const clearMeasureCompleteTimer = () => {
  if (!measureCompleteTimer) return;
  clearTimeout(measureCompleteTimer);
  measureCompleteTimer = null;
};
const stopMeasureForWearGate = async (wearState: Exclude<RingWearState, 'unknown' | 'worn'> | 'no_data') => {
  if (measureStatus.value !== 'measuring' || wearGatePending) return;
  logBloodOxygenAnomaly('blood-oxygen-wear-gate-blocked', { wearState });
  measurementRunToken += 1;
  wearGatePending = true;
  if (measureTimeout) {
    clearTimeout(measureTimeout);
    measureTimeout = null;
  }
  clearMeasureCompleteTimer();
  isMeasureCompletePending = false;
  isMeasurementFinalizing = false;
  popup.value?.close?.();
  measureStatus.value = 'idle';
  measureStartedAt = 0;
  measurementDeadlineAt = 0;
  wearConfirmedForRun = false;
  if (isRwDevice()) {
    await stopRwBloodOxygenMeasurement('wear-gate-blocked');
  }
  settleOwnVitalMeasurementLock('wear-gate-blocked');
  showRingWearGuidance(wearState);
  wearGatePending = false;
};
const startDirectBloodOxygenWearGate = (runToken: number) => {
  if (isRwDevice()) return;
  const pendingStatus = waitForParsedData(
    (parsed: any) => {
      if (runToken !== measurementRunToken || measureStatus.value !== 'measuring') return false;
      const sourceType = String(parsed?.sourceType || parsed?.type || parsed?.raw?.type || '');
      if (sourceType === 'active_OxyGenMeasure') {
        const wearState = resolveRingWearState([parsed]);
        return wearState === 'not_worn' || wearState === 'charging';
      }
      const name = String(parsed?.name || parsed?.metrics?.name || parsed?.raw?.name || '').toLowerCase();
      const statusCode = Number(parsed?.statusCode ?? parsed?.metrics?.statusCode ?? parsed?.raw?.statusCode);
      return (
        ['rw_health_data_ack', 'rw_health_data'].includes(sourceType) &&
        /blood[_-]?oxygen|spo2|oxygen/.test(name) &&
        statusCode === 0x31
      );
    },
    MAX_VITAL_MEASUREMENT_DURATION_MS,
    { replayRecent: false }
  );
  pendingStatus
    .then((parsed: any) => {
      if (runToken !== measurementRunToken || measureStatus.value !== 'measuring') return;
      const wearState = resolveRingWearState([parsed]);
      if (wearState === 'not_worn' || wearState === 'charging') {
        void stopMeasureForWearGate(wearState);
        return;
      }
      // RW NACK 当前固件没有更细的佩戴码，但可以确定本轮没有有效血氧。
      logBloodOxygenAnomaly('blood-oxygen-rw-nack-error', {
        parsedType: String(parsed?.sourceType || parsed?.type || ''),
        statusCode: Number(parsed?.statusCode ?? parsed?.metrics?.statusCode ?? parsed?.raw?.statusCode)
      });
      measurementRunToken += 1;
      if (measureTimeout) {
        clearTimeout(measureTimeout);
        measureTimeout = null;
      }
      clearMeasureCompleteTimer();
      popup.value?.close?.();
      measureStatus.value = 'idle';
      measureStartedAt = 0;
      measurementDeadlineAt = 0;
      isMeasurementFinalizing = false;
      void stopRwBloodOxygenMeasurement('rw-nack');
      settleOwnVitalMeasurementLock('wear-gate-no-data');
      showRingWearGuidance('no_data');
    })
    .catch(() => undefined);
};
const startMeasureFallbackTimer = () => {
  if (measureTimeout) {
    clearTimeout(measureTimeout);
  }
  const remainingMs = Math.max(0, measurementDeadlineAt - Date.now());
  if (remainingMs <= 0) {
    void completeMeasureWithLatestReading(true);
    return;
  }
  measureTimeout = setTimeout(() => {
    measureTimeout = null;
    if (measureStatus.value === 'measuring') {
      void completeMeasureWithLatestReading(true);
    }
  }, remainingMs);
};
const completeMeasureWithLatestReading = async (forceDeadline = false) => {
  if (measureStatus.value !== 'measuring' || isMeasurementFinalizing || (!forceDeadline && isMeasureCompletePending)) return;
  const wearState = getCurrentBloodOxygenWearState();
  if (wearState === 'not_worn' || wearState === 'charging') {
    await stopMeasureForWearGate(wearState);
    return;
  }
  if (wearState !== 'worn' && !forceDeadline) {
    if (Date.now() >= measurementDeadlineAt - 250) {
      await stopMeasureForWearGate('no_data');
    }
    return;
  }
  let latestReading = getLatestSpo2ReadingFromStores();
  if (!latestReading) {
    if (forceDeadline || Date.now() >= measurementDeadlineAt - 250) {
      if (spo2FallbackReading) {
        latestReading = {
          ...spo2FallbackReading,
          timestamp: Date.now(),
          fallback: true
        };
        if (!spo2FallbackLogged) {
          spo2FallbackLogged = true;
          logBloodOxygenAnomaly('blood-oxygen-fallback', {
            reason: 'current-window-no-valid-spo2',
            fallbackValue: spo2FallbackReading.bloodOxygen
          });
        }
      } else {
        await stopMeasureForWearGate('no_data');
        return;
      }
    } else {
      return;
    }
  }
  const remainingMs = forceDeadline ? 0 : getRemainingVitalMeasurementMs(measureStartedAt, getMeasurementMinimumDurationMs());
  if (remainingMs > 0) {
    isMeasureCompletePending = true;
    clearMeasureCompleteTimer();
    measureCompleteTimer = setTimeout(() => {
      measureCompleteTimer = null;
      isMeasureCompletePending = false;
      void completeMeasureWithLatestReading();
    }, remainingMs);
    return;
  }
  isMeasurementFinalizing = true;
  if (measureTimeout) {
    clearTimeout(measureTimeout);
    measureTimeout = null;
  }
  clearMeasureCompleteTimer();
  measurementDeadlineAt = 0;
  completedMeasurementReading = { ...latestReading };
  popup.value?.close();
  if (isRwDevice()) {
    await stopRwBloodOxygenMeasurement('measurement-completed');
  }
  completeOwnVitalMeasurement();
  measureStatus.value = 'completed';
};
const completeMeasureWhenLatestReadingReady = async () => {
  if (!getLatestSpo2ReadingFromStores()) return;
  await completeMeasureWithLatestReading();
};
const cancelMeasurement = async () => {
  if (stopPending.value) return;
  measurementRunToken += 1;
  if (measureTimeout) {
    clearTimeout(measureTimeout);
    measureTimeout = null;
  }
  clearMeasureCompleteTimer();
  isMeasureCompletePending = false;
  isMeasurementFinalizing = false;
  popup.value?.close?.();
  if (measureStatus.value !== 'measuring' && !(isVitalMeasurementLocked.value && vitalMeasurementLockKind.value === 'blood_oxygen')) return;
  measureStatus.value = 'idle';
  measureStartedAt = 0;
  measurementDeadlineAt = 0;
  wearConfirmedForRun = false;
  if (!isRwDevice()) {
    stopPending.value = true;
    try {
      const deviceId = String(ringStore.deviceInfo?.deviceId || userStore.deviceInfo?.deviceId || '');
      if (!deviceId) throw new Error('连接已断开，无法确认设备停止');
      appendRingDiagnosticLog('L19 BLE','blood-oxygen-stop-request',{deviceId});
      await stopLegacyBloodOxygen(stopSdk, deviceId);
      appendRingDiagnosticLog('L19 BLE','blood-oxygen-stop-confirmed',{deviceId});
      if (vitalMeasurementLockToken) {
        releaseVitalMeasurementLock(vitalMeasurementLockToken, 'device-stop-confirmed');
        vitalMeasurementLockToken = '';
      }
      uni.showToast({ title: '设备已确认结束测量', icon: 'none' });
    } catch (error: any) {
      appendRingDiagnosticLog('L19 BLE','blood-oxygen-stop-unconfirmed',{});
      settleOwnVitalMeasurementLock('stop-unconfirmed');
      uni.showModal({ title:'停止尚未确认', content:error?.message || '请等待本轮采集结束后重试', showCancel:false });
    } finally { stopPending.value = false; }
    return;
  }
  await stopRwBloodOxygenMeasurement('user-cancelled');
  settleOwnVitalMeasurementLock('user-cancelled');
  uni.showToast({ title: t('已结束测量'), icon: 'none' });
};
// 开始测量
const reopenActiveMeasurement = () => {
  if (isVitalMeasurementLocked.value && vitalMeasurementLockKind.value === 'blood_oxygen') { void showMeasureWaitingPopup(); }
};
uni.$on('qkeer:reopen-vital-measurement', reopenActiveMeasurement);
onBeforeUnmount(() => uni.$off('qkeer:reopen-vital-measurement', reopenActiveMeasurement));
const handleMeasure = () => {
  if (stopPending.value) return;
  if (isVitalMeasurementLocked.value) {
    uni.$emit('qkeer:reopen-vital-measurement');
    return;
  }
  // 如果勾选了不再提示，直接开始测量
  if (agreementChecked.value) {
    startMeasure();
  } else {
    // 否则显示提示弹窗
    measurePopup.value.open();
  }
};
const startMeasure = async () => {
  if (measureStatus.value === 'measuring') {
    await showMeasureWaitingPopup();
    return;
  }
  measurePopup.value?.close?.();
  measurementFlowStartedAt = Date.now();
  spo2FallbackLogged = false;
  const hasDeviceIdentity = Boolean(
    getSubmitDeviceMac(userStore, isIOS.value) ||
      (userStore.deviceInfo as any)?.deviceId ||
      (ringStore.boundDevice as any)
  );
  if (!hasDeviceIdentity) {
    logBloodOxygenAnomaly('blood-oxygen-connection-error', { reason: 'missing-device-mac' });
    await showRingConnectionTroubleshootingPrompt();
    return;
  }
  if (!beginMeasurementIntent('blood_oxygen')) {
    // 已有一个测量意图在等待链路：按钮已显示“连接中”，不要再弹提示。
    return;
  }
  measureReadyRetry.value = false;
  try {
    // 回前台时链路可能仍在恢复：排队等它就绪，连上后自动继续。
    const ready = await ensureRingReadyForMeasurement({ loadingTitle: t('正在连接设备...') });
    if (!pageAlive) return;
    if (!ready) {
      logBloodOxygenAnomaly('blood-oxygen-ready-check-failed', { reason: 'link-not-ready' });
      // 静默失败：按钮显示“重试”，不要用超时提示或排查弹窗打断用户。
      measureReadyRetry.value = true;
      return;
    }
    if (!getSubmitDeviceMac(userStore, isIOS.value)) {
      logBloodOxygenAnomaly('blood-oxygen-connection-error', { reason: 'missing-device-mac-after-wait' });
      await showRingConnectionTroubleshootingPrompt();
      return;
    }
    const acquiredLockToken = acquireVitalMeasurementLock('blood_oxygen');
    if (!acquiredLockToken) {
      logBloodOxygenAnomaly('blood-oxygen-lock-blocked', {
        reason: 'measurement-lock-unavailable',
        activeLockKind: vitalMeasurementLockKind.value
      });
      showVitalMeasurementBusy();
      return;
    }
    vitalMeasurementLockToken = acquiredLockToken;
  } finally {
    endMeasurementIntent('blood_oxygen');
  }
  // 保存测量开始前该用户最近一次有效血氧；仅在完整采集窗口结束仍无合法值时使用。
  spo2FallbackReading = captureSpo2FallbackReading();

  // 预检本身会下发探测命令；先确认锁还在，避免链路刚断开时白跑一轮。
  if (!isVitalMeasurementLockTokenActive(vitalMeasurementLockToken)) {
    vitalMeasurementLockToken = '';
    logBloodOxygenAnomaly('blood-oxygen-lock-lost', { reason: 'lock-released-before-preflight' });
    uni.showToast({ title: t('设备未连接，请靠近设备后重试'), icon: 'none' });
    return;
  }

  let passedWearPreflight = false;
  try {
    const measurementProtocol = resolveRingProtocol(userStore.deviceInfo as any);
    if (measurementProtocol === 'rw') {
      logBloodOxygenAnomaly('blood-oxygen-wear-preflight-bypassed', {
        reason: 'rw-no-readable-wear-state',
        evidence: '0x70-timeout;0x0268-static-config'
      });
    }
    passedWearPreflight = await ensureRingWornBeforeMeasurement(
      () => queryCurrentWearState('blood_oxygen'),
      { protocol: measurementProtocol }
    );
  } catch (error) {
    logBloodOxygenAnomaly('blood-oxygen-preflight-error', {
      error: describeDiagnosticError(error)
    });
    settleOwnVitalMeasurementLock('wear-preflight-error');
    showRingWearGuidance('no_data');
    return;
  }
  if (!passedWearPreflight) {
    logBloodOxygenAnomaly('blood-oxygen-preflight-wear-blocked', {
      reason: 'wear-preflight-rejected'
    });
    settleOwnVitalMeasurementLock('wear-preflight-blocked');
    return;
  }
  // 佩戴预检期间链路可能掉线，锁会被自动释放；token 失效就不要继续下发命令。
  if (!pageAlive) {
    settleOwnVitalMeasurementLock('page-unload');
    return;
  }
  if (!isVitalMeasurementLockTokenActive(vitalMeasurementLockToken)) {
    vitalMeasurementLockToken = '';
    logBloodOxygenAnomaly('blood-oxygen-lock-lost', { reason: 'lock-released-during-preflight' });
    uni.showToast({ title: t('设备未连接，请靠近设备后重试'), icon: 'none' });
    return;
  }
  if (!isRwDevice()) syncVitalMeasurementLockWithLegacyBusy(vitalMeasurementLockToken);
  wearConfirmedForRun = true;

  // 清除可能残留的旧定时器
  if (measureTimeout) {
    clearTimeout(measureTimeout);
  }
  clearMeasureCompleteTimer();
  isMeasureCompletePending = false;
  isMeasurementFinalizing = false;
  wearGatePending = false;

  measureStatus.value = 'measuring';
  measurementRunToken += 1;
  const runToken = measurementRunToken;
  measureStartedAt = Date.now();
  measurementDeadlineAt = measureStartedAt + MAX_VITAL_MEASUREMENT_DURATION_MS;
  completedMeasurementReading = null;

  await showMeasureWaitingPopup();
  startMeasureFallbackTimer();
  startDirectBloodOxygenWearGate(runToken);
  // 发送测量命令
  try {
    if (isRwDevice()) {
      await runRwForegroundMeasurement('blood_oxygen', {
        startedAt: measureStartedAt,
        timeoutMs: MAX_VITAL_MEASUREMENT_DURATION_MS,
        minActiveMs: MIN_VITAL_MEASUREMENT_DURATION_MS,
        measureStatus: () => measureStatus.value,
        source: 'RW VITAL'
      });
      await completeMeasureWhenLatestReadingReady();
      return;
    }
    await requestMetricRefresh(refreshHealthData, sendOxyGenCommand, {
      expectedSteps: 'blood_oxygen',
      acceptPending: false
    });
    await completeMeasureWhenLatestReadingReady();
  } catch (error) {
    if (measureStatus.value !== 'measuring' || isMeasurementFinalizing) return;
    // 命令 Promise 可能在 watcher 执行前因 NACK/超时拒绝。
    // 先用本轮回包判断佩戴状态，不要先清空 measureStartedAt。
    const wearState = getCurrentBloodOxygenWearState();
    logBloodOxygenAnomaly('blood-oxygen-command-error', {
      error: describeDiagnosticError(error),
      wearState
    });
    if (wearState === 'not_worn' || wearState === 'charging') {
      await stopMeasureForWearGate(wearState);
      return;
    }
    popup.value?.close();
    if (isRwDevice()) {
      await stopRwBloodOxygenMeasurement('command-failed');
    }
    settleOwnVitalMeasurementLock('command-failed');
    measureStatus.value = 'idle';
    measurementRunToken += 1;
    measureStartedAt = 0;
    measurementDeadlineAt = 0;
    wearConfirmedForRun = false;
    const errorText = formatBleErrorMessage(error, '测量指令发送失败');
    const isConnectionFailure =
      !userStore.isConnected || /连接|蓝牙|GATT|服务未就绪|not connected|10003|10004|10006/i.test(errorText);
    if (isConnectionFailure) {
      await showRingConnectionTroubleshootingPrompt();
    } else {
      // 设备已连接但本轮没有有效血氧，给出佩戴指引，不用技术错误提示覆盖门禁。
      showRingWearGuidance('no_data');
    }
    return;
  }

  if (!measureTimeout && measureStatus.value === 'measuring') {
    startMeasureFallbackTimer();
  }
};
// 监听 userStore.receivedData 变化,
watch(
  () => [userStore.receivedData, userStore.latestMetrics, userStore.healthData, ringStore.receivedData, ringStore.normalizedData],
  (newData) => {
    if (measureStatus.value !== 'measuring') return;

    const wearState = getCurrentBloodOxygenWearState();
    if (wearState === 'not_worn' || wearState === 'charging') {
      void stopMeasureForWearGate(wearState);
      return;
    }

    const latestReading = getLatestSpo2ReadingFromStores();
    if (wearState === 'worn' && latestReading) {
      void completeMeasureWithLatestReading();
      return;
    }
  },
  { deep: true }
);
// 监听测量状态变化，在测量完成时调用接口
watch(
  () => measureStatus.value,
  async (newStatus, oldStatus) => {
    if (newStatus === 'completed' && oldStatus !== 'completed') {
      const latest: any = completedMeasurementReading;
      // 无效数据（包括 0）跳过，由 latest?.bloodOxygen > 0 判断
      if (!(latest?.bloodOxygen > 0)) {
        logBloodOxygenAnomaly('blood-oxygen-invalid-result-error', {
          result: latest?.bloodOxygen ?? null,
          fallback: Boolean(latest?.fallback)
        });
        measureStatus.value = 'idle';
        showRingWearGuidance('no_data');
        return;
      }

      if (latest?.bloodOxygen > 0) {
        oxyGen.value = latest.bloodOxygen;
        uni.showToast({ title: t('测量完成'), icon: 'none' });
        // 调用提交数据的接口
        try {
          uni.showLoading({ title: t('提交中...') });
          const recordTime = formatMetricRecordTime(latest.timestamp || Date.now());
          const submitDeviceMac = getSubmitDeviceMac(userStore, isIOS.value);
          await submitData({
            deviceMac: submitDeviceMac,
            dataList: [
              {
                recordTime: recordTime,
                spo2: latest.bloodOxygen
              }
            ]
          });
          notifyMeasurementSubmitted({
            deviceMac: submitDeviceMac,
            recordTime,
            metric: 'bloodOxygen'
          });
        } catch (error) {
          logBloodOxygenAnomaly('blood-oxygen-submit-error', {
            error: describeDiagnosticError(error),
            result: latest.bloodOxygen,
            fallback: Boolean(latest?.fallback)
          });
          uni.showToast({ title: t('测量已完成，数据稍后同步'), icon: 'none' });
        } finally {
          uni.hideLoading();
          jumpDetail();
        }
      }
    }
  },
  { immediate: false }
);
// 动态文本（计算属性）
const measureText = computed(() => {
  const hasDeviceIdentity = Boolean(
    getSubmitDeviceMac(userStore, isIOS.value) || (userStore.deviceInfo as any)?.deviceId
  );
  if (!hasDeviceIdentity) {
    return t('未连接');
  }
  // legacy 数值返回后的共享锁仅用于保护固件命令通道，不能显示为仍在测量。
  if (measureStatus.value === 'measuring') return t('血氧测量中');
  if (isMeasurementIntentPending() || userStore.reconnectStatus === 'reconnecting') return t('连接中');
  if (measureReadyRetry.value && !userStore.isConnected) return t('重试');
  return t('测量');
});
const jumpDetail = () => {
  (uni as any).$uv.route('/homeDetail/vitalSignsHeartDetail/oxyGenDetail', {
    oxyGen: oxyGen.value
  });
};
onLoad(() => {});
onShow(async () => {
  pageAlive = true;
  // 测量中切到后台再回来时不能作废本轮测量：后台那轮还在等设备回帧。
  if (measureStatus.value === 'measuring') return;
  measurementRunToken += 1;
  clearMeasureCompleteTimer();
  isMeasureCompletePending = false;
  isMeasurementFinalizing = false;
  wearGatePending = false;
  wearConfirmedForRun = false;
  spo2FallbackReading = null;
  spo2FallbackLogged = false;
  measurementFlowStartedAt = 0;
  measureStatus.value = 'idle';
  measureStartedAt = 0;
  measurementDeadlineAt = 0;
  popup.value?.close?.();
});
onUnload(() => {
  pageAlive = false;
  endMeasurementIntent('blood_oxygen');
  measurementRunToken += 1;
  if (measureTimeout) {
    clearTimeout(measureTimeout);
  }
  clearMeasureCompleteTimer();
  isMeasureCompletePending = false;
  spo2FallbackReading = null;
  spo2FallbackLogged = false;
  measurementFlowStartedAt = 0;
  void stopRwBloodOxygenMeasurement('page-unload');
  if (isRwDevice()) settleOwnVitalMeasurementLock('page-unload');
});
</script>
<template>
  <view class="score-card mb-30">
    <view class="metric-header">
      <view class="metric-title">{{ t('血氧饱和度') }}<slot></slot></view>
      <view class="textBox" :class="{ 'is-measure-locked': isVitalMeasurementLocked }" @tap="handleMeasure" v-if="isHeartTate">
        <uv-image src="/static/images/homeDetail/oxygen.png" width="40rpx" height="40rpx" mode="aspectFit"></uv-image>
        <text>{{ measureText }}</text>
      </view>
    </view>
    <view class="metric-body" @click="jumpDetail">
      <view class="metric-current">
        <uv-image src="/static/images/homeDetail/oxygen.png" width="44rpx" height="44rpx" mode="aspectFit"></uv-image>
        <view class="metric-current-copy">
          <text class="metric-current-value">{{ formatIntegerStat(isHeartTate ? oxyGenData?.newValue : oxyGenData?.avgValue) }}</text>
          <text class="metric-current-unit">%</text>
        </view>
      </view>

      <view class="metric-chart-wrap">
        <MetricYAxisLabels :min="60" :max="100" :split-number="4" />
        <view class="metric-echart-box flex ai-center jc-center">
          <l-echart :key="metricChartKey" ref="chartRef" @finished="initChart" style="width: 100%; height: 340rpx; margin: 0"></l-echart>
        </view>
        <view v-if="visibleMetricAxisTicks.length" class="metric-time-axis">
          <text
            v-for="tick in visibleMetricAxisTicks"
            :key="tick.key"
            class="metric-time-tick"
            :style="{ left: `${tick.left}%`, transform: tick.isFirst ? 'translateX(0)' : tick.isLast ? 'translateX(-100%)' : 'translateX(-50%)' }"
          >{{ tick.label }}</text>
        </view>
      </view>

      <view class="stats">
        <view class="stat-item">
          <view class="stat-value">{{ formatIntegerStat(oxyGenData.avgValue) }}</view>
          <view class="stat-label">{{ t('平均血氧') }}</view>
        </view>
        <view class="stat-item">
          <view class="stat-value">{{ formatIntegerRangeStat(oxyGenData.avgValueRange) }}</view>
          <view class="stat-label">{{ t('平均范围') }}</view>
        </view>
      </view>
    </view>
    <uv-popup ref="popup" mode="center" round="10rpx" :overlay="true" :closeOnClickOverlay="false" :safeAreaInsetBottom="false">
      <view class="p-30 flex fd-c ai-center" style="background: #030305e6">
        <!-- 添加heartbeat-animation类名 -->
        <view class="heartbeat-animation">
<uv-image src="/static/images/homeDetail/oxygen.png" width="45rpx" height="45rpx" mode="aspectFit"></uv-image>
        </view>
        <view class="ml-20 t-white">{{ t('血氧测量中...') }}</view>
        <view class="measurement-exit" @tap.stop="cancelMeasurement">{{ stopPending ? t('正在结束…') : t('立即结束') }}</view>
      </view>
    </uv-popup>
    <uv-popup round="20" ref="measurePopup" mode="center">
      <Action
        :title="t('血氧测量提示')"
        :agreementChecked="agreementChecked"
        @update:agreementChecked="agreementChecked = $event"
        @confirm="startMeasure"
        @close="measurePopup?.close()"
      />
    </uv-popup>
  </view>
</template>

<style lang="scss" scoped>
.heartbeat-animation {
  animation: heartbeat 1.5s ease-in-out infinite;
}
.is-measure-locked {
  opacity: 0.55;
}
.measurement-exit {
  margin-top: 24rpx;
  padding: 10rpx 28rpx;
  border: 1rpx solid rgba(255, 255, 255, 0.65);
  border-radius: 28rpx;
  color: #fff;
  font-size: 24rpx;
}

@keyframes heartbeat {
  0%,
  100% {
    transform: translateY(0);
  }
  50% {
    transform: translateY(-10rpx); /* 上下移动10rpx */
  }
}
.score-card {
  margin-top: 30rpx;
  border-radius: 44rpx;
  background-color: #fff;
  padding: 34rpx 30rpx 38rpx;
  box-sizing: border-box;
  overflow: hidden;
}

.metric-header {
  min-height: 68rpx;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.metric-title {
  display: flex;
  align-items: center;
  color: #111827;
  font-size: 38rpx;
  font-weight: 500;
  line-height: 1.2;
}

.textBox {
  min-height: 68rpx;
  background-color: #fff0f1;
  border-radius: 26rpx;
  padding: 0 22rpx;
  display: flex;
  align-items: center;
  gap: 8rpx;
  color: #ff5959;
  font-size: 28rpx;
  cursor: pointer;
}

.metric-body {
  width: 100%;
}

.metric-current {
  min-height: 94rpx;
  margin-top: 8rpx;
  display: flex;
  align-items: center;
  justify-content: center;
}

.metric-current-copy {
  margin-left: 14rpx;
  display: flex;
  align-items: baseline;
}

.metric-current-value {
  color: #050505;
  font-size: 54rpx;
  font-weight: 500;
  line-height: 1;
}

.metric-current-unit {
  margin-left: 6rpx;
  color: #9ca3af;
  font-size: 24rpx;
}

.stats {
  display: flex;
  justify-content: space-around;
  align-items: center;
  margin-top: 24rpx;
}

.stat-item {
  text-align: center;
}

.stat-value {
  font-size: 36rpx;
  font-weight: 600;
  color: #333;
  line-height: 1.2;
}

.stat-label {
  font-size: 24rpx;
  color: #999;
  margin-top: 8rpx;
}

.metric-chart-wrap {
  width: 100%;
  position: relative;
  height: 382rpx;
}

.metric-echart-box {
  width: 100%;
  height: 340rpx;
}

.metric-time-axis {
  position: absolute;
  left: 92rpx;
  right: 20rpx;
  bottom: 10rpx;
  height: 24rpx;
  color: #9ca3af;
  font-size: 20rpx;
  line-height: 1;
}

.metric-time-tick {
  position: absolute;
  top: 0;
  white-space: nowrap;
}
</style>
