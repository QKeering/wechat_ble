import { clock } from './sleepReview';
import { optionalNumber } from './preferences';
const minute = (value: unknown) => {
  const match = clock(value).match(/^(\d{2}):(\d{2})$/);
  if (!match || Number(match[1]) >= 24 || Number(match[2]) >= 60) return null;
  return Number(match[1]) * 60 + Number(match[2]);
};
export const sleepBand = (points: any[], startValue: unknown, endValue: unknown) => {
  const start = minute(startValue); let end = minute(endValue);
  if (start == null || end == null || end === start) return [];
  if (end < start) end += 1440;
  if (end - start > 16 * 60) return [];
  const stages: Record<string, 'sleep' | 'awake'> = { '1': 'awake', AWAKE: 'awake', 清醒: 'awake', '2': 'sleep', '3': 'sleep', '4': 'sleep', '5': 'sleep', REM: 'sleep', LIGHT: 'sleep', DEEP: 'sleep', NAP: 'sleep', 浅睡: 'sleep', 深睡: 'sleep', 快速眼动: 'sleep', 小睡: 'sleep' };
  const intervals = (Array.isArray(points) ? points : []).flatMap(point => {
    if (!point || typeof point !== 'object' || Array.isArray(point)) return [];
    const rawStage=point.stageCode ?? point.sleepStageCode ?? point.sleepStage ?? point.sleepType ?? point.value;
    if(typeof rawStage!=='string'&&typeof rawStage!=='number')return [];
    const stage = stages[String(rawStage).toUpperCase()];
    let from = minute(point.startTime ?? point.time); let to = minute(point.endTime);
    if (!stage || from == null) return [];
    if (from < start) from += 1440;
    if (to != null) { if (to < start || to <= from) to += 1440; }
    else { const duration = optionalNumber(point.duration); if (!duration || duration > 960) return []; to = from + duration; }
    if(to-from>960)return [];
    from = Math.max(start, from); to = Math.min(end!, to);
    return to > from ? [{ from, to, stage }] : [];
  }).sort((a, b) => a.from - b.from);
  let previousEnd = start;
  return intervals.flatMap(interval => {
    const from = Math.max(previousEnd, interval.from);
    if (interval.to <= from) return [];
    previousEnd = interval.to;
    return [{ stage: interval.stage, minutes: interval.to - from, style: { left: `${(from - start) / (end! - start) * 100}%`, width: `${(interval.to - from) / (end! - start) * 100}%` } }];
  });
};
