import type { MetabolicCapabilities, MetabolicOverview, MetabolicReport } from '@/api/metabolic';

export const METABOLIC_TARGETS = [
  { key: 'interstitial_glucose', label: '组织间液葡萄糖', unit: 'mmol/L' },
  { key: 'total_cholesterol', label: '总胆固醇 TC', unit: 'mmol/L' },
  { key: 'ldl_cholesterol', label: 'LDL胆固醇', unit: 'mmol/L' },
  { key: 'hdl_cholesterol', label: 'HDL胆固醇', unit: 'mmol/L' },
  { key: 'triglycerides', label: '甘油三酯 TG', unit: 'mmol/L' },
  { key: 'uric_acid', label: '血尿酸', unit: 'μmol/L' }
];
// Missing business access/consent fields are not an authorization grant.
export const hasMetabolicAccess = (cap: MetabolicCapabilities | null) =>
  cap?.featureAccess === true || cap?.featureAccess === 'allowed' || cap?.featureAccess === 'enabled';
export const canReadMetabolic = (cap: MetabolicCapabilities | null) =>
  hasMetabolicAccess(cap) && cap?.consentState === 'granted' && Array.isArray(cap.allowedActions) && cap.allowedActions.includes('read');
export const isMetabolicReportReadable = (overview: MetabolicOverview | null, cap: MetabolicCapabilities | null) =>
  overview?.state === 'ready' && Boolean(overview.report?.assessmentId) &&
  (!cap?.dataKind || cap.dataKind === overview.report?.dataKind) &&
  (!overview.report?.provenance?.dataKind || overview.report.provenance.dataKind === overview.report.dataKind) &&
  (overview.report?.dataKind === 'real' || (overview.report?.dataKind === 'synthetic' &&
    cap?.dataKind === 'synthetic' && Array.isArray(cap.allowedActions) && cap.allowedActions.includes('view_synthetic')));
const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);
const REASONS: Record<string, string> = {
  no_company_real_model_released: '真实模型未发布',
  ring_quality_or_coverage_insufficient: '有效数据窗口、质量或佩戴覆盖不足',
  trained_sensor_input_missing: '缺少模型所需指标',
  outside_training_feature_range: '超出模型适用范围',
  recent_context_change_requires_review: '近期身体状况或用药变化需复核',
  compatible_model_not_available: '暂无匹配模型'
};
export const metabolicCards = (report: MetabolicReport | null, cap: MetabolicCapabilities | null) => METABOLIC_TARGETS.map(def => {
  const matches = Array.isArray(report?.targets) ? report.targets.filter(item => item?.key === def.key) : [];
  // Duplicate targets are ambiguous; never arbitrarily select a value.
  const target = matches.length === 1 ? matches[0] : undefined;
  const measurement = target?.lastMeasurement;
  const estimate = target?.estimate;
  const readable = canReadMetabolic(cap);
  const simulated = readable && report?.dataKind === 'synthetic' && cap?.dataKind === 'synthetic' &&
    Array.isArray(cap.allowedActions) && cap.allowedActions.includes('view_synthetic') && estimate?.status === 'simulated' && estimate.displayable === true &&
    (!report.provenance?.dataKind || report.provenance.dataKind === 'synthetic');
  let estimateText = '暂不可用';
  if (estimate?.status === 'model_not_ready') estimateText = '模型尚未开放，暂无估算';
  if (estimate?.status === 'insufficient_data') estimateText = '当前数据不足，暂不可估算';
  if (estimate?.status === 'research_estimate_unvalidated') estimateText = '研究方法尚未验证，暂不提供个人估算数值';
  if (estimate?.status === 'simulated') estimateText = '模拟结果不可用于当前账号';
  if (simulated && finite(estimate?.value) && estimate?.unit === def.unit) estimateText = `${estimate.value} ${estimate.unit}（模拟估算）`;
  return {
    ...def,
    measurementText: readable && finite(measurement?.value) && measurement?.unit
      ? `${measurement.qualifier || ''}${measurement.value} ${measurement.unit}` : '暂无实测记录',
    sampledAt: readable ? measurement?.sampledAt || '' : '',
    matrix: readable ? measurement?.matrix || '' : '',
    method: readable ? measurement?.method || '' : '',
    ldlMethod: readable ? measurement?.ldlMethod || '' : '',
    fastingText: readable && typeof measurement?.fasting === 'boolean' ? (measurement.fasting ? '空腹' : '非空腹') : '',
    qcText: readable && measurement ? measurement.qcPass === false ? '质控未通过，不作健康评价' : measurement.qcPass === true ? '质控通过' : '未提供质控信息' : '',
    estimateText: readable ? estimateText : '授权后查看状态',
    reasons: readable && Array.isArray(estimate?.reasonCodes) ? estimate.reasonCodes.map(code => REASONS[code] || '当前条件暂不满足，请联系服务支持核查') : []
  };
});
