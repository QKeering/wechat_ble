<script setup lang="ts">
import '@/homeDetail/i18n/pack';
import RecordDateCalendar from '@/components/RecordDateCalendar.vue';
import { useAppearance } from '@/appearance/useAppearance';
const { isV13 } = useAppearance();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { ref, computed, watch } from 'vue';
import { onLoad, onPageScroll, onShow, onReachBottom, onPullDownRefresh, onUnload } from '@dcloudio/uni-app';
import homeHeartChart from '@/components/homeHeartChart.vue';
import HeartRate from '@/homeDetail/vitalSigns/components/heartRate.vue';
import oxyGen from '@/homeDetail/vitalSigns/components/oxyGen.vue';
import heartRateVariability from '@/homeDetail/vitalSigns/components/heartRateVariability.vue';
import temperature from '@/homeDetail/vitalSigns/components/temperature.vue';
import { getDateInfo, getYesterday, getBeforeYesterday, formatLocalDate } from '@/utils/utils.js';
import { getHeartRateDetail, getBloodOxygenDetail, getBodyTemperatureDetail, getHrvDetail, getVitalSign } from '@/common/api/homeDetail';
import type { heartRateDetail, Point, vitalSignType } from '@/types/api/homeDetail';
import { useUserStore } from '@/stores/user';
import { useRingStore } from '@/stores';
import { useRingBLE } from '@/composables/useRingBLE';
import { useRingBusinessHistoryPageSync, type HistoryPageSilentRequestConfig } from '@/composables/useRingBusinessHistoryPageSync';
import { useI18n } from '@/i18n';
import { formatBleErrorMessage } from '@/utils/bleError';
import { appendRingDiagnosticLog, RW_DIAGNOSTIC_BUILD_TAG } from '@/composables/useRwForegroundMeasurement';
import { resolveRingProtocol } from '@/sdk/ring-ble';
import { withMetricDetailFallback } from '@/homeDetail/vitalSignsHeartDetail/metricFallback';
import {
  HEALTH_METRICS_RECORDED_EVENT,
  readHealthMetricsRecordedAt,
  type HealthMetricsRecordedPayload
} from '@/utils/healthMetricsRefresh';
import { hasQKeerL19SeDevice } from '@/utils/deviceCapabilities';

import DetailInfo from '@/components/DetailInfo.vue';
import {usePopupFixer} from '@/hooks/usePopupFixer'

const { t } = useI18n();

const { isDeviceConnected, autoConnectLastDevice, deviceInfo: ringDeviceInfo } = useRingBLE();
const userStore = useUserStore();
const ringStore = useRingStore();
const ringBleBridge = useRingBusinessHistoryPageSync();
const scrollTop = ref<number>(0);

const { isPopupActive, fixedPageStyle } = usePopupFixer()

const calendar = ref<any>(null);

const today = ref(new Date());
const yesterday = ref(getYesterday(today.value));
const beforeYesterday = ref(getBeforeYesterday(today.value));
const calendarEndDate = formatLocalDate(today.value);

// 计算日期信息（星期+日）
const yesterdayInfo = ref(getDateInfo(yesterday.value));
const beforeYesterdayInfo = ref(getDateInfo(beforeYesterday.value));

// 当前选中的日期索引（0:前天，1:昨天，2:今天）
const selectedDayIndex = ref(2);

const heartRateObj = ref<heartRateDetail>({});
const oxyGenObj = ref<heartRateDetail>({});
const temperatureObj = ref<heartRateDetail>({});
const hrvObj = ref<heartRateDetail>({});
const extendedVitalObj = ref<vitalSignType>({});
const isVitalSignsLoading = ref(true);

const getMetricNumber = (value: unknown) => {
  if (value == null || value === '') return null;
  const numeric = Number(String(value).replace(/[^\d.-]/g, ''));
  return Number.isFinite(numeric) && numeric > 0 ? numeric : null;
};
const RW_BLOOD_PRESSURE_STATUS_BYTES = new Set([0x11, 0x31]);
const getObjectValue = (source: unknown, key: string) =>
  source && typeof source === 'object' ? (source as Record<string, any>)[key] : undefined;
