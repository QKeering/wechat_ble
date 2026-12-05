import { useRingBLE } from '@/composables/useRingBLE';
import { submitData, submitRingHistoryRawFrames } from '@/common/api/homeDetail';
import { buildRingRawHistoryFrames, type RingRawHistoryFrame } from '@/api/ringDevice';
import { useRingStore } from '@/stores';
import { useUserStore } from '@/stores/user';
import { formatBleErrorMessage, isExpectedBleRuntimeError } from '@/utils/bleError';
import { hasAnyRingCommunicationReady } from '@/utils/ringConnectionStatus';
import { getRwDiagnosticCommandLock } from '@/utils/rwDiagnosticCommandLock';
import { clearFrontendRingBindingState } from '@/utils/ringBinding';
import {
  assertBackendUploadBinding,
  buildParsedUploadSyncMeta,
  createUploadSessionId,
  markPendingUploadDataDone,
  markPendingUploadDataFailed,
  markPendingUploadRawDone,
  stagePendingUploadSession,
  uploadPendingRawFramesInBackground
} from '@/utils/dataUploadCompensation';
import { getDeviceHistoryCheckpoint, setDeviceHistoryCheckpoint } from '@/utils/deviceHistoryCheckpoint';
import { appendRingDiagnosticLog } from './useRwForegroundMeasurement';
import {
  buildRingHistorySubmitRecords,
  getRingHistoryRecordSyncUnixTime,
  getRingSubmitDeviceMac,
  isRingHistoryReadComplete,
  type RingHistorySubmitRecord
} from './useRingHistoryUpload';
import { resolveRingProtocol, type RingDeviceInfo, type RwHistoryDataName } from '@/sdk/ring-ble';

export interface SyncRingBusinessHistoryPageOptions {
  page: string;
  date: string;
  dataTypes: RwHistoryDataName[];
  readAll?: boolean;
  allowRwDeviceSync?: boolean;
  allowBackendUpload?: boolean;
  timeoutMs?: number;
}

export interface LogHistoryPageQueryOptions {
  page: string;
  date: string;
  endpoint: string;
  response?: unknown;
  error?: unknown;
}

export interface HistoryPageSilentRequestConfig {
  timeout: number;
  custom: {
    toast: false;
    catch: true;
  };
}

export interface QueryHistoryPageOptions<T> {
  page: string;
  date: string;
  endpoint: string;
  query: (requestConfig: HistoryPageSilentRequestConfig) => Promise<T>;
}

const getIsIOS = () => {
  try {
    return `${uni.getSystemInfoSync().platform || ''}`.toLowerCase().includes('ios');
  } catch {
    return false;
  }
};

const RW_BUSINESS_HISTORY_PAGE_TIMEOUT_MS = 5000;
const SLEEP_HISTORY_LOOKBACK_DAYS = 1;
const EMPTY_HISTORY_FALLBACK_TIMEOUT_MS = 5000;
const RW_MISSING_STEP_SLEEP_FALLBACK_TIMEOUT_MS = 12000;
const MISSING_VITAL_HISTORY_FALLBACK_TIMEOUT_MS = 5000;
const HISTORY_PAGE_LOCAL_DATE_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;
const HISTORY_PAGE_UPLOAD_ENDPOINT = '/app/data/sync';
const HISTORY_PAGE_UPLOAD_TIMEOUT_MS = 90000;
// Detail-page reads are ordinary backend queries. Reusing the 90s upload
// timeout makes an occupied/weak network channel look like a frozen page.
const HISTORY_PAGE_QUERY_TIMEOUT_MS = 8000;
const HISTORY_PAGE_PENDING_UPLOAD_STORAGE_KEY = 'qkeer:rw-history-page-pending-upload:v1';
const HISTORY_PAGE_PENDING_UPLOAD_MAX_COUNT = 300;
const HISTORY_PAGE_UPLOADED_RECORD_KEYS_STORAGE_KEY = 'qkeer:rw-history-page-uploaded-record-keys:v1';
const HISTORY_PAGE_UPLOADED_RECORD_KEYS_MAX_COUNT = 2000;
// Records the backend keeps rejecting are retried a bounded number of times.
// After that the pending set is quarantined (kept in storage, excluded from
// uploads) so it cannot block every future sync or the publication barrier.
const HISTORY_PAGE_PENDING_MAX_ATTEMPTS = 5;
const HISTORY_PAGE_SLEEP_BACKFILL_SECONDS = 24 * 60 * 60;
const HISTORY_PAGE_VITAL_BACKFILL_SECONDS = 24 * 60 * 60;
const HISTORY_PAGE_BACKEND_UPLOAD_ALLOWED_PAGES = new Set(['awareness', 'home']);
const HISTORY_PAGE_UPLOAD_SIGNATURE_TTL_MS = 5 * 60 * 1000;
const HISTORY_PAGE_SUBMIT_FAILED_MESSAGE = '历史数据提交失败';
const HISTORY_PAGE_FALLBACK_READ_FAILED_MESSAGE = '历史数据兜底读取失败';
const HISTORY_PAGE_EMPTY_FALLBACK_EVENTS = {
  start: 'history-page-empty-fallback-start',
  result: 'history-page-empty-fallback-result',
  uploadFailed: 'history-page-empty-fallback-upload-failed',
  failed: 'history-page-empty-fallback-failed'
};
const HISTORY_PAGE_MISSING_STEP_SLEEP_FALLBACK_EVENTS = {
  start: 'history-page-missing-step-sleep-fallback-start',
  result: 'history-page-missing-step-sleep-fallback-result',
  uploadFailed: 'history-page-missing-step-sleep-fallback-upload-failed',
  failed: 'history-page-missing-step-sleep-fallback-failed'
};
const HISTORY_PAGE_MISSING_VITAL_FALLBACK_EVENTS = {
  start: 'history-page-missing-vital-fallback-start',
  result: 'history-page-missing-vital-fallback-result',
  uploadFailed: 'history-page-missing-vital-fallback-upload-failed',
  failed: 'history-page-missing-vital-fallback-failed'
};
type HistoryPageVitalMetric = 'heartRate' | 'spo2' | 'hrv' | 'stress' | 'temperature' | 'bloodSugar' | 'bloodPressure';
const HISTORY_PAGE_VITAL_METRIC_DATA_TYPES: Record<HistoryPageVitalMetric, RwHistoryDataName[]> = {
  heartRate: ['heartRate'],
  spo2: ['bloodOxygen'],
  hrv: ['hrv'],
  stress: ['stress'],
  temperature: ['temperature'],
  bloodSugar: ['bloodSugar'],
  bloodPressure: ['bloodPressure']
};
const runningHistoryPageUploadSignatures = new Map<string, number>();
const completedHistoryPageUploadSignatures = new Map<string, number>();

const getHistoryPageSilentRequestConfig = (): HistoryPageSilentRequestConfig => ({
  timeout: HISTORY_PAGE_QUERY_TIMEOUT_MS,
  custom: { toast: false, catch: true }
});

const canHistoryPageUploadToBackend = (options: SyncRingBusinessHistoryPageOptions) =>
  options.allowBackendUpload === true && HISTORY_PAGE_BACKEND_UPLOAD_ALLOWED_PAGES.has(String(options.page || '').trim());

const clampHistoryPageForegroundTimeout = (timeoutMs: number, maxTimeoutMs = RW_BUSINESS_HISTORY_PAGE_TIMEOUT_MS) => {
  const normalized = Number(timeoutMs);
  if (!Number.isFinite(normalized) || normalized <= 0) return maxTimeoutMs;
  return Math.min(Math.max(normalized, 1000), maxTimeoutMs);
};

const getHistoryPageRawError = (error: unknown) => {
  if (typeof error === 'string') return error;
  if (error instanceof Error) return error.message;
  if (!error || typeof error !== 'object') return '';
  const record = error as Record<string, any>;
  return record.rawMsg || record.rawError || record.errMsg || record.message || record.msg || '';
};

const formatHistoryPageLocalDate = (date: Date) => {
  const year = date.getFullYear();
  const month = `${date.getMonth() + 1}`.padStart(2, '0');
  const day = `${date.getDate()}`.padStart(2, '0');
  return `${year}-${month}-${day}`;
};

const shiftHistoryPageLocalDate = (date: string, deltaDays: number) => {
  const trimmed = `${date || ''}`.trim();
  const match = trimmed.match(HISTORY_PAGE_LOCAL_DATE_PATTERN);
  if (!match) return trimmed;
  const localDate = new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  localDate.setDate(localDate.getDate() + deltaDays);
  return formatHistoryPageLocalDate(localDate);
};

const hasSleepHistoryDataType = (dataTypes: RwHistoryDataName[]) =>
  dataTypes.some((type) =>
    `${type || ''}`
      .toLowerCase()
      .replace(/[\s_-]/g, '')
      .includes('sleep')
  );

const hasStepOrSleepHistoryDataType = (dataTypes: RwHistoryDataName[]) =>
  dataTypes.some((type) => {
    const compact = `${type || ''}`.toLowerCase().replace(/[\s_-]/g, '');
    return compact.includes('sleep') || compact.includes('activity') || compact.includes('step') || compact.includes('sport');
  });

const hasActivityHistoryDataType = (dataTypes: RwHistoryDataName[]) =>
  dataTypes.some((type) => {
    const compact = `${type || ''}`.toLowerCase().replace(/[\s_-]/g, '');
    return compact.includes('activity') || compact.includes('step') || compact.includes('sport');
  });

const getMissingStepSleepHistoryMetrics = (dataTypes: RwHistoryDataName[], metricCounts: Record<string, number>) => {
  const missing: string[] = [];
  if (hasActivityHistoryDataType(dataTypes) && !metricCounts.stepCount) missing.push('stepCount');
  if (hasSleepHistoryDataType(dataTypes) && !metricCounts.sleep) missing.push('sleep');
  return missing;
};

const getFocusedStepSleepFallbackDataTypes = (missingMetrics: string[]): RwHistoryDataName[] => {
  if (missingMetrics.includes('stepCount')) return ['activity'];
  if (missingMetrics.includes('sleep')) return ['sleepData'];
  return [];
};

const normalizeHistoryPageDataType = (type: RwHistoryDataName) => `${type || ''}`.toLowerCase().replace(/[\s_-]/g, '');

const addHistoryPageVitalMetric = (metrics: Set<HistoryPageVitalMetric>, metric: HistoryPageVitalMetric) => {
  metrics.add(metric);
};

const getExpectedVitalHistoryMetrics = (dataTypes: RwHistoryDataName[]) => {
  const expected = new Set<HistoryPageVitalMetric>();
  dataTypes.forEach((type) => {
    const compact = normalizeHistoryPageDataType(type);
    if (!compact) return;
    if (['lastdata', 'lastsnapshot', 'snapshot', 'vital', 'vitals', 'vitalsigns', 'dailyhealth', 'summary'].includes(compact)) {
      addHistoryPageVitalMetric(expected, 'heartRate');
      addHistoryPageVitalMetric(expected, 'spo2');
      addHistoryPageVitalMetric(expected, 'hrv');
      // 首页压力由后端根据已入库指标计算，摘要类历史同步不再主动补读设备 stress。
      addHistoryPageVitalMetric(expected, 'temperature');
      return;
    }
    if (compact.includes('heart') || compact === 'hr' || compact === 'heartrate') addHistoryPageVitalMetric(expected, 'heartRate');
    if (compact.includes('oxygen') || compact === 'spo2' || compact === 'sp02') addHistoryPageVitalMetric(expected, 'spo2');
    if (compact.includes('hrv')) addHistoryPageVitalMetric(expected, 'hrv');
    if (compact.includes('stress')) addHistoryPageVitalMetric(expected, 'stress');
    if (compact.includes('temperature') || compact.includes('temp')) addHistoryPageVitalMetric(expected, 'temperature');
    if (compact.includes('bloodsugar') || compact.includes('glucose')) addHistoryPageVitalMetric(expected, 'bloodSugar');
    if (compact.includes('bloodpressure') || compact === 'bp') addHistoryPageVitalMetric(expected, 'bloodPressure');
  });
  return Array.from(expected);
};

