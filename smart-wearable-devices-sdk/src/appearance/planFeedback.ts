import { t } from '@/i18n';

export function matchesPlanFeedback(value:any,request:Record<string,unknown>):boolean{
 return !!value&&value.kind==='feedback'&&value.planId===request.id&&value.planVersion===request.version&&value.execution===request.execution&&value.feeling===request.feeling&&typeof value.recordedAt==='string'&&Number.isFinite(Date.parse(value.recordedAt));
}
export const planExecutionLabel=(value:unknown)=>value==='done'?t('做了'):value==='not_done'?t('暂时没做'):value==='skip'?t('暂不反馈'):value==='skipped'?t('跳过这次'):t('执行状态待核对');

export function matchesCancelledPlan(value:any,request:Record<string,unknown>):boolean{
 return !!value&&value.id===request.id&&typeof request.version==='number'&&value.version===request.version+1&&value.state==='cancelled'&&value.title===request.title&&value.durationMinutes===request.durationMinutes&&typeof value.scheduledAt==='string'&&typeof request.scheduledAt==='string'&&Number.isFinite(Date.parse(value.scheduledAt))&&Date.parse(value.scheduledAt)===Date.parse(request.scheduledAt)&&typeof value.updatedAt==='string'&&/(?:Z|[+-]\d{2}:\d{2})$/.test(value.updatedAt)&&Number.isFinite(Date.parse(value.updatedAt));
}