const getFirstObjectMetricValue = (sources: unknown[], keys: string[]) => {
  for (const source of sources) {
    for (const key of keys) {
      const value = getObjectValue(source, key);
      if (value !== undefined && value !== null && value !== '') return value;
    }
  }
  return undefined;
};
const getExtendedVitalValue = (...keys: string[]) => getFirstObjectMetricValue([extendedVitalObj.value], keys);
const getCachedMetricValue = (...keys: string[]) => getFirstObjectMetricValue([userStore.healthData, userStore.latestMetrics], keys);
const getVitalFallbackValue = (...values: unknown[]) => {
  if (isVitalSignsLoading.value) return null;
  return values.find((value) => getMetricNumber(value) !== null);
};
const getObjectValueByKeys = (source: Record<string, any> | null | undefined, keys: string[]) => {
  for (const key of keys) {
    const value = source?.[key];
    if (value !== undefined && value !== null && value !== '') return value;
  }
  return undefined;
};
const formatIntegerMetricValue = (value: unknown, fallback = '00') => {
  const metric = getMetricNumber(value);
  return metric ? String(Math.round(metric)) : fallback;
};
const formatTemperatureValue = (value: unknown, fallback = '00') => {
  const metric = getMetricNumber(value);
  return metric ? `${metric.toFixed(1)}°C` : fallback;
};
const withMetricFallback = (source: heartRateDetail, value: unknown, extra: Record<string, any> = {}) => {
  const metric = getMetricNumber(value);
  if (!metric) return source;
  return {
    ...source,
    newValue: getMetricNumber((source as any)?.newValue) ? (source as any).newValue : metric,
    avgValue: getMetricNumber((source as any)?.avgValue) ? (source as any).avgValue : metric,
    maxValue: getMetricNumber((source as any)?.maxValue) ? (source as any).maxValue : metric,
    ...extra
  } as heartRateDetail;
};
const getVitalMetricPayloadObject = (response: unknown) => {
  if (!response || typeof response !== 'object' || Array.isArray(response)) return null;
  const root = response as Record<string, any>;
  const payload = root.data ?? root.result ?? root.body ?? root.payload ?? root;
  return payload && typeof payload === 'object' && !Array.isArray(payload) ? (payload as Record<string, any>) : root;
};
const getFirstArrayByKeys = (source: any, keys: string[]) => {
  if (!source || typeof source !== 'object') return undefined;
  if (Array.isArray(source)) return source;
  for (const key of keys) {
    const value = source[key];
    if (Array.isArray(value)) return value;
  }
  return undefined;
};
const getVitalMetricChartArray = (response: unknown) => {
  if (Array.isArray(response)) return response;
  const root = response as Record<string, any>;
  const payload = getVitalMetricPayloadObject(response);
  const candidates = [
    root,
    root?.data,
    root?.result,
    root?.body,
    root?.payload,
    payload,
    payload?.data,
    payload?.result,
    payload?.body,
    payload?.payload
  ];
  for (const candidate of candidates) {
    const chartData = getFirstArrayByKeys(candidate, ['chartData', 'chart_data', 'list', 'records', 'items', 'points', 'data']);
    if (chartData) return chartData;
  }
  return [];
};
const normalizeVitalMetricPoint = (item: any, index: number, valueKeys: string[]) => {
  if (!item || typeof item !== 'object') {
    return { time: `${index}`, value: item };
  }
  const time = getObjectValueByKeys(item, [
    'time',
    'recordTime',
    'record_time',
    'collectTime',
    'collect_time',
    'createTime',
    'create_time',
    'dateTime',
    'datetime',
    'timestamp',
    'x',
    'name'
  ]);
  const value = getObjectValueByKeys(item, valueKeys.concat(['value', 'y', 'data']));
  return {
    ...item,
    time: time ?? item.time ?? '',
    value: value ?? item.value ?? ''
  };
};
const VITAL_DAY_MINUTES = 24 * 60;
const parseVitalClockMinutes = (value: unknown): number | null => {
  if (value == null || value === '') return null;
  if (typeof value === 'number' && Number.isFinite(value)) {
    const timestamp = value < 1_000_000_000_000 ? value * 1000 : value;
    const date = new Date(timestamp);
    if (!Number.isNaN(date.getTime())) return date.getHours() * 60 + date.getMinutes();
  }
  const text = String(value).trim();
  if (/^\d+$/.test(text) && text.length >= 10) {
    const numeric = Number(text);
    const timestamp = numeric < 1_000_000_000_000 ? numeric * 1000 : numeric;
    const date = new Date(timestamp);
    if (!Number.isNaN(date.getTime())) return date.getHours() * 60 + date.getMinutes();
  }
  const match = text.match(/(\d{1,2}):(\d{2})(?::(\d{2}))?/);
  if (!match) return null;
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  const second = Number(match[3] || 0);
  if (!Number.isFinite(hour) || !Number.isFinite(minute) || hour < 0 || hour > 23 || minute < 0 || minute > 59) {
    return null;
  }
  return hour * 60 + minute + Math.floor(second / 60);
};
const formatVitalAxisClock = (minutes: number) => {
  if (minutes >= VITAL_DAY_MINUTES) return '24:00';
  const normalized = Math.max(0, Math.min(VITAL_DAY_MINUTES - 1, Math.round(minutes)));
  const hour = Math.floor(normalized / 60);
  const minute = normalized % 60;
  return `${hour.toString().padStart(2, '0')}:${minute.toString().padStart(2, '0')}`;
};
const getVitalAxisEndMinutes = (isoDate: string) => {
  if (isoDate !== formatLocalDate(new Date())) return VITAL_DAY_MINUTES;
  const now = new Date();
  return Math.max(1, now.getHours() * 60 + now.getMinutes());
};
const applyVitalMetricTimeWindow = (detail: heartRateDetail, isoDate: string) => {
  const endMinutes = getVitalAxisEndMinutes(isoDate);
  const chartData = Array.isArray(detail.chartData)
    ? detail.chartData.filter((point: Point) => {
        if (endMinutes >= VITAL_DAY_MINUTES) return true;
        const minutes = parseVitalClockMinutes(point?.time);
        return minutes == null || minutes <= endMinutes;
      })
    : [];
  return {
    ...detail,
    chartData,
    axisStartTime: '00:00',
    axisEndTime: '24:00'
  } as heartRateDetail;
};
const withSelectedVitalAxisMeta = (detail: heartRateDetail) => {
  return {
    ...detail,
    axisStartTime: detail.axisStartTime || '00:00',
    axisEndTime: detail.axisEndTime || '24:00'
  } as heartRateDetail;
};
const normalizeVitalMetricDetail = (response: unknown, valueKeys: string[]) => {
  const payload = getVitalMetricPayloadObject(response) || {};
  const chartData = getVitalMetricChartArray(response).map((item, index) => normalizeVitalMetricPoint(item, index, valueKeys));
  return {
    ...(payload as Record<string, any>),
    chartData
  } as heartRateDetail;
};
const summarizeVitalMetricResponse = (response: unknown) => {
  const payload = getVitalMetricPayloadObject(response);
  const chartArray = getVitalMetricChartArray(response);
  return {
    hasResponse: response !== null && response !== undefined,
    rootType: Array.isArray(response) ? 'array' : typeof response,
    payloadKeys: payload ? Object.keys(payload).slice(0, 18) : [],
    sourceChartDataCount: chartArray.length,
    sourceChartDataHead: chartArray.slice(0, 3)
  };
};
const heartRateDisplayObj = computed(() => {
  const data = withMetricFallback(
    heartRateObj.value,
    getVitalFallbackValue(
      getExtendedVitalValue('heartRateAvg', 'heartRate'),
      userStore.healthData?.heartRate,
      userStore.latestMetrics?.heartRate
    )
  );
  return withSelectedVitalAxisMeta({
    ...data,
    avgValue: formatIntegerMetricValue((data as any)?.avgValue)
  } as heartRateDetail);
});
const oxyGenDisplayObj = computed(() => {
  const data = withMetricFallback(
    oxyGenObj.value,
    getVitalFallbackValue(
      getExtendedVitalValue('spo2Avg', 'spo2', 'bloodOxygen', 'bloodOxygenSaturation'),
      userStore.healthData?.bloodOxygen,
      userStore.healthData?.bloodOxygenSaturation,
      userStore.latestMetrics?.bloodOxygen
    ),
    {
      avgValueRange: (oxyGenObj.value as any)?.avgValueRange || '95-100'
    }
  );
  return withSelectedVitalAxisMeta({
    ...data,
    avgValue: formatIntegerMetricValue((data as any)?.avgValue)
  } as heartRateDetail);
});