const getMissingVitalHistoryMetrics = (dataTypes: RwHistoryDataName[], metricCounts: Record<string, number>) =>
  getExpectedVitalHistoryMetrics(dataTypes).filter((metric) => !metricCounts[metric]);

const getVitalFallbackDataTypes = (metrics: HistoryPageVitalMetric[]) => Array.from(new Set(metrics.flatMap((metric) => HISTORY_PAGE_VITAL_METRIC_DATA_TYPES[metric] || [])));

const getHistoryPageStartDate = (date: string, dataTypes: RwHistoryDataName[], readAll = false) => {
  const trimmed = `${date || ''}`.trim();
  if (readAll || !hasSleepHistoryDataType(dataTypes)) return trimmed;
  return shiftHistoryPageLocalDate(trimmed, -SLEEP_HISTORY_LOOKBACK_DAYS);
};

const getHistoryPageSinceTimestamp = (date: string, readAll = false) => {
  if (readAll) return 0;
  const timestamp = Date.parse(`${date || ''}`.trim().replace(/-/g, '/'));
  if (!Number.isFinite(timestamp)) return 0;
  return Math.floor(timestamp / 1000);
};

const pickHistoryPageRecordValue = (record: Record<string, any>, aliases: string[]) => {
  for (const alias of aliases) {
    const value = record?.[alias];
    if (value !== undefined && value !== null && value !== '') return value;
  }

  const lowerCaseEntries = Object.entries(record || {}).reduce<Record<string, any>>((result, [key, value]) => {
    const normalizedKey = key.toLowerCase();
    if (!Object.prototype.hasOwnProperty.call(result, normalizedKey)) result[normalizedKey] = value;
    return result;
  }, {});

  for (const alias of aliases) {
    const value = lowerCaseEntries[alias.toLowerCase()];
    if (value !== undefined && value !== null && value !== '') return value;
  }

  return undefined;
};

const formatHistoryPageRecordHex = (value: unknown, maxBytes = 32) => {
  if (!Array.isArray(value)) return undefined;
  const bytes = value
    .map((item) => Number(item))
    .filter((item) => Number.isFinite(item))
    .map((item) => item & 0xff)
    .slice(0, maxBytes);
  return bytes.length > 0 ? bytes.map((item) => item.toString(16).padStart(2, '0')).join('') : undefined;
};

const summarizeHistoryPageRecord = (record: Record<string, any>) => ({
  dataType: pickHistoryPageRecordValue(record, ['dataType', 'rawDataType', 'fileType', 'type']),
  rawDataType: pickHistoryPageRecordValue(record, ['rawDataType', 'fileType', 'sourceType']),
  key: pickHistoryPageRecordValue(record, ['key', 'dataKey']),
  flag: pickHistoryPageRecordValue(record, ['flag']),
  status: pickHistoryPageRecordValue(record, ['status', 'statusText']),
  recordTime: pickHistoryPageRecordValue(record, ['recordTime', 'timestampText', 'time']),
  unixTime: pickHistoryPageRecordValue(record, ['unixTime', 'timestamp', 'startTimestamp', 'recordTimestamp']),
  startTime: pickHistoryPageRecordValue(record, ['startTime', 'start_time', 'startTimestamp', 'start_timestamp', 'beginTime', 'begin_time']),
  endTime: pickHistoryPageRecordValue(record, ['endTime', 'end_time', 'endTimestamp', 'end_timestamp', 'stopTime', 'stop_time', 'finishTime', 'finish_time']),
  dateRef: pickHistoryPageRecordValue(record, ['dateRef', 'date_ref', 'recordDate', 'record_date', 'day', 'date']),
  metrics: {
    stepCount: pickHistoryPageRecordValue(record, ['stepCount', 'step_count', 'step', 'steps', 'totalSteps']),
    rawStepCount: pickHistoryPageRecordValue(record, ['rawStepCount', 'raw_step_count', 'cumulativeStepCount', 'cumulative_step_count']),
    heartRate: pickHistoryPageRecordValue(record, ['heartRate', 'heart_rate', 'heartrate', 'hr']),
    bloodOxygen: pickHistoryPageRecordValue(record, ['bloodOxygen', 'blood_oxygen', 'bloodOxygenSaturation', 'bloodOxy', 'spo2', 'oxygen', 'bo']),
    hrv: pickHistoryPageRecordValue(record, ['hrv', 'heartRateVariability', 'heart_rate_variability']),
    stress: pickHistoryPageRecordValue(record, ['stress', 'stressIndex', 'stress_index', 'pressure', 'fatigue']),
    bloodSugar: pickHistoryPageRecordValue(record, ['bloodSugar', 'blood_sugar', 'bloodSugarValue', 'blood_sugar_value', 'glucose', 'sugar']),
    bloodPressure: pickHistoryPageRecordValue(record, ['bloodPressure', 'blood_pressure', 'bloodPressureValue', 'blood_pressure_value', 'bp', 'bpValue', 'bp_value']),
    systolic: pickHistoryPageRecordValue(record, [
      'systolic',
      'systolicValue',
      'systolic_value',
      'sbp',
      'sp',
      'high',
      'highPressure',
      'high_pressure',
      'bloodPressureHigh',
      'blood_pressure_high'
    ]),
    diastolic: pickHistoryPageRecordValue(record, [
      'diastolic',
      'diastolicValue',
      'diastolic_value',
      'dbp',
      'dp',
      'low',
      'lowPressure',
      'low_pressure',
      'bloodPressureLow',
      'blood_pressure_low'
    ]),
    temperature: pickHistoryPageRecordValue(record, [
      'temperature',
      'temp',
      'bodyTemperature',
      'body_temperature',
      'bodyTemp',
      'body_temp',
      'skinTemperature',
      'skin_temperature',
      'skinTemp',
      'skin_temp'
    ]),
    sleepState: pickHistoryPageRecordValue(record, ['sleepState', 'sleep_state', 'sleepStage', 'sleep_stage', 'sleepType', 'sleep_type', 'stage']),
    sleepDuration: pickHistoryPageRecordValue(record, [
      'sleepDuration',
      'sleep_duration',
      'durationMinutes',
      'duration_minutes',
      'sleepMinutes',
      'sleep_minutes',
      'totalSleepTime',
      'total_sleep_time',
      'len'
    ])
  },
  rawHex: formatHistoryPageRecordHex(record.raw),
  dataHex: formatHistoryPageRecordHex(record.data),
  keys: Object.keys(record || {}).slice(0, 20)
});

const countHistoryPageRecordMetrics = (records: Array<Record<string, any>> = []) => {
  const counters: Record<string, number> = {};
  const bump = (key: string) => {
    counters[key] = (counters[key] || 0) + 1;
  };
  const toFiniteNumber = (value: unknown) => {
    const numeric = typeof value === 'number' ? value : Number(String(value ?? '').replace(/[^\d.-]/g, ''));
    return Number.isFinite(numeric) ? numeric : null;
  };
  const isPositiveMetric = (value: unknown) => {
    const numeric = toFiniteNumber(value);
    return numeric != null && numeric > 0;
  };
  const isValidSleepState = (value: unknown) => {
    const numeric = toFiniteNumber(value);
    return numeric != null && numeric >= 1 && numeric <= 5;
  };
  const isPlausibleTemperature = (value: unknown) => {
    const numeric = toFiniteNumber(value);
    return numeric != null && numeric >= 25 && numeric <= 45;
  };

  records.forEach((record) => {
    const metrics = summarizeHistoryPageRecord(record).metrics;
    const typeText = `${pickHistoryPageRecordValue(record, ['dataType', 'rawDataType', 'fileType', 'type']) || ''}`.toLowerCase();
    const typedValue = pickHistoryPageRecordValue(record, ['value', 'val', 'measurement', 'measureValue', 'avg', 'average']);
    if (isPositiveMetric(metrics.stepCount) || isPositiveMetric(metrics.rawStepCount) || (/step|sport|activity/.test(typeText) && isPositiveMetric(typedValue))) bump('stepCount');
    if (metrics.heartRate != null || (/heart[_-]?rate|(^|[_\-.])hr($|[_\-.])/.test(typeText) && typedValue != null)) bump('heartRate');
    if (metrics.bloodOxygen != null || (/blood[_-]?oxygen|spo2|oxygen/.test(typeText) && typedValue != null)) bump('spo2');
    if (metrics.hrv != null || (/hrv/.test(typeText) && typedValue != null)) bump('hrv');
    if (metrics.stress != null || (/stress|fatigue/.test(typeText) && typedValue != null)) bump('stress');
    if (metrics.bloodSugar != null || (/blood[_-]?sugar|glucose|sugar/.test(typeText) && typedValue != null)) bump('bloodSugar');
    if (
      metrics.bloodPressure != null ||
      metrics.systolic != null ||
      metrics.diastolic != null ||
      (/blood[_-]?pressure|(^|[_\-.])bp($|[_\-.])/.test(typeText) && typedValue != null)
    ) {
      bump('bloodPressure');
    }
    if (isPlausibleTemperature(metrics.temperature) || (/temperature|temp/.test(typeText) && isPlausibleTemperature(typedValue))) bump('temperature');
    if (isValidSleepState(metrics.sleepState) || isPositiveMetric(metrics.sleepDuration) || (/sleep/.test(typeText) && isValidSleepState(typedValue))) {
      bump('sleep');
    }
  });

  return counters;
};

const countHistoryPageSubmitMetrics = (records: Array<Record<string, any>> = [], sinceTimestamp = 0) =>
  countHistoryPageRecordMetrics(buildRingHistorySubmitRecords(records as any, sinceTimestamp) as any);

interface HistoryPagePendingUpload {
  deviceMac: string;
  dataList: RingHistorySubmitRecord[];
  updatedAt: number;
  attemptCount: number;
  // Retry identity: reusing the same session/batch id lets the backend replay
  // a request whose response was lost instead of processing it twice.
  uploadSessionId?: string;
  batchId?: string;
  recordSetHash?: string;
}

interface HistoryPageUploadedRecordKeys {
  deviceMac: string;
  keys: string[];
  updatedAt: number;
}

