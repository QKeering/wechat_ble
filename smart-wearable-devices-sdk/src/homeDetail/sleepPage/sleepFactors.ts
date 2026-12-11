import { t } from '@/i18n';

type Factor = { label: string; value: string; progress: number | null; key?:string; summary?:string; explanation?:string[]; components?:any[]; dataStatus?:string };
export function buildSleepScoreFactors(overview:any={}):Factor[]{
  const labels:Record<string,string>={duration:t('睡眠时长'),deepRem:t('深睡与REM'),efficiency:t('睡眠效率'),wake:t('夜间清醒'),hrv:t('心率变异性'),spo2:t('血氧')};
  const explanation=overview?.algorithm?.scoreExplanation;
  if(explanation?.outcome==='unavailable')return [];
  const source=overview?.algorithm?.scoreBreakdown||{};
  const items=Array.isArray(explanation?.items)?explanation.items:[];
  const finite=(v:any)=>typeof v==='number'&&Number.isFinite(v);
  return Object.entries(labels).map(([key,label])=>{
    const item=items.find((v:any)=>v?.key===key&&finite(v.score));
    const score=item?.score??source[key];
    const max=finite(item?.maxScore)?item.maxScore:null;
    const recordedMinutes=Number(overview?.sleepDuration);
    const durationSummary=key==='duration'&&overview?.sleepDuration!=null&&String(overview.sleepDuration).trim()!==''&&Number.isFinite(recordedMinutes)&&recordedMinutes>=0?t('已记录睡眠 {minutes} 分钟', { minutes: Math.round(recordedMinutes) }):'';
    return {key,label:typeof item?.title==='string'?item.title:label,
      value:finite(score)?t('{score}分', { score: max === null ? score : `${score} / ${max}` }):t('暂无分项结果'),progress:null,
      summary:key==='hrv'&&(item?.dataStatus==='default'||item?.evidence?.defaultApplied===true||overview?.algorithm?.hrvDegraded||overview?.algorithm?.metrics?.hrvDegraded)?t('持续记录，了解你的睡眠节奏'):typeof item?.summary==='string'&&item.summary.trim()?item.summary.trim():durationSummary,
      explanation:Array.isArray(item?.explanation)?item.explanation.filter((v:any)=>typeof v==='string'&&v.trim()).map((v:string)=>v.trim()):[],
      components:Array.isArray(item?.components)?item.components.filter((v:any)=>v&&typeof v.title==='string'&&finite(v.score)&&finite(v.maxScore)):[],
      dataStatus:item?.dataStatus||(key==='hrv'&&(overview?.algorithm?.hrvDegraded||overview?.algorithm?.metrics?.hrvDegraded)?'default':undefined)};
  });
}
const number = (value: unknown): number | null => {
  if ((typeof value !== 'number' && typeof value !== 'string') || String(value).trim() === '') return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
};
const positive = (value: unknown) => { const n = number(value); return n !== null && n > 0 ? n : null; };
export function sleepEfficiencyValue(overview:any={},segment:any={}):number|null {
  const explained=overview?.algorithm?.scoreExplanation?.items?.find((item:any)=>item?.key==='efficiency')?.evidence?.percent;
  for(const candidate of [explained,overview?.algorithm?.metrics?.sleepEfficiency,overview?.sleepEfficiency]){
    const value=number(candidate);if(value!==null&&value>=0&&value<=100)return Math.round(value*100)/100;
  }
  // The score contribution is points, never a percentage fallback.
  return buildSleepFactors(overview,segment).find(item=>item.key==='efficiency')?.progress??null;
}
const duration = (minutes: number) => { const total = Math.round(Math.abs(minutes)); return t('{hours}小时{minutes}分钟', { hours: Math.floor(total / 60), minutes: total % 60 }); };
// Older API deployments accidentally localized the "sleep" part of this enum.
const metricSource = (metric: any) => String(metric?.metricSource || '').replace(/^睡眠(?=-window-raw$)/, 'sleep');