const localSparseHrvProxy = computed(() => {
  const heartPoints = Array.isArray(heartRateDisplayObj.value?.chartData)
    ? heartRateDisplayObj.value.chartData
    : [];
  const validPoints = heartPoints
    .map((point: any) => ({ time: point?.time, bpm: getMetricNumber(point?.value) }))
    .filter((point: any) => point.bpm !== null && point.bpm >= 40 && point.bpm <= 180);
  if (validPoints.length < 3) return null;

  const chartData = validPoints.map((point: any) => {
    // 离散心率点不是逐搏 RR，不能用相邻 IBI 差冒充 RMSSD。
    const value = Math.max(18, Math.min(90, Math.round(72 - Math.max(0, point.bpm - 65) * 1.2)));
    return { time: point.time, value: String(value) };
  });
  const ordered = chartData.map((point: any) => Number(point.value)).sort((a, b) => a - b);
  const proxyMs = ordered[Math.floor(ordered.length / 2)];
  return {
    proxyMs,
    chartData,
    minValue: ordered[0],
    maxValue: ordered[ordered.length - 1]
  };
});

const hrvDisplayObj = computed(() => {
  // V13 keeps the requested record and its server provenance. Device cache and
  // sparse heart-rate estimates are not substitutes for this date's HRV.
  if(isV13.value)return withSelectedVitalAxisMeta({...hrvObj.value});
  const localProxy = localSparseHrvProxy.value;
  const shouldUseLocalSparseProxy = localProxy && (
    hrvObj.value?.displayMode === 'empty' ||
    hrvObj.value?.hrvSource === 'sparse_bpm_proxy'
  );
  const hrvSource = shouldUseLocalSparseProxy
    ? {
        ...hrvObj.value,
        displayMode: 'proxy' as const,
        hrvSource: 'sparse_bpm_proxy' as const,
        proxyMs: localProxy.proxyMs,
        statusText: localProxy.proxyMs < 20 ? '偏低' : '正常',
        newValue: String(localProxy.chartData[localProxy.chartData.length - 1]?.value || localProxy.proxyMs),
        avgValue: String(localProxy.proxyMs),
        minValue: String(localProxy.minValue),
        maxValue: String(localProxy.maxValue),
        avgValueRange: `${localProxy.minValue}-${localProxy.maxValue}`,
        chartData: localProxy.chartData,
        algorithmVersion: 'bpm_proxy_display_v1_sparse_v2'
      }
    : hrvObj.value;
  if (hrvSource?.displayMode === 'empty') {
    return withSelectedVitalAxisMeta({ ...hrvObj.value, chartData: [] } as heartRateDetail);
  }
  const isProxy = hrvSource?.displayMode === 'proxy';
  const rawProxyMetric = isProxy ? getMetricNumber((hrvSource as any)?.proxyMs) : null;
  const proxyMetric = rawProxyMetric === null ? null : Math.max(18, Math.min(90, rawProxyMetric));
  const roundedProxy = proxyMetric ? Math.round(proxyMetric) : null;
  const data = isProxy
    ? withMetricDetailFallback(hrvSource, proxyMetric, {
        min: 1,
        max: 300,
        extra: {
          avgValueRange: (hrvSource as any)?.avgValueRange || (roundedProxy ? `${roundedProxy}-${roundedProxy}` : '--')
        }
      })
    : withMetricFallback(
        hrvObj.value,
        getVitalFallbackValue(
          getExtendedVitalValue('hrvAvg', 'hrv', 'heartRateVariability'),
          userStore.healthData?.hrv,
          userStore.healthData?.heartRateVariability,
          userStore.latestMetrics?.hrv
        ),
        {
          avgValueRange: (hrvObj.value as any)?.avgValueRange || '--'
        }
      );
  return withSelectedVitalAxisMeta({
    ...data,
    avgValue: formatIntegerMetricValue((data as any)?.avgValue)
  } as heartRateDetail);
});
const temperatureDisplayObj = computed(() => {
  const metric = getMetricNumber(
    getVitalFallbackValue(
      getExtendedVitalValue('temperatureAvg', 'temperature', 'skinTemperature'),
      userStore.healthData?.temperature,
      userStore.healthData?.skinTemperature,
      userStore.latestMetrics?.temperature
    )
  );
  const avgSource = getMetricNumber((temperatureObj.value as any)?.avgValue)
    ? (temperatureObj.value as any)?.avgValue
    : metric;
  const baseSource = getMetricNumber((temperatureObj.value as any)?.baseValue)
    ? (temperatureObj.value as any)?.baseValue
    : metric;
  if (!avgSource && !baseSource) return withSelectedVitalAxisMeta(temperatureObj.value);
  return withSelectedVitalAxisMeta({
    ...temperatureObj.value,
    avgValue: formatTemperatureValue(avgSource),
    baseValue: formatTemperatureValue(baseSource),
    diffValue: getMetricNumber((temperatureObj.value as any)?.diffValue)
      ? formatTemperatureValue((temperatureObj.value as any)?.diffValue)
      : '0.0°C'
  } as heartRateDetail);
});
const isSelectedToday = computed(() => selectedHistoryDate.value === formatLocalDate(new Date()));
const bloodSugarDisplay = computed(() =>
  getMetricNumber(
    getExtendedVitalValue('bloodSugarAvg', 'bloodSugar', 'blood_sugar', 'glucose', 'sugar') ??
      (isSelectedToday.value ? getCachedMetricValue('bloodSugar', 'blood_sugar', 'glucose', 'sugar') : null)
  )
);
const getBloodPressureParts = (...sources: unknown[]) => {
  for (const value of sources) {
    if (Array.isArray(value)) {
      const values =
        typeof value[0] === 'number' && RW_BLOOD_PRESSURE_STATUS_BYTES.has(value[0]) ? value.slice(1) : value;
      const systolic = getMetricNumber(values[0]);
      const diastolic = getMetricNumber(values[1]);
      if (systolic || diastolic) return [systolic, diastolic];
      continue;
    }
    if (value && typeof value === 'object') {
      const item = value as Record<string, any>;
      const systolic = getMetricNumber(
        item.systolic ??
          item.systolicValue ??
          item.systolic_value ??
          item.high ??
          item.highPressure ??
          item.high_pressure ??
          item.bloodPressureHigh ??
          item.blood_pressure_high ??
          item.sbp ??
          item.sp
      );
      const diastolic = getMetricNumber(
        item.diastolic ??
          item.diastolicValue ??
          item.diastolic_value ??
          item.low ??
          item.lowPressure ??
          item.low_pressure ??
          item.bloodPressureLow ??
          item.blood_pressure_low ??
          item.dbp ??
          item.dp
      );
      if (systolic || diastolic) return [systolic, diastolic];
      continue;
    }
    const matched = String(value || '').match(/(\d{2,3})\D+(\d{2,3})/);
    if (matched) return [getMetricNumber(matched[1]), getMetricNumber(matched[2])];
  }
  return [null, null];
};
const bloodPressureDisplay = computed(() => {
  const apiSystolic = getMetricNumber(
    getExtendedVitalValue('systolicAvg', 'systolic', 'highAvg', 'highPressureAvg', 'bloodPressureHighAvg', 'high', 'highPressure', 'bloodPressureHigh', 'sbp', 'sp')
  );
  const apiDiastolic = getMetricNumber(
    getExtendedVitalValue('diastolicAvg', 'diastolic', 'lowAvg', 'lowPressureAvg', 'bloodPressureLowAvg', 'low', 'lowPressure', 'bloodPressureLow', 'dbp', 'dp')
  );
  if (apiSystolic && apiDiastolic) return `${Math.round(apiSystolic)}/${Math.round(apiDiastolic)}`;
  if (!isSelectedToday.value) return '';
  const [systolic, diastolic] = getBloodPressureParts(
    getCachedMetricValue('bloodPressure', 'blood_pressure', 'bloodPressureValue', 'blood_pressure_value', 'bp', 'bpValue', 'bp_value'),
    {
      systolic: getCachedMetricValue(
        'systolic',
        'systolicValue',
        'systolic_value',
        'high',
        'highPressure',
        'high_pressure',
        'bloodPressureHigh',
        'blood_pressure_high',
        'sbp',
        'sp'
      ),
      diastolic: getCachedMetricValue(
        'diastolic',
        'diastolicValue',
        'diastolic_value',
        'low',
        'lowPressure',
        'low_pressure',
        'bloodPressureLow',
        'blood_pressure_low',
        'dbp',
        'dp'
      )
    }
  );
  return systolic && diastolic ? `${Math.round(systolic)}/${Math.round(diastolic)}` : '';
});
const getCurrentRingProtocol = () =>
  resolveRingProtocol((ringDeviceInfo.value || ringStore.deviceInfo || userStore.deviceInfo || {}) as any);
