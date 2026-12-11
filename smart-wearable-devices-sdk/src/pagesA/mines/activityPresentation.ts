import { t } from '@/i18n';

const ACTIVITY_STATUS_LABELS: Record<string, string> = {
  ongoing: '进行中',
  upcoming: '即将开始',
  ended: '已结束',
  withdrawn: '已下架'
};

export function activityStatusLabel(status: string): string {
  const key = ACTIVITY_STATUS_LABELS[status];
  return key ? t(key) : status;
}

interface ActivityTimeParts {
  year: number;
  month: number;
  day: number;
  hour: string;
  minute: string;
}

function parts(value: string): ActivityTimeParts | null {
  const n = Date.parse(value);
  if (!Number.isFinite(n)) return null;
  // 活动时间按 UTC+8 展示，与后台配置口径一致。
  const d = new Date(n + 8 * 3600000);
  return {
    year: d.getUTCFullYear(),
    month: d.getUTCMonth() + 1,
    day: d.getUTCDate(),
    hour: String(d.getUTCHours()).padStart(2, '0'),
    minute: String(d.getUTCMinutes()).padStart(2, '0')
  };
}

function dayLabel(p: ActivityTimeParts): string {
  return t('{year}年{month}月{day}日', { year: p.year, month: p.month, day: p.day });
}

export function activityTime(start: string, end: string): string {
  const a = parts(start);
  const b = parts(end);
  if (!a || !b) return t('时间待确认');
  const dayA = dayLabel(a);
  const dayB = dayLabel(b);
  const timeA = `${a.hour}:${a.minute}`;
  const timeB = `${b.hour}:${b.minute}`;
  return dayA === dayB ? t('{day} {start}—{end}', { day: dayA, start: timeA, end: timeB }) : t('{start} 至 {end}', { start: `${dayA} ${timeA}`, end: `${dayB} ${timeB}` });
}
