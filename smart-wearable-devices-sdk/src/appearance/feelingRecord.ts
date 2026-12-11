import { t } from '@/i18n';

export const FEELINGS = ['还好', '有些累', '想休息一下'] as const;
export type FeelingRecord = { date: string; feeling: string; nextStep: string; note?: string; version: number; updatedAt: string };
function validDate(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T12:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0,10) === value;
}
export function readFeelingRecords(raw: unknown): FeelingRecord[] {
  if (!Array.isArray(raw)) return [];
  return raw.filter((r): r is FeelingRecord => Boolean(r && typeof r.date === 'string' && validDate(r.date) && FEELINGS.includes(r.feeling) && typeof r.nextStep === 'string' && (r.note == null || typeof r.note === 'string') && Number.isInteger(r.version) && r.version > 0 && typeof r.updatedAt === 'string'));
}
export function saveFeelingRecord(records: FeelingRecord[], date: string, feeling: string, nextStep = '', note?: string): FeelingRecord[] {
  if (!validDate(date) || !FEELINGS.includes(feeling as any)) throw new Error(t('感受记录无效'));
  const previous = records.find(r => r.date === date);
  const current = { date, feeling, nextStep, note: note == null ? previous?.note || '' : note.trim().slice(0,1000), version: (previous?.version || 0) + 1, updatedAt: new Date().toISOString() };
  return [current, ...records.filter(r => r.date !== date)].sort((a,b) => b.date.localeCompare(a.date)).slice(0,90);
}
export const feelingStorageKey = (userId: unknown) => userId == null || String(userId).trim() === '' ? '' : `qkeer:v2:feelings:${encodeURIComponent(String(userId))}`;