const isCurrentRwRing = () => getCurrentRingProtocol() === 'rw';
const isCurrentTemperatureUnsupported = () =>
  isCurrentRwRing() ||
  hasQKeerL19SeDevice([ringDeviceInfo.value, ringStore.deviceInfo, ringStore.boundDevice, userStore.deviceInfo]);
const showRwExtendedVitals = computed(() => Boolean(isCurrentRwRing() && (bloodSugarDisplay.value || bloodPressureDisplay.value)));

const refreshBleMetricsAfterRestore = async () => {
  const { deviceId, serviceId } = userStore.deviceInfo;
  if (deviceId) {
    const alreadyConnected = await isDeviceConnected(deviceId, serviceId || '');
    if (alreadyConnected) {
      return;
    }
  }

  await autoConnectLastDevice();
};

// 日期列表数据
const dateList = ref([
  { date: beforeYesterday.value, info: beforeYesterdayInfo.value, label: 'beforeYesterday' },
  { date: yesterday.value, info: yesterdayInfo.value, label: 'yesterday' },
  { date: today.value, info: { week: '今天', day: '' }, label: 'today' }
]);

// 添加是否已选择日期的状态
const hasSelectedDate = ref(false);

// 修改选择的日期信息结构，添加monthDay字段
const selectedDateInfo = ref({
  year: today.value.getFullYear().toString(),
  monthDay: `${(today.value.getMonth() + 1).toString().padStart(2, '0')}-${today.value.getDate().toString().padStart(2, '0')}`
});
const selectedHistoryDate = ref(formatLocalDate(today.value));
const queryVitalPage = <T>(endpoint: string, query: (requestConfig: HistoryPageSilentRequestConfig) => Promise<T>) =>
  ringBleBridge.queryHistoryPage({
    page: 'vitalSigns',
    date: selectedHistoryDate.value,
    endpoint,
    query
  });
