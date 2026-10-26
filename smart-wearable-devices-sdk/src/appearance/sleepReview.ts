import { optionalNumber } from './preferences';

export type SleepReviewRow = { date: string; minutes: number | null; start: string; end: string; failed?: boolean; intervalFailed?: boolean };
export const reviewDates = (end: string): string[] => {
  const date = new Date(`${end}T12:00:00`);
  if (!Number.isFinite(date.getTime())) return [];
  return Array.from({ length: 7 }, (_, index) => {
    const day = new Date(date); day.setDate(day.getDate() - 6 + index);
    return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;
  });
};
export const clock = (value: unknown) => String(value ?? '').match(/(?:^|[ T])(\d{2}:\d{2})(?::\d{2})?/)?.[1] || '';
export const intervalStyle = (row: SleepReviewRow): { left: string; width: string } | null => {
  const minute = (value: string) => { const match = clock(value).match(/^(\d{2}):(\d{2})$/); if (!match) return null; const h = Number(match[1]), m = Number(match[2]); return h < 24 && m < 60 ? h * 60 + m : null; };
  let start = minute(row.start), end = minute(row.end);
  if (start == null || end == null || !row.minutes || row.failed) return null;
  // A shared 20:00–next-day 12:00 axis. Clip only the visual viewport, never the data.
  if (start < 12 * 60) start += 1440;
  if (end < 12 * 60 || end <= start) end += 1440;
  if (end <= start || end - start > 16 * 60) return null;
  const left = Math.max(start, 1200), right = Math.min(end, 2160);
  if (right <= left) return null;
  return { left: `${(left - 1200) / 960 * 100}%`, width: `${(right - left) / 960 * 100}%` };
};
export const validReviewMinutes = (value: unknown) => {
  const minutes = optionalNumber(value);
  return minutes && minutes <= 16 * 60 ? minutes : null;
};
