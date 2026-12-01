export const getRawBatteryPercent = (value: unknown) => {
  if ((typeof value !== 'number' && typeof value !== 'string') || value === '') return null;
  const normalized = String(value).replace('%', '').trim();
  if (!normalized) return null;
  const numeric = Number(normalized);
  if (!Number.isFinite(numeric)) return null;
  // 101/102 are protocol sentinels for charging/charged, not percentages.
  // Any other out-of-range byte must also not be displayed as a fabricated
  // 100%, because it can overwrite a genuine RW charge-state packet.
  if (numeric < 0 || numeric > 100) return null;
  return numeric;
};

export const mapBatteryPercentForDisplay = (value: unknown) => {
  const raw = getRawBatteryPercent(value);
  if (raw == null) return null;
  const ranges = [[0,7,0,4],[8,19,5,19],[20,39,20,44],[40,64,45,74],[65,84,75,91],[85,100,92,100]];
  const rounded = Math.round(raw);
  const range = ranges.find(([lo,hi]) => rounded >= lo && rounded <= hi)!;
  const [lo,hi,min,max] = range;
  return Math.round(min + (rounded-lo)/(hi-lo)*(max-min));
};

export const formatBatteryPercentForDisplay = (value: unknown, emptyText = '-') => {
  if (value == null || value === '') return emptyText;
  const text = String(value).trim();
  const displayValue = mapBatteryPercentForDisplay(text);
  if (displayValue != null) return `${displayValue}%`;
  return text;
};

export const isBatteryChargedLike = (...values: unknown[]) =>
  values.some((value) => {
    if (value == null || value === '') return false;
    const text = String(value).trim().toLowerCase();
    return /charged|charge[_\s-]?full|\bfull\b/.test(text) || text.includes('充电完成') || text.includes('已充满');
  });

export const isBatteryChargingLike = (...values: unknown[]) =>
  values.some((value) => {
    if (value == null || value === '') return false;
    const text = String(value).trim().toLowerCase();
    if (/not[_\s-]?charging|not[_\s-]?charge|uncharged/.test(text) || text.includes('未充电')) return false;
    if (isBatteryChargedLike(text)) return false;
    return /charging|charge[_\s-]?ing|on[_\s-]?charge/.test(text) || text.includes('充电中');
  });

export const formatBatteryStatusForDisplay = (value: unknown, status?: unknown, emptyText = '-') => {
  if (isBatteryChargingLike(value, status)) return '充电中';
  if (isBatteryChargedLike(value, status)) return formatBatteryPercentForDisplay(100, emptyText);
  return formatBatteryPercentForDisplay(value, emptyText);
};