let vitalSignsLoadSerial = 0;
const appendVitalSignsPageLog = (event: string, details: Record<string, any> = {}) => {
  appendRingDiagnosticLog('RW PAGE', event, {
    buildTag: RW_DIAGNOSTIC_BUILD_TAG,
    page: 'vitalSigns',
    ...details
  });
};
const runVitalSignsEndpointTask = async <T>(
  endpoint: string,
  date: string,
  loadId: number,
  task: () => Promise<T>
) => {
  const startedAt = Date.now();
  try {
    const result = await task();
    appendVitalSignsPageLog('vital-signs-endpoint-timing', {
      endpoint,
      date,
      loadId,
      ok: true,
      elapsedMs: Date.now() - startedAt
    });
    return result;
  } catch (error) {
    appendVitalSignsPageLog('vital-signs-endpoint-timing', {
      endpoint,
      date,
      loadId,
      ok: false,
      elapsedMs: Date.now() - startedAt,
      error: formatBleErrorMessage(error, '详情接口请求失败')
    });
    throw error;
  }
};

const updateSelectedHistoryDateFromIndex = (index: number) => {
  const targetDate = dateList.value[index]?.date || today.value;
  selectedHistoryDate.value = formatLocalDate(targetDate);
};
const syncVitalSignsHistorySafely = async () => {
  // 历史数据统一在首页同步/上传；生命体征页只查询后端结果，避免进入详情页重复上传。
  await getExtendedVitalSignData().catch(() => undefined);
};
watch(
  () => userStore.reconnectResult, // 监听的目标属性
  async (newValue, oldValue) => {
    if (newValue === true) {
      await loadVitalSignsData(new Date(), 'reconnect');
    }
  }
);
// 点击日期处理函数
const handleDateClick = async (index: number) => {
  hasSelectedDate.value = false;
  selectedDayIndex.value = index;
  updateSelectedHistoryDateFromIndex(index);
  const currentDate = dateList.value[index]?.date || today.value;
  await loadVitalSignsData(currentDate, 'date-click');
};

const normalizeSelectedDayIndex = (value: unknown) => {
  const numeric = Number(value);
  return Number.isFinite(numeric) && numeric >= 0 && numeric <= 3 ? numeric : 2;
};

const listData = ref<string[]>(['heartRate', 'bloodOxygenSaturation', 'heartRateVariability', 'skinTemperature']);
const visibleListData = computed(() =>
  isCurrentTemperatureUnsupported() ? listData.value.filter((cardId) => cardId !== 'skinTemperature') : listData.value
);
const visibleCards = ref<string[]>([]);
const cardForm = ref();

// 同一页面可能在测量标记与汇总就绪时连续发起两轮加载，先发出的旧响应
// 不能覆盖后发出的新结果。loadId 缺省时（同步/重连等旁路调用）不做丢弃。
const isCurrentVitalSignsLoad = (loadId?: number) => loadId === undefined || loadId === vitalSignsLoadSerial;

const getExtendedVitalSignData = async (loadId?: number) => {
  const result = await queryVitalPage('vital-sign', (requestConfig) => getVitalSign({ date: selectedHistoryDate.value }, requestConfig));
  if (!isCurrentVitalSignsLoad(loadId)) return;
  extendedVitalObj.value = result || {};
};