const readHistoryPagePendingUpload = (): HistoryPagePendingUpload | null => {
  try {
    const stored = uni.getStorageSync(HISTORY_PAGE_PENDING_UPLOAD_STORAGE_KEY);
    if (!stored || typeof stored !== 'object') return null;
    const record = stored as Partial<HistoryPagePendingUpload>;
    const dataList = Array.isArray(record.dataList)
      ? record.dataList.filter((item): item is RingHistorySubmitRecord => Boolean(item && typeof item === 'object' && item.recordTime))
      : [];
    if (!record.deviceMac || dataList.length === 0) return null;
    return {
      deviceMac: String(record.deviceMac),
      dataList,
      updatedAt: Number(record.updatedAt || 0),
      attemptCount: Number(record.attemptCount || 0),
      uploadSessionId: record.uploadSessionId ? String(record.uploadSessionId) : undefined,
      batchId: record.batchId ? String(record.batchId) : undefined,
      recordSetHash: record.recordSetHash ? String(record.recordSetHash) : undefined
    };
  } catch {
    return null;
  }
};

const getHistoryPageSubmitRecordKey = (record: RingHistorySubmitRecord) =>
  JSON.stringify({
    t: record.recordTime,
    step: record.stepCount,
    rawStep: (record as any).rawStepCount,
    hr: record.heartRate,
    hrv: record.hrv,
    spo2: record.spo2,
    stress: record.stress,
    temp: record.temperature,
    sugar: record.bloodSugar,
    sbp: record.systolic,
    dbp: record.diastolic,
    sleep: record.sleepState,
    dur: record.sleepDuration,
    start: record.startTime,
    end: record.endTime,
    dateRef: record.dateRef
  });

const hashHistoryPageUploadText = (value: string) => {
  let hash = 0x811c9dc5;
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 0x01000193);
  }
  return (hash >>> 0).toString(16).padStart(8, '0');
};

// The record-set hash identifies one exact pending payload (order-sensitive).
// It lets a retry reuse the same batch id without ever reusing it for a
// different payload, which the backend would reject as a batch id conflict.
const getHistoryPageSubmitRecordSetHash = (records: RingHistorySubmitRecord[]) => hashHistoryPageUploadText(records.map(getHistoryPageSubmitRecordKey).join('|'));

const areHistoryPageRecordSetsIdentical = (left: RingHistorySubmitRecord[], right: RingHistorySubmitRecord[]) =>
  left.length === right.length && left.every((record, index) => getHistoryPageSubmitRecordKey(record) === getHistoryPageSubmitRecordKey(right[index]));

const buildHistoryPageBatchId = (uploadSessionId: string, deviceMac: string, records: RingHistorySubmitRecord[]) => {
  const timestamps = records.map((record) => getRingHistoryRecordSyncUnixTime(record) || 0).filter((timestamp) => timestamp > 0);
  const fromTimestamp = timestamps.length ? Math.min(...timestamps) : 0;
  const toTimestamp = timestamps.length ? Math.max(...timestamps) : 0;
  const normalizedMac = normalizeHistoryPageSignatureMac(deviceMac) || 'unknown';
  return `${normalizedMac}:${uploadSessionId}:1:${fromTimestamp}-${toTimestamp}:${getHistoryPageSubmitRecordSetHash(records)}`;
};

const normalizeHistoryPageSignatureMac = (deviceMac: string) =>
  `${deviceMac || ''}`
    .trim()
    .toUpperCase()
    .replace(/[^0-9A-F]/g, '');

const pruneHistoryPageUploadSignatures = (now = Date.now()) => {
  runningHistoryPageUploadSignatures.forEach((startedAt, signature) => {
    if (!startedAt || now - startedAt > HISTORY_PAGE_UPLOAD_SIGNATURE_TTL_MS) {
      runningHistoryPageUploadSignatures.delete(signature);
    }
  });
  completedHistoryPageUploadSignatures.forEach((completedAt, signature) => {
    if (!completedAt || now - completedAt > HISTORY_PAGE_UPLOAD_SIGNATURE_TTL_MS) {
      completedHistoryPageUploadSignatures.delete(signature);
    }
  });
};

const getHistoryPageUploadSignature = (deviceMac: string, protocol: string, submitRecords: RingHistorySubmitRecord[], rawFrames: RingRawHistoryFrame[]) => {
  const submitKeys = submitRecords
    .filter((record) => Boolean(record?.recordTime))
    .map((record) => getHistoryPageSubmitRecordKey(record))
    .sort();
  const rawKeys = rawFrames
    .map((frame) => frame?.rawHash)
    .filter((hash): hash is string => Boolean(hash))
    .map((hash) => String(hash))
    .sort();
  if (submitKeys.length === 0 && rawKeys.length === 0) return '';
  return [normalizeHistoryPageSignatureMac(deviceMac), `${protocol || 'legacy'}`.toLowerCase(), submitKeys.join('|'), rawKeys.join('|')].join('::');
};

const claimHistoryPageUploadSignature = (signature: string) => {
  if (!signature) return { ok: true as const };
  const now = Date.now();
  pruneHistoryPageUploadSignatures(now);
  if (runningHistoryPageUploadSignatures.has(signature)) {
    return { ok: false as const, reason: 'same-signature-running' };
  }
  if (completedHistoryPageUploadSignatures.has(signature)) {
    return { ok: false as const, reason: 'same-signature-uploaded' };
  }
  runningHistoryPageUploadSignatures.set(signature, now);
  return { ok: true as const };
};

const releaseHistoryPageUploadSignature = (signature: string) => {
  if (!signature) return;
  runningHistoryPageUploadSignatures.delete(signature);
};

const completeHistoryPageUploadSignature = (signature: string) => {
  if (!signature) return;
  runningHistoryPageUploadSignatures.delete(signature);
  completedHistoryPageUploadSignatures.set(signature, Date.now());
  pruneHistoryPageUploadSignatures();
};

const mergeHistoryPageSubmitRecords = (...groups: RingHistorySubmitRecord[][]) => {
  const merged = new Map<string, RingHistorySubmitRecord>();
  groups.flat().forEach((record) => {
    if (!record?.recordTime) return;
    merged.set(getHistoryPageSubmitRecordKey(record), record);
  });
  return Array.from(merged.values()).slice(-HISTORY_PAGE_PENDING_UPLOAD_MAX_COUNT);
};

const writeHistoryPagePendingUpload = (
  deviceMac: string,
  dataList: RingHistorySubmitRecord[],
  attemptCount: number,
  identity: { uploadSessionId?: string; batchId?: string; recordSetHash?: string } = {}
): HistoryPagePendingUpload | null => {
  const mergedDataList = mergeHistoryPageSubmitRecords(dataList);
  const pending: HistoryPagePendingUpload = {
    deviceMac,
    dataList: mergedDataList,
    updatedAt: Date.now(),
    attemptCount,
    uploadSessionId: identity.uploadSessionId,
    batchId: identity.batchId,
    recordSetHash: identity.recordSetHash || getHistoryPageSubmitRecordSetHash(mergedDataList)
  };
  if (pending.dataList.length === 0) return null;
  try {
    uni.setStorageSync(HISTORY_PAGE_PENDING_UPLOAD_STORAGE_KEY, pending);
    return pending;
  } catch {
    return null;
  }
};

const clearHistoryPagePendingUpload = (deviceMac: string) => {
  try {
    const pending = readHistoryPagePendingUpload();
    if (!pending || pending.deviceMac === deviceMac) {
      uni.removeStorageSync(HISTORY_PAGE_PENDING_UPLOAD_STORAGE_KEY);
    }
  } catch {
    // Ignore local storage cleanup failures.
  }
};

const readHistoryPageUploadedRecordKeys = (deviceMac: string) => {
  try {
    const stored = uni.getStorageSync(HISTORY_PAGE_UPLOADED_RECORD_KEYS_STORAGE_KEY);
    if (!stored || typeof stored !== 'object') return new Set<string>();
    const record = stored as Partial<HistoryPageUploadedRecordKeys>;
    if (!record.deviceMac || String(record.deviceMac) !== deviceMac) return new Set<string>();
    if (!Array.isArray(record.keys)) return new Set<string>();
    return new Set(record.keys.filter(Boolean).map((item) => String(item)));
  } catch {
    return new Set<string>();
  }
};

const writeHistoryPageUploadedRecordKeys = (deviceMac: string, keys: string[]) => {
  const previous = readHistoryPageUploadedRecordKeys(deviceMac);
  keys.filter(Boolean).forEach((key) => previous.add(String(key)));
  const payload: HistoryPageUploadedRecordKeys = {
    deviceMac,
    keys: Array.from(previous).slice(-HISTORY_PAGE_UPLOADED_RECORD_KEYS_MAX_COUNT),
    updatedAt: Date.now()
  };
  try {
    uni.setStorageSync(HISTORY_PAGE_UPLOADED_RECORD_KEYS_STORAGE_KEY, payload);
    return payload.keys.length;
  } catch {
    return previous.size;
  }
};

const filterAlreadyUploadedHistoryPageRecords = (records: RingHistorySubmitRecord[], uploadedKeys: Set<string>) => {
  const submitRecords: RingHistorySubmitRecord[] = [];
  const alreadyUploadedRecords: RingHistorySubmitRecord[] = [];
  records.forEach((record) => {
    if (!record?.recordTime) return;
    if (uploadedKeys.has(getHistoryPageSubmitRecordKey(record))) {
      alreadyUploadedRecords.push(record);
      return;
    }
    submitRecords.push(record);
  });
  return { submitRecords, alreadyUploadedRecords };
};

const isHistoryPageSleepSubmitRecord = (record: RingHistorySubmitRecord) => {
  const sourceType = String((record as Record<string, any>)?.sourceType || '').toLowerCase();
  if (sourceType === 'l19_sleep_segment' || sourceType.startsWith('rw_sleep')) return true;
  return Boolean(
    record.sleepState != null || record.sleepType != null || record.sleepDuration != null || (record as Record<string, any>).sleepTime != null || record.startTime || record.endTime
  );
};

const isHistoryPageVitalSubmitRecord = (record: RingHistorySubmitRecord) =>
  record.heartRate != null ||
  record.hrv != null ||
  record.spo2 != null ||
  record.stress != null ||
  record.temperature != null ||
  record.bloodSugar != null ||
  record.systolic != null ||
  record.diastolic != null ||
  (record as Record<string, any>).bloodPressure != null ||
  (record as Record<string, any>).blood_pressure != null;

const getHistoryPageRecordBackfillSinceTimestamp = (record: RingHistorySubmitRecord, lastReadTimestamp: number) => {
  if (!lastReadTimestamp) return 0;
  if (isHistoryPageSleepSubmitRecord(record)) {
    return Math.max(0, lastReadTimestamp - HISTORY_PAGE_SLEEP_BACKFILL_SECONDS);
  }
  if (isHistoryPageVitalSubmitRecord(record)) {
    return Math.max(0, lastReadTimestamp - HISTORY_PAGE_VITAL_BACKFILL_SECONDS);
  }
  return lastReadTimestamp;
};

const isHistoryPageRecordAfterLastReadWindow = (record: RingHistorySubmitRecord, lastReadTimestamp: number) => {
  if (!lastReadTimestamp) return true;
  const unixTime = getRingHistoryRecordSyncUnixTime(record);
  if (!unixTime) return true;
  return unixTime > getHistoryPageRecordBackfillSinceTimestamp(record, lastReadTimestamp);
};

