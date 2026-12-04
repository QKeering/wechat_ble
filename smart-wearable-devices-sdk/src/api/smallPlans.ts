import { useUserStore } from '@/stores/user';
export type SmallPlan = { id:string; version:number; title:string; scheduledAt:string; durationMinutes:number; state:'active'|'stopped'|'cancelled'; updatedAt:string; executionStatus?:'done'|'not_done'|'skip'|'skipped'|null };
export async function planRequest(path = '', data?: Record<string,unknown>): Promise<any> {
 const token=useUserStore().token;
 if(!token)throw new Error('请先登录');
 const base=String((import.meta as any).env?.VITE_API_BASE || '').replace(/\/$/,'');
 return new Promise((resolve,reject)=>uni.request({url:base+'/app/small-plans'+path,method:data?'POST':'GET',data,timeout:30000,header:{Authorization:token,token},success:r=>{const body=r.data as any;if(r.statusCode===200 && body?.code===200)resolve(body.data);else reject(Object.assign(new Error(typeof body?.detail==='string'?body.detail:body?.msg||'计划暂时无法保存，请重试'),{status:r.statusCode}));},fail:()=>reject(new Error('网络未确认，请继续本次保存'))}));
}