// 获取心率详情
const getRatDetail = async (currentDate = new Date(), loadId?: number) => {
  const isoDate = formatLocalDate(currentDate);
  let offset = 0;
  if (selectedDayIndex.value === 3) {
    const today = new Date();
    // 今天减去选择日期，得到正的天数差值
    const diffTime = today.getTime() - currentDate.getTime();
    const diffDays = Math.floor(diffTime / (1000 * 60 * 60 * 24));
    offset = -diffDays;
  } else {
    offset = selectedDayIndex.value - 2;
  }
  const res = await queryVitalPage('heart-rate-detail', (requestConfig) => getHeartRateDetail({
    date: isoDate,
    type: 'day',
    offset
  }, requestConfig));
  if (res && isCurrentVitalSignsLoad(loadId)) {
    const normalized = applyVitalMetricTimeWindow(
      normalizeVitalMetricDetail(res, ['heartRate', 'heart_rate', 'heartRateValue', 'heart_rate_value', 'bpm']),
      isoDate
    );
    appendVitalSignsPageLog('vital-signs-query-result', {
      endpoint: 'heart-rate-detail',
      date: isoDate,
      response: summarizeVitalMetricResponse(res),
      normalizedChartDataCount: normalized.chartData?.length,
      normalizedChartDataHead: normalized.chartData?.slice?.(0, 5)
    });
    heartRateObj.value = normalized;
  }
};
// 获取心率变异性详情
const getHrvData = async (currentDate = new Date(), loadId?: number) => {
  const isoDate = formatLocalDate(currentDate);
  // const index = selectedDayIndex.value - 2;
  let offset = 0;
  if (selectedDayIndex.value === 3) {
    const today = new Date();
    // 今天减去选择日期，得到正的天数差值
    const diffTime = today.getTime() - currentDate.getTime();
    const diffDays = Math.floor(diffTime / (1000 * 60 * 60 * 24));
    offset = -diffDays;
  } else {
    offset = selectedDayIndex.value - 2;
  }
  const res = await queryVitalPage('hrv-detail', (requestConfig) => getHrvDetail({
    date: isoDate,
    type: 'day',
    offset
  }, requestConfig));
  if (res && isCurrentVitalSignsLoad(loadId)) {
    const normalized = applyVitalMetricTimeWindow(
      normalizeVitalMetricDetail(res, ['hrv', 'hrvValue', 'hrv_value', 'heartRateVariability', 'heart_rate_variability']),
      isoDate
    );
    appendVitalSignsPageLog('vital-signs-query-result', {
      endpoint: 'hrv-detail',
      date: isoDate,
      response: summarizeVitalMetricResponse(res),
      normalizedChartDataCount: normalized.chartData?.length,
      normalizedChartDataHead: normalized.chartData?.slice?.(0, 5)
    });
    hrvObj.value = normalized;
  }
};
// 获取血氧详情
const getOxyGenDetail = async (currentDate = new Date(), loadId?: number) => {
  const isoDate = formatLocalDate(currentDate);
  // const index = selectedDayIndex.value - 2;
  let offset = 0;
  if (selectedDayIndex.value === 3) {
    const today = new Date();
    // 今天减去选择日期，得到正的天数差值
    const diffTime = today.getTime() - currentDate.getTime();
    const diffDays = Math.floor(diffTime / (1000 * 60 * 60 * 24));
    offset = -diffDays;
  } else {
    offset = selectedDayIndex.value - 2;
  }
  const res = await queryVitalPage('blood-oxygen-detail', (requestConfig) => getBloodOxygenDetail({
    date: isoDate,
    type: 'day',
    offset
  }, requestConfig));
  if (res && isCurrentVitalSignsLoad(loadId)) {
    const normalized = applyVitalMetricTimeWindow(
      normalizeVitalMetricDetail(res, ['bloodOxygen', 'blood_oxygen', 'bloodOxygenValue', 'blood_oxygen_value', 'oxygen', 'spo2', 'SpO2']),
      isoDate
    );
    appendVitalSignsPageLog('vital-signs-query-result', {
      endpoint: 'blood-oxygen-detail',
      date: isoDate,
      response: summarizeVitalMetricResponse(res),
      normalizedChartDataCount: normalized.chartData?.length,
      normalizedChartDataHead: normalized.chartData?.slice?.(0, 5)
    });
    oxyGenObj.value = normalized;
  }
};

// 获取温度详情
const getTemperatureDetail = async (currentDate = new Date(), loadId?: number) => {
  if (isCurrentTemperatureUnsupported()) {
    if (isCurrentVitalSignsLoad(loadId)) {
      temperatureObj.value = {};
    }
    appendVitalSignsPageLog('vital-signs-temperature-skip', {
      reason: 'rw-device-no-temperature',
      date: formatLocalDate(currentDate)
    });
    return;
  }
  const isoDate = formatLocalDate(currentDate);
  // const index = selectedDayIndex.value - 2;
  let offset = 0;
  if (selectedDayIndex.value === 3) {
    const today = new Date();
    // 今天减去选择日期，得到正的天数差值
    const diffTime = today.getTime() - currentDate.getTime();
    const diffDays = Math.floor(diffTime / (1000 * 60 * 60 * 24));
    offset = -diffDays;
  } else {
    offset = selectedDayIndex.value - 2;
  }
  const res = await queryVitalPage('temperature-detail', (requestConfig) => getBodyTemperatureDetail({
    date: isoDate,
    type: 'day',
    offset
  }, requestConfig));
  if (res && isCurrentVitalSignsLoad(loadId)) {
    const normalized = applyVitalMetricTimeWindow(
      normalizeVitalMetricDetail(res, ['temperature', 'skinTemperature', 'bodyTemperature', 'temperatureValue', 'skin_temperature']),
      isoDate
    );
    appendVitalSignsPageLog('vital-signs-query-result', {
      endpoint: 'temperature-detail',
      date: isoDate,
      response: summarizeVitalMetricResponse(res),
      normalizedChartDataCount: normalized.chartData?.length,
      normalizedChartDataHead: normalized.chartData?.slice?.(0, 5)
    });
    temperatureObj.value = normalized;
  }
};
const loadVitalSignsData = async (currentDate = new Date(), trigger = 'manual') => {
  const loadId = ++vitalSignsLoadSerial;
  const date = formatLocalDate(currentDate);
  const startedAt = Date.now();
  isVitalSignsLoading.value = true;
  // Weak/offline requests must keep the last successful snapshot visible.
  // Each endpoint replaces its own card only after a successful response.
  appendVitalSignsPageLog('vital-signs-load-start', {
    trigger,
    date,
    loadId
  });
  const tasks = [
    runVitalSignsEndpointTask('vital-sign', date, loadId, () => getExtendedVitalSignData(loadId)),
    runVitalSignsEndpointTask('heart-rate-detail', date, loadId, () => getRatDetail(currentDate, loadId)),
    runVitalSignsEndpointTask('blood-oxygen-detail', date, loadId, () => getOxyGenDetail(currentDate, loadId)),
    runVitalSignsEndpointTask('hrv-detail', date, loadId, () => getHrvData(currentDate, loadId))
  ];
  if (!isCurrentTemperatureUnsupported()) {
    tasks.push(runVitalSignsEndpointTask('temperature-detail', date, loadId, () => getTemperatureDetail(currentDate, loadId)));
  } else {
    temperatureObj.value = {};
  }
  try {
    const results = await Promise.allSettled(tasks);
    appendVitalSignsPageLog('vital-signs-load-done', {
      trigger,
      date,
      loadId,
      elapsedMs: Date.now() - startedAt,
      failedCount: results.filter((item) => item.status === 'rejected').length
    });
  } finally {
    if (loadId === vitalSignsLoadSerial) {
      isVitalSignsLoading.value = false;
    }
  }
};
const confirm = async (date: any) => {
  // 处理选择的日期，date可能是数组或单个日期对象
  let selectedDate;
  selectedDate = new Date(date.fulldate);
  // 更新选择的日期信息，使用月-日格式
  const month = (selectedDate.getMonth() + 1).toString().padStart(2, '0');
  const day = selectedDate.getDate().toString().padStart(2, '0');

  selectedDateInfo.value = {
    year: selectedDate.getFullYear().toString(),
    monthDay: `${month}-${day}`
  };

  // 标记为已选择日期
  hasSelectedDate.value = true;
  selectedDayIndex.value = 3;
  const currentDate = selectedDate;
  selectedHistoryDate.value = formatLocalDate(currentDate);
  await loadVitalSignsData(currentDate, 'calendar-confirm');
};
const receiveCardConfig = (config: { listDatal: string[]; visibleCards: string[]; form: any }) => {
  listData.value = config.listDatal;
  visibleCards.value = config.visibleCards;
  cardForm.value = config.form;
};

