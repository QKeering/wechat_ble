import { t } from "@/i18n";
import {useUserStore} from '@/stores/user';
export type WomenDate={date:string;source:'existing_cycle_profile'|'user_confirmed_date';confirmedAt:string|null};
export async function womenHistoryRequest(day?:string, change?:{original:string;expectedConfirmedAt:string;remove?:boolean}):Promise<any>{
 const store=useUserStore(),token=store.token,owner=store.userInfo?.id;
 if(!token||owner==null)throw Error(t('登录后查看自己的周期记录'));
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 return new Promise((resolve,reject)=>uni.request({url:base+'/app/women-history'+(change?'/'+encodeURIComponent(change.original):''),method:change?(change.remove?'DELETE':'PUT'):day?'POST':'GET',data:change?{...(change.remove?{}:{date:day}),expectedConfirmedAt:change.expectedConfirmedAt}:day?{date:day}:undefined,timeout:30000,header:{Authorization:token,token},success:r=>{
  if(store.token!==token||store.userInfo?.id!==owner){reject(Error(t('账号已切换，请重新读取')));return;}
  const body=r.data as any;
  if(r.statusCode===200&&body?.code===200){
   const value=body.data;
   const confirmed=typeof value?.confirmedAt==='string'&&/(?:Z|[+-]\d{2}:\d{2})$/.test(value.confirmedAt)&&Number.isFinite(Date.parse(value.confirmedAt));
   if(change?.remove?value?.deleted!==true:day&&(value?.date!==day||value?.source!=='user_confirmed_date'||!confirmed))reject(Error(t('周期记录回执未确认')));
   else resolve(value);
  }
  else reject(Error(typeof body?.detail==='string'?body.detail:body?.msg||t('周期记录暂时不可用，请重试')));
 },fail:()=>reject(Error(t('结果未确认，请重新读取或重试本次保存')))}));
}
