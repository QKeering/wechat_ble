import { optionalNumber } from './preferences';

export type SleepReviewRow = { date: string; minutes: number | null; start: string; end: string; failed?: boolean; intervalFailed?: boolean; suspicious?: boolean };
export const reviewDates = (end: string, count: number = 7): string[] => {
  if(count!==7&&count!==30)return [];
  if (!/^\d{4}-\d{2}-\d{2}$/.test(end)) return [];
  const date = new Date(`${end}T12:00:00`);
  if (!Number.isFinite(date.getTime()) || date.getFullYear()!==Number(end.slice(0,4)) || date.getMonth()+1!==Number(end.slice(5,7)) || date.getDate()!==Number(end.slice(8))) return [];
  return Array.from({ length: count }, (_, index) => {
    const day = new Date(date); day.setDate(day.getDate() - (count-1) + index);
    return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;
  });
};
export const clock = (value: unknown) => {
 if(typeof value!=='string')return '';
 const match=value.trim().match(/^(?:\d{4}-\d{2}-\d{2}[ T])?(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?$/);
 return match&&Number(match[1])<24&&Number(match[2])<60&&(match[3]==null||Number(match[3])<60)?`${match[1]}:${match[2]}`:'';
};
export function reviewSummary(rows:SleepReviewRow[]) {
 const reported=rows.filter(row=>!row.failed&&!row.suspicious&&validReviewMinutes(row.minutes)!=null);
 return {count:reported.length,minutes:reported.length?Math.round(reported.reduce((sum,row)=>sum+row.minutes!,0)/reported.length):null,
 failed:rows.filter(row=>row.failed).length,review:rows.filter(row=>!row.failed&&row.suspicious).length,
 missing:rows.filter(row=>!row.failed&&!row.suspicious&&validReviewMinutes(row.minutes)==null).length};
}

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
  if(typeof value!=='number'&&typeof value!=='string')return null;
  const minutes = optionalNumber(value);
  return minutes && minutes <= 16 * 60 ? minutes : null;
};