const summarizeHistoryPageSubmitResponse = (response: unknown) => {
  const root = getHistoryPageResponseObject(response);
  const payload = root?.data ?? root?.result ?? response;
  const payloadObject = getHistoryPageResponseObject(payload);
  const summarySource: Record<string, any> = payloadObject || root || {};
  return {
    hasResponse: response !== null && response !== undefined,
    rootKeys: root ? Object.keys(root).slice(0, 12) : [],
    code: root?.code ?? root?.status ?? payloadObject?.code ?? payloadObject?.status,
    message: root?.message ?? root?.msg ?? payloadObject?.message ?? payloadObject?.msg,
    success: summarySource.success,
    count: summarySource.count,
    inputCount: summarySource.inputCount,
    elapsedMs: summarySource.elapsedMs,
    syncElapsedMs: summarySource.syncElapsedMs,
    healthCount: summarySource.healthCount,
    sleepCount: summarySource.sleepCount,
    failCount: summarySource.failCount,
    acceptedCount: summarySource.acceptedCount,
    dataStatus: summarySource.dataStatus,
    hasGap: summarySource.hasGap,
    healthWriteMs: summarySource.healthWriteMs,
    sleepWriteMs: summarySource.sleepWriteMs,
    deviceUpdateMs: summarySource.deviceUpdateMs,
    summaryMs: summarySource.summaryMs,
    summarySkipped: summarySource.summarySkipped,
    summaryScheduled: summarySource.summaryScheduled,
    rawStored: summarySource.rawStored,
    rawStatus: summarySource.rawStatus,
    rawFrameCount: summarySource.rawFrameCount,
    rawStoredCount: summarySource.rawStoredCount,
    rawUpdatedCount: summarySource.rawUpdatedCount,
    rawSkippedCount: summarySource.rawSkippedCount,
    touchedDates: Array.isArray(summarySource.touchedDates) ? summarySource.touchedDates.slice(0, 4) : summarySource.touchedDates,
    summaryDates: Array.isArray(summarySource.summaryDates) ? summarySource.summaryDates.slice(0, 4) : summarySource.summaryDates
  };
};

const getHistoryPageResponseObject = (response: unknown): Record<string, any> | null => {
  if (!response || typeof response !== 'object' || Array.isArray(response)) return null;
  return response as Record<string, any>;
};

const isHistoryPageRawPersistedBySubmit = (response: unknown, expectedRawFrameCount: number) => {
  if (expectedRawFrameCount <= 0) return false;
  const summary = summarizeHistoryPageSubmitResponse(response);
  const rawStatus = String(summary.rawStatus || '').toLowerCase();
  const rawFrameCount = Number(summary.rawFrameCount || 0);
  const rawStoredCount = Number(summary.rawStoredCount || 0);
  const rawUpdatedCount = Number(summary.rawUpdatedCount || 0);
  return summary.rawStored === true || rawStatus === 'done' || rawStoredCount > 0 || rawUpdatedCount > 0 || rawFrameCount >= expectedRawFrameCount;
};

const isHistoryPageSubmitResponseSuccessful = (response: unknown) => {
  const summary = summarizeHistoryPageSubmitResponse(response);
  const code = Number(summary.code);
  if (Number.isFinite(code) && code !== 0 && code !== 200) return false;
  if (summary.success === false) return false;
  return summary.hasResponse;
};

// HTTP 200 does not mean every record was stored: /data/sync reports rejected
// records through failCount/dataStatus/hasGap while still returning code 200.
// Treat any partial acceptance as a failed batch so the records stay pending
// instead of being marked uploaded and silently dropped.
const getHistoryPageSubmitAcceptanceFailure = (response: unknown, expectedCount: number): { reason: string; detail: Record<string, unknown> } | null => {
  const summary = summarizeHistoryPageSubmitResponse(response);
  const failCount = Number(summary.failCount);
  const acceptedCount = Number(summary.acceptedCount);
  const dataStatus = String(summary.dataStatus || '').toLowerCase();
  if (Number.isFinite(failCount) && failCount > 0) {
    return {
      reason: 'fail-count',
      detail: { failCount, acceptedCount: Number.isFinite(acceptedCount) ? acceptedCount : undefined }
    };
  }
  if (Number.isFinite(acceptedCount) && acceptedCount < expectedCount) {
    return { reason: 'accepted-count-short', detail: { acceptedCount, expectedCount } };
  }
  if (dataStatus === 'failed') {
    return { reason: 'data-status-failed', detail: { dataStatus } };
  }
  if (summary.hasGap === true) {
    return { reason: 'accepted-with-gap', detail: {} };
  }
  return null;
};

const createHistoryPageSubmitResponseError = (response: unknown) => {
  const summary = summarizeHistoryPageSubmitResponse(response);
  const message = summary.message || `history upload response code ${summary.code ?? 'unknown'}`;
  const error = new Error(String(message));
  (error as any).response = response;
  (error as any).summary = summary;
  return error;
};

const summarizeHistoryPageQueryResponse = (response: unknown) => {
  const root = getHistoryPageResponseObject(response);
  const payload = root?.data ?? root?.result ?? root?.list ?? response;
  const payloadObject = getHistoryPageResponseObject(payload);
  const payloadArray = Array.isArray(payload)
    ? payload
    : Array.isArray(payloadObject?.list)
      ? payloadObject.list
      : Array.isArray(payloadObject?.records)
        ? payloadObject.records
        : Array.isArray(payloadObject?.data)
          ? payloadObject.data
          : null;

  const valueHints = payloadObject
    ? {
        score: pickHistoryPageRecordValue(payloadObject, ['score', 'sleepScore', 'healthScore']),
        total: pickHistoryPageRecordValue(payloadObject, ['total', 'totalCount', 'count']),
        duration: pickHistoryPageRecordValue(payloadObject, ['duration', 'sleepDuration', 'activeMinutes', 'activityMinutes']),
        heartRate: pickHistoryPageRecordValue(payloadObject, ['heartRate', 'heart_rate', 'avgHeartRate', 'averageHeartRate']),
        bloodOxygen: pickHistoryPageRecordValue(payloadObject, ['bloodOxygen', 'spo2', 'avgSpo2', 'oxygen']),
        hrv: pickHistoryPageRecordValue(payloadObject, [
          'hrv',
          'hrvAvg',
          'avgHrv',
          'avgHrvValue',
          'latestHrvValue',
          'dailyAvgHrvValue',
          'heartRateVariability',
          'heartRateVariabilityAvg'
        ]),
        stress: pickHistoryPageRecordValue(payloadObject, [
          'stress',
          'stressValue',
          'stressIndex',
          'avgStress',
          'avgStressValue',
          'stressAvg',
          'todayStressScore',
          'weekAvgStressScore'
        ]),
        temperature: pickHistoryPageRecordValue(payloadObject, [
          'temperature',
          'temperatureAvg',
          'avgTemperature',
          'bodyTemperature',
          'bodyTemperatureAvg',
          'skinTemperature',
          'skinTemperatureAvg',
          'newValue',
          'avgValue'
        ]),
        bloodSugar: pickHistoryPageRecordValue(payloadObject, [
          'bloodSugar',
          'blood_sugar',
          'bloodSugarValue',
          'blood_sugar_value',
          'bloodSugarAvg',
          'avgBloodSugar',
          'glucose',
          'sugar'
        ]),
        bloodPressure: pickHistoryPageRecordValue(payloadObject, ['bloodPressure', 'blood_pressure', 'bloodPressureValue', 'blood_pressure_value', 'bp', 'bpValue', 'bp_value']),
        systolic: pickHistoryPageRecordValue(payloadObject, ['systolic', 'systolicValue', 'systolicAvg', 'sbp', 'sp', 'highPressure', 'bloodPressureHigh']),
        diastolic: pickHistoryPageRecordValue(payloadObject, ['diastolic', 'diastolicValue', 'diastolicAvg', 'dbp', 'dp', 'lowPressure', 'bloodPressureLow']),
        stepCount: pickHistoryPageRecordValue(payloadObject, ['stepCount', 'steps', 'totalSteps'])
      }
    : {};

  return {
    hasResponse: response !== null && response !== undefined,
    rootType: Array.isArray(response) ? 'array' : typeof response,
    rootKeys: root ? Object.keys(root).slice(0, 20) : [],
    payloadType: Array.isArray(payload) ? 'array' : typeof payload,
    payloadKeys: payloadObject ? Object.keys(payloadObject).slice(0, 20) : [],
    itemCount: payloadArray ? payloadArray.length : undefined,
    sample: payloadArray?.slice(0, 1).map((item) => (item && typeof item === 'object' ? summarizeHistoryPageRecord(item as Record<string, any>) : item)),
    valueHints
  };
};

