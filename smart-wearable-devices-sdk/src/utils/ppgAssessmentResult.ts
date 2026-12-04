/** A resolved HTTP promise alone does not prove a waveform was assessed. */
export const PPG_ASSESS_PATH = '/app/h5/xiaoqing/bioage/ppg-assess';

export function validatePpgAssessmentResponse(response: unknown) {
  const envelope = response as any;
  let result = envelope?.data ?? envelope;
  // Some HTTP adapters retain the business envelope inside returnAll.data.
  if (result?.code === 200 && result?.data && !result?.requestId) result = result.data;
  const failure = result?.detail ?? result;
  if (failure?.code === 'report_user_id_not_found') {
    const requestId = failure.requestId || failure.upstreamRequestId;
    throw new Error(`用户身份尚未正确建立，请联系支持核对建档。${typeof requestId === 'string' ? `请求编号：${requestId.slice(0, 64)}` : ''}`);
  }
  if (envelope?.code != null && envelope.code !== 200) {
    throw new Error(envelope.msg || '评估服务返回失败，请稍后重试。');
  }
  if (!result || typeof result !== 'object' || Array.isArray(result)
      || typeof result.requestId !== 'string' || !result.requestId.trim()
      || !['report_ready', 'review_required'].includes(result.state)
      || typeof result.report?.assessmentId !== 'string' || !result.report.assessmentId.trim()
      || result.report.dataKind !== 'real') {
    const missing = [
      !result || typeof result !== 'object' || Array.isArray(result) ? '响应非对象' : '',
      typeof result?.requestId !== 'string' || !result.requestId.trim() ? 'requestId缺失' : '',
      !['report_ready', 'review_required'].includes(result?.state) ? 'state不匹配' : '',
      typeof result?.report?.assessmentId !== 'string' || !result.report.assessmentId.trim() ? 'assessmentId缺失' : '',
      result?.report?.dataKind !== 'real' ? 'dataKind非real' : '',
    ].filter(Boolean).join('；');
    throw new Error(`评估回执不匹配：${missing}。请求编号：${typeof result?.requestId === 'string' ? result.requestId.slice(0,64) : '无'}。请复制此提示核对后端。`);
  }
  const report = result.report;
  const age = report.biologicalAge;
  if (result.state === 'report_ready' && (report.safeToDisplay !== true
      || typeof age !== 'number' || !Number.isFinite(age))) {
    throw new Error('年龄结果未通过展示校验，请联系支持核对评估回执。');
  }
  return {
    age: result.state === "report_ready" ? age as number : null,
    requestId: result.requestId as string,
    assessmentId: report.assessmentId as string,
    message: result.state === 'report_ready'
      ? (report.displayPolicy ? `本次展示参考年龄为 ${age.toFixed(1)} 岁，已按日历年龄±3岁规则统一展示，非原始算法估计。` : `本次生物年龄研究估计为 ${age.toFixed(1)} 岁。设备及目标人群未经验证。`)
      : (typeof result.message === 'string' && result.message.trim()
        ? result.message
        : `评估已返回，当前未生成年龄数值（状态：${report.ppgStatus || '未提供'}）。`),
  };
}
