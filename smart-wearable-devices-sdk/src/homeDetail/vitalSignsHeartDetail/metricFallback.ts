import type { heartRateDetail, Point } from '@/types/api/homeDetail';

export const getMetricNumber = (value: unknown, min = 0, max = Number.POSITIVE_INFINITY) => {
  if (value === null || value === undefined || value === '') return undefined;
  if (typeof value !== 'number' && typeof value !== 'string') return undefined;
  const token = String(value).trim();
  if (!/^\d+(?:\.\d+)?$/.test(token)) return undefined;
  const numeric = Number(token);
  if (!Number.isFinite(numeric) || numeric <= 0) return undefined;
  if (numeric < min || numeric > max) return undefined;
  return numeric;
};

export const pickMetricNumber = (values: unknown[], min = 0, max = Number.POSITIVE_INFINITY) => {
  for (const value of values) {
    const metric = getMetricNumber(value, min, max);
    if (metric !== undefined) return metric;
  }
  return undefined;
};

const getMetricText = (value: unknown, min = 0, max = Number.POSITIVE_INFINITY) => {
  const metric = getMetricNumber(value, min, max);
  return metric !== undefined ? String(metric) : undefined;
};

export const sanitizeMetricChartData = (chartData: Point[] | undefined, min = 0, max = Number.POSITIVE_INFINITY) => {
  if (!Array.isArray(chartData)) return [];
  return chartData
    .map((item) => {
      if (!String(item?.time ?? '').trim()) return undefined;
      const metric = getMetricNumber(item?.value, min, max);
      return metric !== undefined ? { ...item, value: String(metric) } : undefined;
    })
    .filter(Boolean) as Point[];
};

// A date-specific response must not inherit values from the current device cache.
export const verifiedDetail = (source: heartRateDetail | undefined | null, min: number, max: number): heartRateDetail => {
  const range = String(source?.avgValueRange ?? '')
    .trim()
    .split(/\s*[-–~至]\s*/);
  const [low, high] = range.map((part) => getMetricNumber(part, min, max));
  return {
    ...source,
    newValue: getMetricText(source?.newValue, min, max),
    avgValue: getMetricText(source?.avgValue, min, max),
    minValue: getMetricText(source?.minValue, min, max),
    maxValue: getMetricText(source?.maxValue, min, max),
    avgValueRange: range.length === 2 && low !== undefined && high !== undefined && low <= high ? String(low) + '-' + String(high) : undefined,
    chartData: sanitizeMetricChartData(source?.chartData, min, max)
  };
};

// The server must explicitly attest the source. Missing metadata means no display.
export const hasMeasuredHrv = (source?: heartRateDetail | null) =>
  source?.displayMode === 'real' && source.hrvSource === 'device_or_rr' && source.proxyMs == null && !/proxy/i.test(source.algorithmVersion || '');

export const measuredHrvDetail = (source?: heartRateDetail | null): heartRateDetail =>
  hasMeasuredHrv(source) ? verifiedDetail(source, 1, 300) : { displayMode: 'empty', hrvSource: 'none', chartData: [] };
