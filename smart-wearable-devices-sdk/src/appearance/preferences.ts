import { t } from '@/i18n';

export type AppearanceTemplate = 'classic' | 'v13';
export const APPEARANCE_STORAGE_KEY = 'qkeer:appearance-template:v1';
// ios-simple-2：简化版仅保留经典外观，避免切到轻刻后重新露出睡眠等内容。
export const normalizeAppearance = (_value: unknown): AppearanceTemplate => 'classic';

export const appearanceTabs = (_template: AppearanceTemplate) => ['感知', '我的'];

/** Null stays missing: a missing measurement must never become a zero. */
export const optionalNumber = (value: unknown): number | null => {
  if ((typeof value !== 'number' && typeof value !== 'string') || String(value).trim() === '') return null;
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 ? number : null;
};

export const durationText = (minutes: unknown) => {
  const value = optionalNumber(minutes);
  if (value == null || value <= 0) return t('暂无睡眠记录');
  const total = Math.round(value);
  return t('{hours}小时{minutes}分', { hours: Math.floor(total / 60), minutes: total % 60 });
};

/** Round the total once, so 59.7 minutes becomes 1h00 instead of 0h00. */
export const durationParts = (value: unknown) => {
  const minutes = optionalNumber(value);
  if (minutes == null || minutes <= 0) return null;
  const total = Math.round(minutes);
  return { hours: Math.floor(total / 60), minutes: total % 60 };
};

/** A daily sleep total cannot exceed a full day. Zero is absence, not an observed night. */
export const dailySleepMinutes = (value: unknown): number | null => {
  const minutes = optionalNumber(value);
  return minutes != null && minutes > 0 && minutes <= 1440 ? minutes : null;
};
export const invalidDailySleepMinutes = (value: unknown) => value != null && String(value).trim() !== '' && (optionalNumber(value) == null || Number(value) > 1440);
