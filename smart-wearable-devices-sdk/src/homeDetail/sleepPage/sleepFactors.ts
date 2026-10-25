type Factor = { label: string; value: string; progress: number | null };
const number = (value: unknown): number | null => {
  if (value == null || String(value).trim() === '') return null;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
};
const positive = (value: unknown) => { const n = number(value); return n !== null && n > 0 ? n : null; };
const duration = (minutes: number) => `${Math.floor(Math.abs(minutes) / 60)}小时${Math.round(Math.abs(minutes) % 60)}分钟`;
// Older API deployments accidentally localized the "sleep" part of this enum.
const metricSource = (metric: any) => String(metric?.metricSource || '').replace(/^睡眠(?=-window-raw$)/, 'sleep');

export function buildSleepFactors(overview: any = {}, segment: any = {}, heart: any = {}, hrv: any = {}, temperature: any = {}, temperatureUnsupported = false): Factor[] {
  const sections = Array.isArray(segment?.chartDataSection) ? segment.chartDataSection : [];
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
    if (value === null) return '未采集到有效数据';
    if (metric.displayMode === 'proxy' || metric.hrvSource === 'bpm_proxy') return '仅有估算数据，非实测';
    if (metricSource(metric) === 'sleep-window-raw') return `${Math.round(value)}${unit}`;
    if (metricSource(metric) === 'daily-summary-fallback') return `${Math.round(value)}${unit}（当日参考）`;
    return '数据来源待确认';
  };
  const efficiency = hasSleep && awakeKnown ? Math.round(asleep / total * 100) : null;
  const awakePercent = hasSleep && awakeKnown ? Math.round(awake / total * 100) : null;
  const temp = metricSource(temperature) === 'sleep-window-raw' ? positive(temperature?.avgValue) : null;
  return [
    { label: '睡眠心率', value: hasSleep ? metricText(heart, '次/分钟') : '暂无睡眠记录', progress: null },
    { label: '睡眠时长', value: hasSleep ? duration(asleep) : '暂无数据', progress: hasSleep && goal ? Math.min(100, asleep / goal * 100) : null },
    { label: '睡眠效率', value: efficiency !== null ? `${efficiency}%（按已记录分期）` : '缺少完整分期数据', progress: efficiency },
    { label: '睡眠心率变异性', value: hasSleep ? metricText(hrv, '毫秒') : '暂无睡眠记录', progress: null },
    // The current temperature endpoint is all-day, so it cannot represent sleep skin temperature.
    { label: '睡眠皮肤温度', value: temperatureUnsupported ? '此型号不支持体温' : temp !== null ? `${temp.toFixed(1)}°C` : '未采集到睡眠期温度', progress: null },
    { label: '睡眠目标差距', value: hasSleep && goal ? `${asleep < goal ? '−' : asleep > goal ? '+' : ''}${duration(asleep - goal)}` : '未提供睡眠目标', progress: null },
    { label: '清醒时长占比', value: awakePercent !== null ? `${awakePercent}%（按已记录分期）` : '缺少清醒分期数据', progress: awakePercent },
    { label: '睡眠稳定性', value: hasSleep && count !== null && count >= 0 ? `夜间清醒${Math.round(count)}次` : '缺少夜间清醒记录', progress: null }
  ];
}