const jumpEdit = () => {
  (uni as any).$uv.route('/homeDetail/vitalSignsEdit/vitalSignsEdit', {
    cardForm: JSON.stringify(cardForm.value),
    visibleCards: JSON.stringify(visibleCards.value)
  });
};
const leftClick = (): void => {
  uni.navigateBack();
};
// 测量页提交成功后广播该事件：卡片就地测量时页面不会触发 onShow，
// 必须靠事件把本轮的新读数与汇总补拉回来。
let lastVitalSignsMetricsRecordedAt = 0;
let vitalSignsHasShown = false;
const reloadVitalSignsAfterMeasurement = async (trigger: string) => {
  if (selectedHistoryDate.value !== formatLocalDate(new Date())) return;
  await loadVitalSignsData(new Date(), trigger);
};
const handleHealthMetricsRecorded = (payload?: HealthMetricsRecordedPayload) => {
  const markedAt = Number(payload?.at || 0);
  if (!markedAt || markedAt <= lastVitalSignsMetricsRecordedAt) return;
  lastVitalSignsMetricsRecordedAt = markedAt;
  appendVitalSignsPageLog('vital-signs-metrics-recorded-refresh', {
    metric: payload?.metric,
    recordTime: payload?.recordTime,
    summaryReady: payload?.summaryReady === true,
    selectedDate: selectedHistoryDate.value
  });
  void reloadVitalSignsAfterMeasurement('metrics-recorded-event').catch(() => undefined);
};
onUnload(() => {
  uni.$off(HEALTH_METRICS_RECORDED_EVENT, handleHealthMetricsRecorded);
});
onLoad((options) => {
  uni.$off(HEALTH_METRICS_RECORDED_EVENT, handleHealthMetricsRecorded);
  uni.$on(HEALTH_METRICS_RECORDED_EVENT, handleHealthMetricsRecorded);
  const dayIndex = normalizeSelectedDayIndex(options?.selectedDayIndex);
  selectedDayIndex.value = dayIndex;
  const loadTask = (() => {
    if (dayIndex === 3 && options?.selectedDate) {
      const formattedDate = uni.$uv.timeFormat(options.selectedDate, 'yyyy-mm-dd');
      if (formattedDate && formattedDate !== 'NaN-NaN-NaN') {
        return confirm({ fulldate: formattedDate });
      }
    }
    return handleDateClick(dayIndex === 3 ? 2 : dayIndex);
  })();
  void loadTask.catch(() => {
    // Navigation and first paint must not wait for backend detail requests.
  });
});
onShow(async () => {
  // await getRatDetail();
  // await getOxyGenDetail();
  // await getTemperatureDetail();
  // await getHrvData();
  if (!isCurrentRwRing()) {
    void refreshBleMetricsAfterRestore();
  }
  // 首次进入由 onLoad 完成首屏加载，标记只用于"进入后又发生了测量"的场景。
  if (!vitalSignsHasShown) {
    vitalSignsHasShown = true;
    lastVitalSignsMetricsRecordedAt = readHealthMetricsRecordedAt();
    return;
  }
  const markedAt = readHealthMetricsRecordedAt();
  if (markedAt && markedAt > lastVitalSignsMetricsRecordedAt) {
    lastVitalSignsMetricsRecordedAt = markedAt;
    await reloadVitalSignsAfterMeasurement('metrics-recorded-page-show').catch(() => undefined);
    return;
  }
  // 从测量页/其它页面返回时，后台可能刚好完成同步；主动重拉一次，
  // 避免用户必须下拉刷新才能看到新数据。
  await reloadVitalSignsAfterMeasurement('page-show').catch(() => undefined);
});
// 下拉刷新事件处理器
onPullDownRefresh(async () => {
  try {
    hasSelectedDate.value = false;
    selectedDayIndex.value = 2;
    updateSelectedHistoryDateFromIndex(2);
    if (!isCurrentRwRing()) {
      void refreshBleMetricsAfterRestore();
    }
    await loadVitalSignsData(new Date(), 'pull-down-refresh');
  } catch (error) {
    uni.showToast({
      title: t(formatBleErrorMessage(error, '刷新失败，请稍后再试')),
      icon: 'none',
      duration: 2000
    });
  } finally {
    uni.stopPullDownRefresh();
  }
});
onPageScroll((e) => {
  scrollTop.value = e.scrollTop;
});
defineExpose({
  receiveCardConfig
});
const openTimePicker = () => {
  calendar.value.open();
};
</script>
<template>
  <page-meta :page-style="fixedPageStyle"></page-meta>

  <view :class="[{ 'v13-detail': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined" class="relative p-30">
    <uv-navbar @leftClick="leftClick" placeholder leftIcon="arrow-left" :title="t('生命体征')" :bgColor="scrollTop > 0 ? '#ffffff' : 'rgba(255, 255, 255, 0)'"></uv-navbar>
    <view class="bgcWrapper"></view>
    <view class="pt-30 pr-30 pl-30 relative mb-30" style="z-index: 1; box-sizing: border-box">
      <view class="calendar-week flex">
        <view
          class="calendar-day flex fd-c jc-center ai-center mr-20"
          :class="{
            'calendar-day--selected': selectedDayIndex === 3
          }"
          @tap="openTimePicker()"
        >
          <view class="calendar-day__label" :class="selectedDayIndex === 3 ? 't-white' : 't-979797'">
            <template v-if="hasSelectedDate">
              <view class="ta-c">{{ selectedDateInfo.year }}</view>
              <view class="ta-c">{{ selectedDateInfo.monthDay }}</view>
            </template>
            <template v-else>
              <view class="ta-c">{{ t('选择') }}</view>
              <view class="ta-c">{{ t('日期') }}</view>
            </template>
          </view>
        </view>
        <view
          v-for="(dateItem, index) in dateList"
          :key="index"
          class="calendar-day flex fd-c jc-center ai-center mr-20"
          :class="{
            'calendar-day--selected': index === selectedDayIndex
          }"
          @tap="handleDateClick(index)"
        >
          <view class="calendar-day__label" :class="index === selectedDayIndex ? 't-white' : 't-979797'">
            {{ t(dateItem.info.week) }}
          </view>
          <view class="calendar-day__date" :class="index === selectedDayIndex ? 't-white' : ''">
            <template v-if="index === 2">
              <uv-icon name="arrow-down" color="#fff" size="14" v-if="index === selectedDayIndex"></uv-icon>
              <uv-icon name="arrow-down" color="#010101" size="14" v-else></uv-icon>
            </template>
            <template v-else>
              {{ dateItem.info.day }}
            </template>
          </view>
        </view>
      </view>
    </view>
    <RecordDateCalendar
      ref="calendar"
      :insert="false"
      :end-date="calendarEndDate"
      :adjacent-month-selectable="true"
      @confirm="confirm"
    />
    <view v-for="cardId in visibleListData" :key="cardId">
      <HeartRate v-if="cardId === 'heartRate'" :heartRateData="heartRateDisplayObj" >
        <DetailInfo id="heart_rate" v-model:isPopupActive="isPopupActive" style="margin-left: 14rpx;"></DetailInfo>
      </HeartRate>
      <oxyGen v-else-if="cardId === 'bloodOxygenSaturation'" :oxyGenData="oxyGenDisplayObj" >
        <DetailInfo id="blood_oxygen_saturation" v-model:isPopupActive="isPopupActive" style="margin-left: 14rpx;"></DetailInfo>
      </oxyGen>
      <heartRateVariability v-else-if="cardId === 'heartRateVariability'" :hrvData="hrvDisplayObj" >
        <DetailInfo id="heart_rate_variability" v-model:isPopupActive="isPopupActive" style="margin-left: 14rpx;"></DetailInfo>
      </heartRateVariability>
      <temperature v-else-if="cardId === 'skinTemperature'" :temperatureData="temperatureDisplayObj" >
        <!-- <DetailInfo id="vital_signs_status" v-model:isPopupActive="isPopupActive" style="margin-left: 14rpx;"></DetailInfo> -->
      </temperature>
    </view>
    <view @tap="jumpEdit" class="bg-white r-50 flex ai-center jc-center p-30">
      <view class="flex ai-center jc-center">
        <uv-image src="/static/images/homeDetail/editCardIcon.png" width="40rpx" height="40rpx"></uv-image>
        <text class="ml-10 fs-36">{{ t('编辑卡片') }}</text>
      </view>
    </view>
    <uv-safe-bottom></uv-safe-bottom>
  </view>
</template>
<style lang="scss" scoped>
.bgcWrapper {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: 30vh;
  background: linear-gradient(to bottom, #ff9e9e, #f1f3f6);
  z-index: -1;
}
.calendar-day {
  width: 128rpx;
  height: 128rpx;
  background-color: #ffffff;
  border-radius: 50%;
  transition: all 0.3s ease;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;

  &:last-child {
    margin-right: 0;
  }

  &:active {
    transform: scale(0.95);
  }
}
.calendar-day--selected {
  background: #2e70fc;
}
</style>