export const useRingBusinessHistoryPageSync = () => {
  const ringBle = useRingBLE();
  const ringStore = useRingStore();
  const userStore = useUserStore();

  const hasProtocolCandidate = (device?: Record<string, unknown> | null) => Boolean(device?.protocol || device?.deviceId || device?.mac || device?.name || device?.deviceName);
  const getProtocolCandidate = () => {
    const candidates = [ringBle.deviceInfo.value, ringStore.deviceInfo, userStore.deviceInfo, ringStore.boundDevice];
    const candidate = candidates.find((device) => hasProtocolCandidate(device as Record<string, unknown>)) as RingDeviceInfo | undefined;
    if (!candidate) return {};
    return {
      ...candidate,
      name: candidate.name || candidate.deviceName
    };
  };
  const getCurrentProtocol = () => resolveRingProtocol(getProtocolCandidate() as RingDeviceInfo);
  const isCurrentRwRing = () => getCurrentProtocol() === 'rw';
  const hasCurrentCommunicationReady = () => hasAnyRingCommunicationReady(ringBle.deviceInfo.value, ringStore.deviceInfo, userStore.deviceInfo);

  const ensureHistoryPageReady = async (details: Record<string, unknown>, allowRestore = false) => {
    if (hasCurrentCommunicationReady()) return true;

    if (!allowRestore) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-restore-skip', {
        ...details,
        reason: 'restore-disabled-for-readonly-page'
      });
      return false;
    }

    appendRingDiagnosticLog('RW PAGE', 'history-page-restore-start', details);
    try {
      const restored = await ringBle.autoConnectLastDevice();
      appendRingDiagnosticLog('RW PAGE', 'history-page-restore-result', {
        ...details,
        restored,
        ready: hasCurrentCommunicationReady()
      });
      return Boolean(restored || hasCurrentCommunicationReady());
    } catch (error) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-restore-failed', {
        ...details,
        error: formatBleErrorMessage(error, '设备恢复失败')
      });
      return false;
    }
  };

  const getHistoryPageResultRecords = (result: Awaited<ReturnType<typeof ringBle.readLocalData>>) =>
    Array.isArray((result as any)?.records) ? ((result as any).records as Array<Record<string, any>>) : [];

  const getHistoryPageRawUploadFrames = (results: Array<unknown>, deviceMac: string): RingRawHistoryFrame[] => {
    const keyedFrames = new Map<string, RingRawHistoryFrame>();
    for (const result of results) {
      if (!result || typeof result !== 'object') continue;
      const parsed = ((result as any).parsed && typeof (result as any).parsed === 'object' ? (result as any).parsed : result) as Record<string, any>;
      const records = getHistoryPageResultRecords(result as Awaited<ReturnType<typeof ringBle.readLocalData>>);
      const frames = buildRingRawHistoryFrames(records, parsed, deviceMac);
      frames.forEach((frame) => {
        if (frame.rawHash) keyedFrames.set(frame.rawHash, frame);
      });
    }
    return Array.from(keyedFrames.values());
  };

  // Every result that contributes records must itself be a complete read.
  // A focused fallback finishing successfully must not upgrade a partially
  // read primary result to "device read done" — that would let the backend
  // publish summaries computed from incomplete data.
  const isHistoryPageDeviceReadDone = (results: Array<unknown>) => {
    if (!results.length) return false;
    return results.every((result) => {
      const candidates: Array<Record<string, any>> = [];
      if (result && typeof result === 'object') {
        candidates.push(result as Record<string, any>);
        const parsed = (result as Record<string, any>).parsed;
        if (parsed && typeof parsed === 'object') candidates.push(parsed as Record<string, any>);
      }
      if (
        candidates.some(
          (candidate) => String(candidate.status || '').toLowerCase() === 'partial' || candidate.partial === true || candidate.complete === false || candidate.isComplete === false
        )
      ) {
        return false;
      }
      return isRingHistoryReadComplete(candidates as any);
    });
  };

  const uploadHistoryPageRecords = async (records: Array<Record<string, any>>, details: Record<string, unknown>, sinceTimestamp: number, rawResults: Array<unknown> = []) => {
    const deviceMac = getRingSubmitDeviceMac(userStore, getIsIOS(), ringBle.deviceInfo.value, ringStore.deviceInfo, ringStore.boundDevice, getProtocolCandidate());
    if (!deviceMac) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-upload-skip', {
        ...details,
        reason: 'missing-device-mac',
        rawRecordCount: records.length,
        rawRecordSample: records.slice(0, 2).map(summarizeHistoryPageRecord)
      });
      return null;
    }
    const uploadProtocol = getCurrentProtocol() || 'legacy';
    const rawFrames = getHistoryPageRawUploadFrames(rawResults, deviceMac);
    const uploadDeviceReadDone = isHistoryPageDeviceReadDone(rawResults);
    const uploadCoverageStatus = uploadDeviceReadDone ? 'complete' : 'partial';
    const uploadPartial = !uploadDeviceReadDone;
    let rawSubmitResponse: unknown = rawFrames.length > 0 ? { rawStatus: 'pending', rawFrameCount: rawFrames.length } : { rawStatus: 'none', rawFrameCount: 0 };
    if (false && rawFrames.length > 0) {
      try {
        rawSubmitResponse = await submitRingHistoryRawFrames({ deviceMac, frames: rawFrames }, getHistoryPageSilentRequestConfig());
      } catch (rawUploadError) {
        appendRingDiagnosticLog('RW PAGE', 'history-page-raw-upload-failed', {
          ...details,
          deviceMac,
          rawFrameCount: rawFrames.length,
          error: formatBleErrorMessage(rawUploadError, '原始历史数据保存失败'),
          rawError: getHistoryPageRawError(rawUploadError)
        });
        return null;
      }
    }

    const maxVisibleTimestamp = Math.floor(Date.now() / 1000) + 10 * 60;
    const futureFilteredRecords = records.filter((record) => {
      const unixTime = getRingHistoryRecordSyncUnixTime(record);
      return Boolean(unixTime && unixTime > maxVisibleTimestamp);
    });
    const visibleRecords = records.filter((record) => {
      const unixTime = getRingHistoryRecordSyncUnixTime(record);
      return !unixTime || unixTime <= maxVisibleTimestamp;
    });
    const currentSubmitRecords = buildRingHistorySubmitRecords(visibleRecords as any, sinceTimestamp);
    const uploadCheckpointProtocol = uploadProtocol;
    const uploadLastReadTimestamp = getDeviceHistoryCheckpoint(deviceMac, uploadCheckpointProtocol);
    const lastReadFilteredRecords =
      uploadLastReadTimestamp > 0
        ? currentSubmitRecords.filter((record) => {
            return !isHistoryPageRecordAfterLastReadWindow(record, uploadLastReadTimestamp);
          })
        : [];
    const currentCandidateRecords =
      uploadLastReadTimestamp > 0
        ? currentSubmitRecords.filter((record) => {
            return isHistoryPageRecordAfterLastReadWindow(record, uploadLastReadTimestamp);
          })
        : currentSubmitRecords;
    const uploadedRecordKeys = readHistoryPageUploadedRecordKeys(deviceMac);
    const pendingUpload = readHistoryPagePendingUpload();
    const pendingDroppedForOtherDevice = Boolean(pendingUpload && pendingUpload.deviceMac !== deviceMac);
    if (pendingDroppedForOtherDevice) clearHistoryPagePendingUpload(pendingUpload?.deviceMac || '');
    const pendingIsQuarantined = Boolean(pendingUpload && pendingUpload.deviceMac === deviceMac && pendingUpload.attemptCount >= HISTORY_PAGE_PENDING_MAX_ATTEMPTS);
    if (pendingIsQuarantined) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-pending-quarantined', {
        ...details,
        deviceMac,
        attemptCount: pendingUpload?.attemptCount,
        pendingUploadCount: pendingUpload?.dataList.length,
        pendingRecordSetHash: pendingUpload?.recordSetHash
      });
      // After the bounded attempts the records are terminally rejected by the
      // backend. Remember their keys as processed and drop the pending blob:
      // otherwise every fresh device read resubmits the same records and the
      // sync can never make progress or advance the history checkpoint.
      const quarantinedRecordKeys = Array.from(new Set((pendingUpload?.dataList || []).map(getHistoryPageSubmitRecordKey)));
      if (quarantinedRecordKeys.length > 0) {
        quarantinedRecordKeys.forEach((key) => uploadedRecordKeys.add(key));
        writeHistoryPageUploadedRecordKeys(deviceMac, quarantinedRecordKeys);
        clearHistoryPagePendingUpload(deviceMac);
        appendRingDiagnosticLog('RW PAGE', 'history-page-pending-quarantine-promoted', {
          ...details,
          deviceMac,
          quarantinedRecordCount: quarantinedRecordKeys.length
        });
      }
    }
    // Read the split after quarantine promotion so records promoted in this
    // run are treated as processed instead of being resubmitted once more.
    const currentUploadSplit = filterAlreadyUploadedHistoryPageRecords(currentCandidateRecords, uploadedRecordKeys);
    const pendingRecords: RingHistorySubmitRecord[] =
      pendingUpload && !pendingIsQuarantined && pendingUpload.deviceMac === deviceMac
        ? pendingUpload.dataList.filter((record) => !uploadedRecordKeys.has(getHistoryPageSubmitRecordKey(record)))
        : [];
    const submitPreviewRecords = mergeHistoryPageSubmitRecords(pendingRecords, currentUploadSplit.submitRecords);
    const submitRecordSetHash = getHistoryPageSubmitRecordSetHash(submitPreviewRecords);
    // Reuse the previous session/batch id only for the exact same payload so a
    // lost response is replayed from the backend receipt instead of re-processed.
    const reusePendingUploadIdentity = Boolean(
      pendingUpload &&
      pendingUpload.deviceMac === deviceMac &&
      !pendingIsQuarantined &&
      pendingUpload.uploadSessionId &&
      pendingUpload.batchId &&
      pendingUpload.recordSetHash === submitRecordSetHash &&
      areHistoryPageRecordSetsIdentical(pendingUpload.dataList, submitPreviewRecords)
    );
    const uploadSessionId = reusePendingUploadIdentity && pendingUpload?.uploadSessionId ? pendingUpload.uploadSessionId : createUploadSessionId(uploadProtocol);
    const uploadBatchId = reusePendingUploadIdentity && pendingUpload?.batchId ? pendingUpload.batchId : buildHistoryPageBatchId(uploadSessionId, deviceMac, submitPreviewRecords);
    const uploadSignature = getHistoryPageUploadSignature(deviceMac, uploadProtocol, submitPreviewRecords, rawFrames);
    const uploadSignatureClaim = claimHistoryPageUploadSignature(uploadSignature);
    if (!uploadSignatureClaim.ok) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-upload-skip', {
        ...details,
        reason: uploadSignatureClaim.reason,
        deviceMac,
        uploadProtocol,
        uploadSignatureLength: uploadSignature.length,
        rawFrameCount: rawFrames.length,
        rawRecordCount: records.length,
        submitRecordCount: submitPreviewRecords.length,
        currentSubmitRecordCount: currentSubmitRecords.length,
        currentCandidateRecordCount: currentCandidateRecords.length,
        newSubmitRecordCount: currentUploadSplit.submitRecords.length,
        alreadyUploadedCount: currentUploadSplit.alreadyUploadedRecords.length,
        uploadedRecordKeyCount: uploadedRecordKeys.size,
        pendingUploadCount: pendingRecords.length,
        pendingUploadQuarantined: pendingIsQuarantined,
        pendingDroppedForOtherDevice,
        rawMetricCounts: countHistoryPageRecordMetrics(records),
        submitMetricCounts: countHistoryPageRecordMetrics(submitPreviewRecords as any),
        rawRecordSample: records.slice(0, 2).map(summarizeHistoryPageRecord),
        submitRecordSample: submitPreviewRecords.slice(0, 2)
      });
      return null;
    }

    if (submitPreviewRecords.length === 0 && rawFrames.length === 0) {
      releaseHistoryPageUploadSignature(uploadSignature);
      appendRingDiagnosticLog('RW PAGE', 'history-page-upload-skip', {
        ...details,
        reason: pendingIsQuarantined ? 'pending-quarantined-no-other-records' : 'no-records-no-raw-frames',
        deviceMac,
        uploadProtocol,
        currentSubmitRecordCount: currentSubmitRecords.length,
        currentCandidateRecordCount: currentCandidateRecords.length,
        uploadedRecordKeyCount: uploadedRecordKeys.size,
        pendingUploadCount: pendingUpload?.dataList.length || 0,
        pendingUploadQuarantined: pendingIsQuarantined
      });
      return null;
    }

    const backendBinding = await assertBackendUploadBinding(deviceMac, getHistoryPageSilentRequestConfig() as any);
    if (!backendBinding.ok) {
      releaseHistoryPageUploadSignature(uploadSignature);
      const shouldRetainPendingUpload = backendBinding.reasonCode === 'CURRENT_BINDING_REQUEST_FAILED' || backendBinding.reasonCode === 'CURRENT_BINDING_REQUEST_TIMEOUT';
      // 绑定探测超时/断网没有拿到后端的明确结论，不能消耗隔离次数：
      // 否则连续 5 次网络失败就会把从未上传成功的记录当成"后端已拒绝"永久丢弃。
      const savedPending =
        shouldRetainPendingUpload && submitPreviewRecords.length > 0
          ? writeHistoryPagePendingUpload(deviceMac, submitPreviewRecords, pendingUpload?.recordSetHash === submitRecordSetHash ? pendingUpload?.attemptCount || 0 : 0, {
              uploadSessionId,
              batchId: uploadBatchId,
              recordSetHash: submitRecordSetHash
            })
          : null;
      appendRingDiagnosticLog('RW PAGE', 'history-page-upload-skip', {
        ...details,
        reason: 'backend-current-binding-invalid',
        reasonCode: backendBinding.reasonCode,
        message: backendBinding.reason,
        deviceMac,
        backendDeviceMac: backendBinding.deviceMac,
        backendDevice: backendBinding.device,
        uploadProtocol,
        uploadSignatureLength: uploadSignature.length,
        rawFrameCount: rawFrames.length,
        rawRecordCount: records.length,
        submitRecordCount: submitPreviewRecords.length,
        backendUploaded: false,
        backendSubmitted: false,
        pendingUploadSaved: Boolean(savedPending),
        pendingUploadCount: savedPending?.dataList.length || submitPreviewRecords.length,
        pendingAttemptCount: savedPending?.attemptCount || (pendingUpload?.attemptCount || 0) + 1,
        rawRecordSample: records.slice(0, 2).map(summarizeHistoryPageRecord)
      });
      if (backendBinding.reasonCode === 'NO_ACTIVE_BINDING') {
        await clearFrontendRingBindingState(userStore, ringStore);
      }
      return null;
    }

    if (submitPreviewRecords.length === 0) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-upload-skip', {
        ...details,
        reason: records.length === 0 ? 'no-records' : 'no-submittable-records',
        deviceMac,
        rawFrameCount: rawFrames.length,
        rawFrameStored: rawFrames.length > 0,
        rawSubmitResponse,
        rawRecordCount: records.length,
        currentSubmitRecordCount: currentSubmitRecords.length,
        currentCandidateRecordCount: currentCandidateRecords.length,
        lastReadFilteredRecordCount: lastReadFilteredRecords.length,
        uploadLastReadTimestamp,
        newSubmitRecordCount: currentUploadSplit.submitRecords.length,
        alreadyUploadedCount: currentUploadSplit.alreadyUploadedRecords.length,
        uploadedRecordKeyCount: uploadedRecordKeys.size,
        futureFilteredOutCount: futureFilteredRecords.length,
        pendingUploadCount: pendingRecords.length,
        pendingUploadQuarantined: pendingIsQuarantined,
        pendingDroppedForOtherDevice,
        rawMetricCounts: countHistoryPageRecordMetrics(records),
        submitMetricCounts: countHistoryPageRecordMetrics(submitPreviewRecords as any),
        rawRecordSample: records.slice(0, 2).map(summarizeHistoryPageRecord),
        futureFilteredRecordSample: futureFilteredRecords.slice(0, 2).map(summarizeHistoryPageRecord)
      });
      if (rawFrames.length > 0) {
        const rawOnlySession = stagePendingUploadSession({
          uploadSessionId: createUploadSessionId(`${uploadProtocol}_raw`),
          deviceMac: String(deviceMac),
          protocol: uploadProtocol,
          bindingId: backendBinding.bindingId == null ? undefined : String(backendBinding.bindingId),
          bindingVersion: backendBinding.bindingVersion == null ? undefined : String(backendBinding.bindingVersion),
          dataUserId: backendBinding.dataUserId == null ? undefined : String(backendBinding.dataUserId),
          dataList: [],
          rawFrames,
          deviceReadDone: uploadDeviceReadDone,
          historyCompleted: uploadDeviceReadDone,
          partialUpload: uploadPartial,
          coverageStatus: uploadCoverageStatus,
          canDeleteDeviceBlocks: uploadDeviceReadDone
        });
        appendRingDiagnosticLog('RW PAGE', 'upload-start', {
          ...details,
          stage: 'history-page-raw-upload',
          reason: 'no-submittable-records',
          uploadSessionId: rawOnlySession.uploadSessionId,
          deviceMac,
          rawFrameCount: rawFrames.length
        });
        void uploadPendingRawFramesInBackground(rawOnlySession, (params) => submitRingHistoryRawFrames(params, getHistoryPageSilentRequestConfig()))
          .then((rawResponse) => {
            completeHistoryPageUploadSignature(uploadSignature);
            appendRingDiagnosticLog('RW PAGE', 'upload-result', {
              ...details,
              stage: 'history-page-raw-upload',
              reason: 'no-submittable-records',
              uploadSessionId: rawOnlySession.uploadSessionId,
              deviceMac,
              rawFrameCount: rawFrames.length,
              rawResponse: summarizeHistoryPageSubmitResponse(rawResponse)
            });
          })
          .catch((rawUploadError) => {
            releaseHistoryPageUploadSignature(uploadSignature);
            appendRingDiagnosticLog('RW PAGE', 'history-page-raw-upload-failed', {
              ...details,
              reason: 'no-submittable-records',
              uploadSessionId: rawOnlySession.uploadSessionId,
              deviceMac,
              rawFrameCount: rawFrames.length,
              error: formatBleErrorMessage(rawUploadError, 'raw history upload failed'),
              rawError: getHistoryPageRawError(rawUploadError)
            });
            appendRingDiagnosticLog('RW PAGE', 'upload-failed', {
              ...details,
              stage: 'history-page-raw-upload',
              reason: 'no-submittable-records',
              uploadSessionId: rawOnlySession.uploadSessionId,
              deviceMac,
              rawFrameCount: rawFrames.length,
              error: formatBleErrorMessage(rawUploadError, 'raw history upload failed'),
              rawError: getHistoryPageRawError(rawUploadError)
            });
          });
      }
      if (rawFrames.length === 0) {
        releaseHistoryPageUploadSignature(uploadSignature);
      }
      return null;
    }
    const uploadSession = stagePendingUploadSession({
      uploadSessionId,
      deviceMac: String(deviceMac),
      protocol: uploadProtocol,
      bindingId: backendBinding.bindingId == null ? undefined : String(backendBinding.bindingId),
      bindingVersion: backendBinding.bindingVersion == null ? undefined : String(backendBinding.bindingVersion),
      dataUserId: backendBinding.dataUserId == null ? undefined : String(backendBinding.dataUserId),
      dataList: submitPreviewRecords,
      rawFrames,
      deviceReadDone: uploadDeviceReadDone,
      historyCompleted: uploadDeviceReadDone,
      partialUpload: uploadPartial,
      coverageStatus: uploadCoverageStatus,
      canDeleteDeviceBlocks: uploadDeviceReadDone
    });
    const uploadDetails = {
      ...details,
      endpoint: HISTORY_PAGE_UPLOAD_ENDPOINT,
      uploadSessionId: uploadSession.uploadSessionId,
      uploadTimeoutMs: HISTORY_PAGE_UPLOAD_TIMEOUT_MS,
      backendUploadStarted: true,
      deviceMac,
      rawRecordCount: records.length,
      currentSubmitRecordCount: currentSubmitRecords.length,
      currentCandidateRecordCount: currentCandidateRecords.length,
      lastReadFilteredRecordCount: lastReadFilteredRecords.length,
      uploadLastReadTimestamp,
      newSubmitRecordCount: currentUploadSplit.submitRecords.length,
      alreadyUploadedCount: currentUploadSplit.alreadyUploadedRecords.length,
      uploadedRecordKeyCount: uploadedRecordKeys.size,
      pendingUploadCount: pendingRecords.length,
      pendingAttemptCount: pendingUpload?.attemptCount || 0,
      pendingDroppedForOtherDevice,
      submitRecordCount: submitPreviewRecords.length,
      rawMetricCounts: countHistoryPageRecordMetrics(records),
      submitMetricCounts: countHistoryPageRecordMetrics(submitPreviewRecords as any),
      rawFrameCount: rawFrames.length,
      deviceReadDone: uploadDeviceReadDone,
      historyCompleted: uploadDeviceReadDone,
      partialUpload: uploadPartial,
      coverageStatus: uploadCoverageStatus,
      rawSubmitResponse,
      rawRecordSample: records.slice(0, 2).map(summarizeHistoryPageRecord),
      submitRecordSample: submitPreviewRecords.slice(0, 2)
    };
    appendRingDiagnosticLog('RW PAGE', 'history-page-upload-start', uploadDetails);
    appendRingDiagnosticLog('RW PAGE', 'upload-start', {
      ...uploadDetails,
      stage: 'history-page-data-upload'
    });

    let submitResponse: unknown;
    try {
      submitResponse = await submitData(
        {
          deviceMac,
          batchId: uploadBatchId,
          dataList: submitPreviewRecords,
          ...buildParsedUploadSyncMeta(uploadSession)
        },
        getHistoryPageSilentRequestConfig()
      );
      if (!isHistoryPageSubmitResponseSuccessful(submitResponse)) {
        throw createHistoryPageSubmitResponseError(submitResponse);
      }
      const acceptanceFailure = getHistoryPageSubmitAcceptanceFailure(submitResponse, submitPreviewRecords.length);
      if (acceptanceFailure) {
        const error = new Error(`历史数据仅部分入库: ${acceptanceFailure.reason}`);
        (error as any).acceptanceFailure = acceptanceFailure;
        throw error;
      }
      markPendingUploadDataDone(uploadSession.uploadSessionId, submitResponse);
      if (isHistoryPageRawPersistedBySubmit(submitResponse, rawFrames.length)) {
        rawSubmitResponse = submitResponse;
        markPendingUploadRawDone(uploadSession.uploadSessionId, submitResponse);
      }
    } catch (uploadError) {
      releaseHistoryPageUploadSignature(uploadSignature);
      markPendingUploadDataFailed(uploadSession.uploadSessionId, uploadError);
      // Keep every record in pending until the backend confirms acceptance,
      // including batches that returned HTTP 200 with failCount > 0.
      //
      // Only a *received* backend rejection consumes one of the bounded attempts.
      // Network timeouts / lost responses carry no backend conclusion: the same
      // batch may still be processed server-side (the session/batch id is reused
      // for replay), so counting them as "rejected" would quarantine records that
      // were never refused and silently drop them after five timeouts.
      const backendRejectedBatch = Boolean((uploadError as any)?.acceptanceFailure || (uploadError as any)?.response);
      const samePendingRecordSet = pendingUpload?.recordSetHash === submitRecordSetHash;
      const nextAttemptCount = backendRejectedBatch
        ? samePendingRecordSet
          ? (pendingUpload?.attemptCount || 0) + 1
          : 1
        : samePendingRecordSet
          ? pendingUpload?.attemptCount || 0
          : 0;
      const savedPending = pendingIsQuarantined
        ? null
        : writeHistoryPagePendingUpload(deviceMac, submitPreviewRecords, nextAttemptCount, { uploadSessionId, batchId: uploadBatchId, recordSetHash: submitRecordSetHash });
      appendRingDiagnosticLog('RW PAGE', 'history-page-upload-failed', {
        ...uploadDetails,
        backendUploaded: false,
        backendSubmitted: false,
        pendingUploadSaved: Boolean(savedPending),
        pendingUploadCount: savedPending?.dataList.length || submitPreviewRecords.length,
        pendingAttemptCount: savedPending?.attemptCount || nextAttemptCount,
        error: formatBleErrorMessage(uploadError, HISTORY_PAGE_SUBMIT_FAILED_MESSAGE),
        rawError: getHistoryPageRawError(uploadError)
      });
      appendRingDiagnosticLog('RW PAGE', 'upload-failed', {
        ...uploadDetails,
        stage: 'history-page-data-upload',
        backendUploaded: false,
        backendSubmitted: false,
        pendingUploadSaved: Boolean(savedPending),
        pendingUploadCount: savedPending?.dataList.length || submitPreviewRecords.length,
        pendingAttemptCount: savedPending?.attemptCount || nextAttemptCount,
        error: formatBleErrorMessage(uploadError, HISTORY_PAGE_SUBMIT_FAILED_MESSAGE),
        rawError: getHistoryPageRawError(uploadError)
      });
      if (!isExpectedBleRuntimeError(uploadError)) {
        formatBleErrorMessage(uploadError);
      }
      return null;
    }
    if (rawFrames.length > 0 && !isHistoryPageRawPersistedBySubmit(submitResponse, rawFrames.length)) {
      rawSubmitResponse = { rawStatus: 'scheduled', uploadSessionId: uploadSession.uploadSessionId, rawFrameCount: rawFrames.length };
      appendRingDiagnosticLog('RW PAGE', 'upload-start', {
        ...details,
        stage: 'history-page-raw-upload',
        uploadSessionId: uploadSession.uploadSessionId,
        deviceMac,
        rawFrameCount: rawFrames.length
      });
      void uploadPendingRawFramesInBackground(uploadSession, (params) => submitRingHistoryRawFrames(params, getHistoryPageSilentRequestConfig()))
        .then((rawResponse) => {
          appendRingDiagnosticLog('RW PAGE', 'upload-result', {
            ...details,
            stage: 'history-page-raw-upload',
            uploadSessionId: uploadSession.uploadSessionId,
            deviceMac,
            rawFrameCount: rawFrames.length,
            rawResponse: summarizeHistoryPageSubmitResponse(rawResponse)
          });
        })
        .catch((rawUploadError) => {
          appendRingDiagnosticLog('RW PAGE', 'history-page-raw-upload-failed', {
            ...details,
            uploadSessionId: uploadSession.uploadSessionId,
            deviceMac,
            rawFrameCount: rawFrames.length,
            error: formatBleErrorMessage(rawUploadError, 'raw history upload failed'),
            rawError: getHistoryPageRawError(rawUploadError)
          });
          appendRingDiagnosticLog('RW PAGE', 'upload-failed', {
            ...details,
            stage: 'history-page-raw-upload',
            uploadSessionId: uploadSession.uploadSessionId,
            deviceMac,
            rawFrameCount: rawFrames.length,
            error: formatBleErrorMessage(rawUploadError, 'raw history upload failed'),
            rawError: getHistoryPageRawError(rawUploadError)
          });
        });
    }
    // A quarantined pending set is kept for diagnostics; never delete it just
    // because a later batch without those records succeeded.
    if (!pendingIsQuarantined) clearHistoryPagePendingUpload(deviceMac);
    const uploadedRecordKeyCount = writeHistoryPageUploadedRecordKeys(
      deviceMac,
      submitPreviewRecords.map((record) => getHistoryPageSubmitRecordKey(record))
    );
    const maxTimestamp = submitPreviewRecords.reduce((latest, record) => {
      return Math.max(latest, getRingHistoryRecordSyncUnixTime(record) || 0);
    }, 0);
    completeHistoryPageUploadSignature(uploadSignature);
    const previousLastReadTimestamp = getDeviceHistoryCheckpoint(deviceMac, uploadCheckpointProtocol);
    if (!uploadPartial && maxTimestamp > 0 && maxTimestamp > previousLastReadTimestamp) {
      setDeviceHistoryCheckpoint(deviceMac, uploadCheckpointProtocol, maxTimestamp);
      userStore.updateLastReadTimestamp(maxTimestamp);
    } else if (uploadPartial && maxTimestamp > 0) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-checkpoint-kept-partial', {
        ...details,
        deviceMac,
        maxTimestamp,
        previousLastReadTimestamp,
        uploadCheckpointProtocol,
        deviceReadDone: uploadDeviceReadDone,
        historyCompleted: uploadDeviceReadDone,
        partialUpload: uploadPartial,
        coverageStatus: uploadCoverageStatus
      });
    }
    appendRingDiagnosticLog('RW PAGE', 'history-page-upload-result', {
      ...details,
      endpoint: HISTORY_PAGE_UPLOAD_ENDPOINT,
      uploadTimeoutMs: HISTORY_PAGE_UPLOAD_TIMEOUT_MS,
      deviceMac,
      batchId: uploadBatchId,
      submitted: true,
      uploaded: true,
      backendSubmitted: true,
      backendUploaded: true,
      count: submitPreviewRecords.length,
      recordCount: submitPreviewRecords.length,
      rawRecordCount: records.length,
      currentSubmitRecordCount: currentSubmitRecords.length,
      currentCandidateRecordCount: currentCandidateRecords.length,
      lastReadFilteredRecordCount: lastReadFilteredRecords.length,
      newSubmitRecordCount: currentUploadSplit.submitRecords.length,
      alreadyUploadedCount: currentUploadSplit.alreadyUploadedRecords.length,
      pendingUploadCount: pendingRecords.length,
      pendingUploadQuarantined: pendingIsQuarantined,
      pendingAttemptCount: pendingUpload?.attemptCount || 0,
      submitRecordCount: submitPreviewRecords.length,
      uploadedRecordKeyCount,
      futureTimestampFilterEnabled: true,
      futureFilteredOutCount: futureFilteredRecords.length,
      maxVisibleTimestamp,
      maxTimestamp,
      previousLastReadTimestamp,
      uploadCheckpointProtocol,
      lastReadTimestamp: userStore.lastReadTimestamp,
      rawMetricCounts: countHistoryPageRecordMetrics(records),
      uploadRawMetricCounts: countHistoryPageRecordMetrics(records),
      submitMetricCounts: countHistoryPageRecordMetrics(submitPreviewRecords as any),
      rawRecordSample: records.slice(0, 2).map(summarizeHistoryPageRecord),
      futureFilteredRecordSample: futureFilteredRecords.slice(0, 2).map(summarizeHistoryPageRecord),
      submitResponse: summarizeHistoryPageSubmitResponse(submitResponse),
      submitRecordSample: submitPreviewRecords.slice(0, 2)
    });
    appendRingDiagnosticLog('RW PAGE', 'upload-result', {
      ...details,
      stage: 'history-page-data-upload',
      endpoint: HISTORY_PAGE_UPLOAD_ENDPOINT,
      uploadSessionId: uploadSession.uploadSessionId,
      batchId: uploadBatchId,
      uploadTimeoutMs: HISTORY_PAGE_UPLOAD_TIMEOUT_MS,
      deviceMac,
      submitted: true,
      uploaded: true,
      backendSubmitted: true,
      backendUploaded: true,
      count: submitPreviewRecords.length,
      recordCount: submitPreviewRecords.length,
      rawRecordCount: records.length,
      maxTimestamp,
      previousLastReadTimestamp,
      uploadCheckpointProtocol,
      lastReadTimestamp: userStore.lastReadTimestamp,
      rawMetricCounts: countHistoryPageRecordMetrics(records),
      submitMetricCounts: countHistoryPageRecordMetrics(submitPreviewRecords as any),
      submitResponse: summarizeHistoryPageSubmitResponse(submitResponse)
    });
    return {
      submitted: true,
      count: submitPreviewRecords.length,
      maxTimestamp,
      uploadedRecordKeyCount,
      batchId: uploadBatchId,
      submitResponse,
      records: submitPreviewRecords
    };
  };

  const syncBusinessHistoryPage = async (options: SyncRingBusinessHistoryPageOptions) => {
    const dataTypes = Array.from(new Set((options.dataTypes || []).filter(Boolean)));
    if (dataTypes.length === 0) return null;

    if (userStore.reconnectStatus === 'reconnecting' || userStore.isReconnecting === true) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-sync-skip', {
        page: options.page,
        date: options.date,
        dataTypes,
        reason: 'reconnecting'
      });
      return null;
    }

    const protocol = getCurrentProtocol();
    if (protocol !== 'rw') {
      appendRingDiagnosticLog('RW PAGE', 'history-page-sync-skip', {
        page: options.page,
        date: options.date,
        dataTypes,
        protocol,
        reason: 'non-rw'
      });
      return null;
    }

    const readAll = Boolean(options.readAll);
    const allowBackendUpload = canHistoryPageUploadToBackend(options);
    const historyStartDate = getHistoryPageStartDate(options.date, dataTypes, readAll);
    const sinceTimestamp = getHistoryPageSinceTimestamp(historyStartDate, readAll);
    const configuredTimeoutMs = Number(options.timeoutMs);
    const timeoutMs = clampHistoryPageForegroundTimeout(configuredTimeoutMs);
    const logDetails = {
      page: options.page,
      date: options.date,
      historyStartDate,
      dataTypes,
      readAll,
      allowBackendUpload,
      sinceTimestamp,
      timeoutMs
    };

    const diagnosticLock = getRwDiagnosticCommandLock();
    if (diagnosticLock) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-sync-skip', {
        ...logDetails,
        reason: 'rw-diagnostic-command-lock',
        lock: diagnosticLock
      });
      return null;
    }

    if (!options.allowRwDeviceSync) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-sync-skip', {
        ...logDetails,
        reason: 'rw-manual-only'
      });
      return null;
    }

    if (!allowBackendUpload) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-sync-skip', {
        ...logDetails,
        reason: 'readonly-page-no-device-sync'
      });
      return null;
    }

    const ready = await ensureHistoryPageReady(logDetails, allowBackendUpload);
    if (!ready) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-sync-skip', {
        ...logDetails,
        reason: 'not-ready'
      });
      return null;
    }

    appendRingDiagnosticLog('RW PAGE', 'history-page-sync-start', logDetails);

    const startedAt = Date.now();
    try {
      const result = await ringBle.readLocalData(readAll, historyStartDate, dataTypes, {
        timeoutMs,
        silentUploadStatus: true
      });
      const records = getHistoryPageResultRecords(result);
      const uploadRecordGroups: Array<Array<Record<string, any>>> = [records];
      const uploadRawResults: Array<unknown> = [result];
      const fallbackUploadSummaries: Array<Record<string, unknown>> = [];
      const primaryRawMetricCounts = countHistoryPageRecordMetrics(records);
      const primarySubmitRecords = buildRingHistorySubmitRecords(records as any, sinceTimestamp);
      const primarySubmitMetricCounts = countHistoryPageSubmitMetrics(records, sinceTimestamp);
      let latestFallbackResult: unknown = null;
      appendRingDiagnosticLog('RW PAGE', 'history-page-sync-result', {
        ...logDetails,
        elapsedMs: Date.now() - startedAt,
        status: (result as any)?.status,
        deviceUploaded: (result as any)?.uploaded,
        recordCount: records.length,
        submitRecordCount: primarySubmitRecords.length,
        backendUploadPending: primarySubmitRecords.length > 0,
        rawMetricCounts: primaryRawMetricCounts,
        submitMetricCounts: primarySubmitMetricCounts,
        rawRecordSample: records.slice(0, 2).map(summarizeHistoryPageRecord)
      });

      const missingStepSleepMetrics = getMissingStepSleepHistoryMetrics(dataTypes, primarySubmitMetricCounts);
      if (!readAll && hasStepOrSleepHistoryDataType(dataTypes) && missingStepSleepMetrics.length > 0) {
        const fallbackDataTypes = getFocusedStepSleepFallbackDataTypes(missingStepSleepMetrics);
        if (fallbackDataTypes.length === 0) {
          appendRingDiagnosticLog('RW PAGE', 'history-page-fallback-skip', {
            ...logDetails,
            reason: 'empty-step-sleep-fallback-types',
            missingMetrics: missingStepSleepMetrics
          });
        } else {
          // RW sleep blocks can arrive after the immediate AB-key ACK. Give the
          // focused all-history fallback enough time to receive the file list and
          // payload; keep the existing legacy/L19 foreground budget unchanged.
          const fallbackTimeoutMs =
            getCurrentProtocol() === 'rw'
              ? Math.max(timeoutMs, RW_MISSING_STEP_SLEEP_FALLBACK_TIMEOUT_MS)
              : clampHistoryPageForegroundTimeout(timeoutMs, EMPTY_HISTORY_FALLBACK_TIMEOUT_MS);
          const fallbackEvents = records.length === 0 ? HISTORY_PAGE_EMPTY_FALLBACK_EVENTS : HISTORY_PAGE_MISSING_STEP_SLEEP_FALLBACK_EVENTS;
          const fallbackDetails = {
            ...logDetails,
            dataTypes: fallbackDataTypes,
            readAll: true,
            timeoutMs: fallbackTimeoutMs,
            fallback: records.length === 0 ? 'empty-primary-step-sleep' : 'missing-primary-step-sleep',
            fallbackFocus: fallbackDataTypes[0],
            primaryDataTypes: dataTypes,
            primarySinceTimestamp: sinceTimestamp,
            primaryRawMetricCounts,
            primarySubmitMetricCounts,
            missingMetrics: missingStepSleepMetrics
          };
          appendRingDiagnosticLog('RW PAGE', fallbackEvents.start, fallbackDetails);
          const fallbackStartedAt = Date.now();
          try {
            const fallbackResult = await ringBle.readLocalData(true, historyStartDate, fallbackDataTypes, {
              timeoutMs: fallbackTimeoutMs,
              silentUploadStatus: true
            });
            const fallbackRecords = getHistoryPageResultRecords(fallbackResult);
            const fallbackSubmitRecords = buildRingHistorySubmitRecords(fallbackRecords as any, sinceTimestamp);
            uploadRecordGroups.push(fallbackRecords);
            uploadRawResults.push(fallbackResult);
            fallbackUploadSummaries.push({
              fallback: fallbackDetails.fallback,
              dataTypes: fallbackDataTypes,
              rawRecordCount: fallbackRecords.length,
              submitRecordCount: fallbackSubmitRecords.length
            });
            appendRingDiagnosticLog('RW PAGE', fallbackEvents.result, {
              ...fallbackDetails,
              elapsedMs: Date.now() - fallbackStartedAt,
              status: (fallbackResult as any)?.status,
              deviceUploaded: (fallbackResult as any)?.uploaded,
              recordCount: fallbackRecords.length,
              submitRecordCount: fallbackSubmitRecords.length,
              backendUploadPending: fallbackSubmitRecords.length > 0,
              rawMetricCounts: countHistoryPageRecordMetrics(fallbackRecords),
              submitMetricCounts: countHistoryPageSubmitMetrics(fallbackRecords, sinceTimestamp),
              rawRecordSample: fallbackRecords.slice(0, 2).map(summarizeHistoryPageRecord)
            });
            if (fallbackRecords.length > 0) latestFallbackResult = fallbackResult;
          } catch (fallbackError) {
            appendRingDiagnosticLog('RW PAGE', fallbackEvents.failed, {
              ...fallbackDetails,
              elapsedMs: Date.now() - fallbackStartedAt,
              error: formatBleErrorMessage(fallbackError, HISTORY_PAGE_FALLBACK_READ_FAILED_MESSAGE),
              rawError: getHistoryPageRawError(fallbackError)
            });
            if (!isExpectedBleRuntimeError(fallbackError)) {
              formatBleErrorMessage(fallbackError);
            }
          }
        }
      }

      const missingVitalMetrics = getMissingVitalHistoryMetrics(dataTypes, primarySubmitMetricCounts);
      if (!readAll && missingVitalMetrics.length > 0) {
        const fallbackDataTypes = getVitalFallbackDataTypes(missingVitalMetrics);
        if (fallbackDataTypes.length > 0) {
          const fallbackTimeoutMs = clampHistoryPageForegroundTimeout(timeoutMs, MISSING_VITAL_HISTORY_FALLBACK_TIMEOUT_MS);
          const fallbackDetails = {
            ...logDetails,
            dataTypes: fallbackDataTypes,
            readAll: true,
            timeoutMs: fallbackTimeoutMs,
            fallback: records.length === 0 ? 'empty-primary-vital' : 'missing-primary-vital',
            primaryDataTypes: dataTypes,
            primarySinceTimestamp: sinceTimestamp,
            primaryRawMetricCounts,
            primarySubmitMetricCounts,
            missingMetrics: missingVitalMetrics
          };
          appendRingDiagnosticLog('RW PAGE', HISTORY_PAGE_MISSING_VITAL_FALLBACK_EVENTS.start, fallbackDetails);
          const fallbackStartedAt = Date.now();
          try {
            const fallbackResult = await ringBle.readLocalData(true, historyStartDate, fallbackDataTypes, {
              timeoutMs: fallbackTimeoutMs,
              silentUploadStatus: true
            });
            const fallbackRecords = getHistoryPageResultRecords(fallbackResult);
            const fallbackSubmitRecords = buildRingHistorySubmitRecords(fallbackRecords as any, sinceTimestamp);
            uploadRecordGroups.push(fallbackRecords);
            uploadRawResults.push(fallbackResult);
            fallbackUploadSummaries.push({
              fallback: fallbackDetails.fallback,
              dataTypes: fallbackDataTypes,
              rawRecordCount: fallbackRecords.length,
              submitRecordCount: fallbackSubmitRecords.length
            });
            appendRingDiagnosticLog('RW PAGE', HISTORY_PAGE_MISSING_VITAL_FALLBACK_EVENTS.result, {
              ...fallbackDetails,
              elapsedMs: Date.now() - fallbackStartedAt,
              status: (fallbackResult as any)?.status,
              deviceUploaded: (fallbackResult as any)?.uploaded,
              recordCount: fallbackRecords.length,
              submitRecordCount: fallbackSubmitRecords.length,
              backendUploadPending: fallbackSubmitRecords.length > 0,
              rawMetricCounts: countHistoryPageRecordMetrics(fallbackRecords),
              submitMetricCounts: countHistoryPageSubmitMetrics(fallbackRecords, sinceTimestamp),
              rawRecordSample: fallbackRecords.slice(0, 2).map(summarizeHistoryPageRecord)
            });
            if (fallbackRecords.length > 0) latestFallbackResult = fallbackResult;
          } catch (fallbackError) {
            appendRingDiagnosticLog('RW PAGE', HISTORY_PAGE_MISSING_VITAL_FALLBACK_EVENTS.failed, {
              ...fallbackDetails,
              elapsedMs: Date.now() - fallbackStartedAt,
              error: formatBleErrorMessage(fallbackError, HISTORY_PAGE_FALLBACK_READ_FAILED_MESSAGE),
              rawError: getHistoryPageRawError(fallbackError)
            });
            if (!isExpectedBleRuntimeError(fallbackError)) {
              formatBleErrorMessage(fallbackError);
            }
          }
        }
      }

      const combinedUploadRecords = uploadRecordGroups.flat();
      const combinedSubmitRecords = buildRingHistorySubmitRecords(combinedUploadRecords as any, sinceTimestamp);
      const uploadDetails = {
        ...logDetails,
        uploadMode: 'merged-after-fallback',
        primaryRawRecordCount: records.length,
        primarySubmitRecordCount: primarySubmitRecords.length,
        fallbackUploadSummaries,
        combinedRawRecordCount: combinedUploadRecords.length,
        combinedSubmitRecordCount: combinedSubmitRecords.length
      };
      let backendUploadResult: Awaited<ReturnType<typeof uploadHistoryPageRecords>> = null;
      if (allowBackendUpload) {
        try {
          backendUploadResult = await uploadHistoryPageRecords(combinedUploadRecords, uploadDetails, sinceTimestamp, uploadRawResults);
        } catch (uploadError) {
          appendRingDiagnosticLog('RW PAGE', 'history-page-upload-failed', {
            ...uploadDetails,
            backendUploaded: false,
            backendSubmitted: false,
            error: formatBleErrorMessage(uploadError, HISTORY_PAGE_SUBMIT_FAILED_MESSAGE),
            rawError: getHistoryPageRawError(uploadError)
          });
          if (!isExpectedBleRuntimeError(uploadError)) {
            formatBleErrorMessage(uploadError);
          }
        }
      } else {
        appendRingDiagnosticLog('RW PAGE', 'history-page-upload-skip', {
          ...uploadDetails,
          reason: 'backend-upload-not-allowed-for-page'
        });
      }

      const deviceResult = (latestFallbackResult || result) as Record<string, any> | null;
      const backendUploaded = backendUploadResult?.submitted === true;
      const pendingUploadAfterAttempt = readHistoryPagePendingUpload();
      const currentSubmitDeviceMac = getRingSubmitDeviceMac(userStore, getIsIOS(), ringBle.deviceInfo.value, ringStore.deviceInfo, ringStore.boundDevice, getProtocolCandidate());
      const pendingUploadOwnedByCurrentDevice = Boolean(pendingUploadAfterAttempt && pendingUploadAfterAttempt.deviceMac === currentSubmitDeviceMac);
      const pendingUploadSaved = Boolean(!backendUploaded && pendingUploadOwnedByCurrentDevice && pendingUploadAfterAttempt && pendingUploadAfterAttempt.dataList.length > 0);
      const pendingUploadQuarantined = Boolean(
        pendingUploadOwnedByCurrentDevice && pendingUploadAfterAttempt && pendingUploadAfterAttempt.attemptCount >= HISTORY_PAGE_PENDING_MAX_ATTEMPTS
      );
      return {
        ...(deviceResult && typeof deviceResult === 'object' ? deviceResult : {}),
        uploaded: backendUploaded,
        backendUploaded,
        backendSubmitted: backendUploaded,
        pendingUploadSaved,
        pendingUploadQuarantined
      };
    } catch (error) {
      appendRingDiagnosticLog('RW PAGE', 'history-page-sync-failed', {
        ...logDetails,
        elapsedMs: Date.now() - startedAt,
        error: formatBleErrorMessage(error, '历史数据同步失败'),
        rawError: getHistoryPageRawError(error)
      });
      if (!isExpectedBleRuntimeError(error)) {
        formatBleErrorMessage(error);
      }
      return null;
    }
  };

  const logHistoryPageQueryResult = (options: LogHistoryPageQueryOptions) => {
    if (!isCurrentRwRing()) return;
    appendRingDiagnosticLog('RW PAGE', 'history-page-query-result', {
      page: options.page,
      date: options.date,
      endpoint: options.endpoint,
      response: summarizeHistoryPageQueryResponse(options.response)
    });
  };

  const logHistoryPageQueryFailed = (options: LogHistoryPageQueryOptions) => {
    if (!isCurrentRwRing()) return;
    appendRingDiagnosticLog('RW PAGE', 'history-page-query-failed', {
      page: options.page,
      date: options.date,
      endpoint: options.endpoint,
      error: formatBleErrorMessage(options.error, '详情接口请求失败'),
      rawError: getHistoryPageRawError(options.error)
    });
  };

  const queryHistoryPage = async <T>(options: QueryHistoryPageOptions<T>) => {
    try {
      const response = await options.query(getHistoryPageSilentRequestConfig());
      logHistoryPageQueryResult({
        page: options.page,
        date: options.date,
        endpoint: options.endpoint,
        response
      });
      return response;
    } catch (error) {
      logHistoryPageQueryFailed({
        page: options.page,
        date: options.date,
        endpoint: options.endpoint,
        error
      });
      return null;
    }
  };

  return {
    isCurrentRwRing,
    logHistoryPageQueryFailed,
    logHistoryPageQueryResult,
    queryHistoryPage,
    syncBusinessHistoryPage
  };
};
