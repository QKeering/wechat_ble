const RW_SUSPICIOUS_SLEEP_MINUTES = 12 * 60;

const toNonNegativeNumber = (value: unknown): number | null => {
  if (value == null || value === '') return null;
  const numberValue = Number(String(value).replace(/[^\d.-]/g, ''));
  return Number.isFinite(numberValue) && numberValue >= 0 ? numberValue : null;
};

export const getSleepDurationMinutes = (...values: unknown[]): number => {
  for (const value of values) {
    const minutes = toNonNegativeNumber(value);
    if (minutes != null && minutes > 0) return Math.round(minutes);
  }
  return 0;
};

/**
 * RW 某些固件会在用户醒来后继续上报睡眠阶段。超过 12 小时且没有任何清醒记录时，
 * 不将这条记录作为睡眠时长或评分的展示依据，避免把错误的原始记录包装成健康结论。
 */
export const isSuspiciousRwSleepRecord = (input: {
  protocol?: string | null;
  durationMinutes?: unknown;
  awakeMinutes?: unknown;
  awakeCount?: unknown;
}) => {
  if (String(input.protocol || '').toLowerCase() !== 'rw') return false;

  const durationMinutes = toNonNegativeNumber(input.durationMinutes) || 0;
  if (durationMinutes <= RW_SUSPICIOUS_SLEEP_MINUTES) return false;

  const awakeMinutes = toNonNegativeNumber(input.awakeMinutes);
  const awakeCount = toNonNegativeNumber(input.awakeCount);
  return (awakeMinutes == null || awakeMinutes <= 0) && (awakeCount == null || awakeCount <= 0);
};
