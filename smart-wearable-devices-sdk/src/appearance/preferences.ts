export type AppearanceTemplate = 'classic' | 'v13';
export const APPEARANCE_STORAGE_KEY = 'qkeer:appearance-template:v1';
export const normalizeAppearance = (value: unknown): AppearanceTemplate => value === 'v13' ? 'v13' : 'classic';

export const appearanceTabs = (template: AppearanceTemplate) => template === 'v13'
  ? ['今日', '身体', '我的']
  : ['感知', '健康', '我的'];

/** Null stays missing: a missing measurement must never become a zero. */
export const optionalNumber = (value: unknown): number | null => {
  if (value == null || typeof value === 'boolean' || String(value).trim() === '') return null;
  const number = Number(value);
  return Number.isFinite(number) && number >= 0 ? number : null;
};

export const durationText = (minutes: unknown) => {
  const value = optionalNumber(minutes);
  if (value == null || value <= 0) return '暂无睡眠记录';
  const total = Math.round(value);
  return `${Math.floor(total / 60)}小时${total % 60}分`;
};
