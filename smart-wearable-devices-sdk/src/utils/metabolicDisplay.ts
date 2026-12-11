import { t } from '@/i18n';
import type { MetabolicCapabilities, MetabolicOverview, MetabolicReport } from '@/api/metabolic';

export const METABOLIC_TARGETS = [
  { key: 'interstitial_glucose', label: '组织间液葡萄糖', unit: 'mmol/L' },
  { key: 'total_cholesterol', label: '总胆固醇 TC', unit: 'mmol/L' },
  { key: 'ldl_cholesterol', label: 'LDL胆固醇', unit: 'mmol/L' },
  { key: 'hdl_cholesterol', label: 'HDL胆固醇', unit: 'mmol/L' },
  { key: 'triglycerides', label: '甘油三酯 TG', unit: 'mmol/L' },
  { key: 'uric_acid', label: '血尿酸', unit: 'μmol/L' }
];
export const REFERENCE_TARGETS = [
  { key: 'fasting_plasma_glucose', label: '空腹血浆葡萄糖', unit: 'mmol/L' },
  ...METABOLIC_TARGETS.slice(1),
  { key: 'systolic_bp', label: '收缩压', unit: 'mmHg' },
  { key: 'diastolic_bp', label: '舒张压', unit: 'mmHg' },
  { key: 'ppg_vascular_age', label: 'PPG血管年龄', unit: 'years' }
];
export const isPublicReference = (report: MetabolicReport | null) => report?.resultKind === 'public_reference_ppg' && report.calculationMode === 'public_reference_ppg' && report.clinicalValidation === false && Boolean(report.displayNotice);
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
  pulse_direction_required: '暂缺波形方向信息',
  constant_gain_required: '暂未确认采集增益',
  hardware_confirmation_required: '硬件信息待确认',
  prediction_out_of_range: '本次结果超出模型适用范围',

  engineered_formula_not_lab_trained: '人工设计的演示公式，未使用真实化验标签拟合',
  no_company_real_model_released: '真实模型未发布',
  ring_quality_or_coverage_insufficient: '有效数据窗口、质量或佩戴覆盖不足',
  trained_sensor_input_missing: '缺少模型所需指标',
  outside_training_feature_range: '超出模型适用范围',
  recent_context_change_requires_review: '近期身体状况或用药变化需复核',
  compatible_model_not_available: '暂无匹配模型'
};
export const isFormulaSimulation = (report: MetabolicReport | null) => report?.isSimulated === true &&
  report.resultKind === 'formula_simulation' && report.calculationMode === 'ppg_formula_simulation' &&
  report.clinicalValidation === false && Boolean(report.displayNotice);
export const metabolicCards = (report: MetabolicReport | null, cap: MetabolicCapabilities | null) => (isPublicReference(report) ? REFERENCE_TARGETS : METABOLIC_TARGETS).filter(def => (!report?.assessmentGroup || report.targets?.some(t => t.key === def.key)) && (!isFormulaSimulation(report) || def.key !== 'interstitial_glucose')).map(def => {
  const matches = Array.isArray(report?.targets) ? report.targets.filter(item => item?.key === def.key) : [];
  // Duplicate targets are ambiguous; never arbitrarily select a value.
  const target = matches.length === 1 ? matches[0] : undefined;
  const measurement = target?.lastMeasurement;
  const estimate = target?.estimate;
  const readable = canReadMetabolic(cap);
  const simulated = readable && report?.dataKind === 'synthetic' && cap?.dataKind === 'synthetic' &&
    Array.isArray(cap.allowedActions) && cap.allowedActions.includes('view_synthetic') && estimate?.status === 'simulated' && estimate.displayable === true &&
    (!report.provenance?.dataKind || report.provenance.dataKind === 'synthetic');
  let estimateText = t('暂不可用');
  if (estimate?.status === 'model_not_ready') estimateText = t('模型尚未开放，暂无估算');
  if (estimate?.status === 'insufficient_data') estimateText = t('当前数据不足，暂不可估算');
  if (estimate?.status === 'research_estimate_unvalidated') estimateText = t('研究方法尚未验证，暂不提供个人估算数值');
  if (estimate?.status === 'simulated') estimateText = t('模拟结果不可用于当前账号');
  if (simulated && finite(estimate?.value) && estimate?.unit === def.unit) estimateText = t('{value} {unit}（模拟估算）', { value: estimate.value, unit: estimate.unit });
  if (readable && isFormulaSimulation(report) && estimate?.status === 'simulated' && estimate.valueKind === 'formula_simulation' &&
      estimate.displayLabel === '公式模拟值' && estimate.displayable === true && finite(estimate.value) && estimate.unit === def.unit)
    estimateText = t('{value} {unit}（公式模拟值）', { value: estimate.value, unit: estimate.unit });
  if (readable && isPublicReference(report)) {
    const label = t(['systolic_bp', 'diastolic_bp', 'ppg_vascular_age'].includes(def.key) ? 'PPG研究估计' : '公开人群统计参考');
    const available = def.key === 'ppg_vascular_age'
      ? finite(estimate?.value) && estimate?.diagnostics?.result_available !== false
      : estimate?.displayable === true;
    estimateText = available && finite(estimate?.value) && estimate.unit === def.unit
      ? t('{value} {unit}（{label}）', { value: estimate.value, unit: estimate.unit, label }) : t('本项暂不可估算') + (estimate?.statusLabel ? t('：{status}', { status: estimate.statusLabel }) : '');
  }
  return {
    ...def,
    measurementText: readable && finite(measurement?.value) && measurement?.unit
      ? `${measurement.qualifier || ''}${measurement.value} ${measurement.unit}` : '暂无实测记录',
    sampledAt: readable ? measurement?.sampledAt || '' : '',
    matrix: readable ? measurement?.matrix || '' : '',
    method: readable ? measurement?.method || '' : '',
    ldlMethod: readable ? measurement?.ldlMethod || '' : '',
    fastingText: readable && typeof measurement?.fasting === 'boolean' ? (measurement.fasting ? t('空腹') : t('非空腹')) : '',
    qcText: readable && measurement ? measurement.qcPass === false ? t('质控未通过，不作健康评价') : measurement.qcPass === true ? t('质控通过') : t('未提供质控信息') : '',
    estimateText: readable ? estimateText : t('授权后查看状态'),
    statusLabel: readable ? estimate?.statusLabel || '' : '',
    displayWarning: readable ? estimate?.displayWarning || '' : '',
    reasons: readable && def.key === 'ppg_vascular_age'
      ? (finite(estimate?.value) && estimate?.diagnostics?.result_available !== false
        ? (estimate?.diagnostics?.warnings || []).map(item => item.message || item.code || t('参考提示'))
        : (estimate?.diagnostics?.errors || estimate?.diagnostics?.issues || []).map(item => item.message || item.code || t('暂无结果')))
      : readable && Array.isArray(estimate?.reasonCodes) ? estimate.reasonCodes.map(code => REASONS[code] ? t(REASONS[code]) : t('当前条件暂不满足（{code}）', { code })) : []
  };
});