export function buildSleepFactors(overview: any = {}, segment: any = {}, heart: any = {}, hrv: any = {}, temperature: any = {}, temperatureUnsupported = false): Factor[] {
  const sections = Array.isArray(segment?.chartDataSection) ? segment.chartDataSection.filter((item: any) => item && typeof item === 'object' && !Array.isArray(item)) : [];
  const stage = (name: string) => positive(sections.find((item: any) => item.time === name)?.value) || 0;
  const asleep = stage('深睡') + stage('浅睡') + stage('快速眼动');
  const awake = stage('清醒');
  const awakeEntry = sections.find((item: any) => item.time === '清醒');
  const awakeValue = number(awakeEntry?.value);
  const awakeKnown = awakeValue !== null && awakeValue >= 0;
  const total = asleep + awake;
  const hasSleep = asleep > 0;
  const count = number(overview?.awakeCount);
  const goal = positive(overview?.targetSleepMinutes);
  const metricText = (metric: any, unit: string) => {
    const value = positive(metric?.avgValue);
    if (value === null) return t('未采集到有效数据');
    if (metric.displayMode === 'proxy' || metric.hrvSource === 'bpm_proxy') return t('仅有估算数据，非实测');
    if (metricSource(metric) === 'sleep-window-raw') return `${Math.round(value)}${unit}`;
    if (metricSource(metric) === 'daily-summary-fallback') return t('{value}{unit}（当日参考）', { value: Math.round(value), unit });
    return t('数据来源待确认');
  };
  const efficiency = hasSleep && awakeKnown ? Math.round(asleep / total * 100) : null;
  const awakePercent = hasSleep && awakeKnown ? Math.round(awake / total * 100) : null;
  const temp = metricSource(temperature) === 'sleep-window-raw' ? positive(temperature?.avgValue) : null;
  const scoreLabels:Record<string,string>={duration:t('时长得分'),deepRem:t('深睡与REM得分'),efficiency:t('效率得分'),wake:t('清醒得分'),hrv:t('HRV得分'),spo2:t('血氧得分')};
  const breakdown=overview?.algorithm?.scoreBreakdown||{};
  const scoreFactors:Factor[]=Object.entries(scoreLabels).filter(([key])=>typeof breakdown[key]==='number'&&Number.isFinite(breakdown[key])).map(([key,label])=>({label,value:t('{score}分', { score: breakdown[key] }),progress:null}));
  return [
    ...scoreFactors,
    { label: t('睡眠心率'), value: hasSleep ? metricText(heart, t('次/分钟')) : t('暂无睡眠记录'), progress: null },
    { label: t('睡眠时长'), value: hasSleep ? duration(asleep) : t('暂无数据'), progress: hasSleep && goal ? Math.min(100, asleep / goal * 100) : null },
    { key: 'efficiency', label: t('睡眠效率'), value: efficiency !== null ? t('{percent}%（按已记录分期）', { percent: efficiency }) : t('缺少完整分期数据'), progress: efficiency },
    { label: t('睡眠心率变异性'), value: hasSleep ? metricText(hrv, t('毫秒')) : t('暂无睡眠记录'), progress: null },
    // The current temperature endpoint is all-day, so it cannot represent sleep skin temperature.
    { label: t('睡眠皮肤温度'), value: temperatureUnsupported ? t('此型号不支持体温') : temp !== null ? `${temp.toFixed(1)}°C` : t('未采集到睡眠期温度'), progress: null },
    { label: t('睡眠目标差距'), value: hasSleep && goal ? `${asleep < goal ? '−' : asleep > goal ? '+' : ''}${duration(asleep - goal)}` : t('未提供睡眠目标'), progress: null },
    { label: t('清醒时长占比'), value: awakePercent !== null ? t('{percent}%（按已记录分期）', { percent: awakePercent }) : t('缺少清醒分期数据'), progress: awakePercent },
    { label: t('睡眠稳定性'), value: hasSleep && count !== null && Number.isInteger(count) && count >= 0 ? t('夜间清醒{count}次', { count }) : t('缺少夜间清醒记录'), progress: null }
  ];
}
