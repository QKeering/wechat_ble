/** A resolved HTTP promise alone does not prove a waveform was assessed. */
export const PPG_ASSESS_PATH = '/app/h5/xiaoqing/bioage/ppg-assess';

export function validatePpgAssessmentResponse(response: unknown) {
  const envelope = response as any;
  const result = envelope?.data ?? envelope;
  if (envelope?.code != null && envelope.code !== 200) {
    throw new Error(envelope.msg || '评估服务返回失败，请稍后重试。');
  }
  if (!result || typeof result !== 'object' || Array.isArray(result)
      || typeof result.requestId !== 'string' || !result.requestId.trim()
      || !['report_ready', 'review_required'].includes(result.state)
      || typeof result.report?.assessmentId !== 'string' || !result.report.assessmentId.trim()
      || result.report.dataKind !== 'real') {
    throw new Error('未收到有效的波形评估回执，无法确认提交成功。请联系支持核对请求地址和后端版本。');
  }
  const report = result.report;
  const age = report.biologicalAge;
  if (result.state === 'report_ready' && (report.safeToDisplay !== true
      || typeof age !== 'number' || !Number.isFinite(age))) {
    throw new Error('年龄结果未通过展示校验，请联系支持核对评估回执。');
  }
  return {
    requestId: result.requestId as string,
    assessmentId: report.assessmentId as string,
    message: result.state === 'report_ready'
      ? (report.displayPolicy ? `本次展示参考年龄为 ${age.toFixed(1)} 岁，已按日历年龄±3岁规则统一展示，非原始算法估计。` : `本次生物年龄研究估计为 ${age.toFixed(1)} 岁。设备及目标人群未经验证。`)
      : (typeof result.message === 'string' && result.message.trim()
        ? result.message
        : `评估已返回，当前未生成年龄数值（状态：${report.ppgStatus || '未提供'}）。`),
  };
}
