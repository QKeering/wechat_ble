import { t } from "@/i18n";
import {validDiaryDate} from '@/appearance/diaryDate';
export const DIARY_FEELINGS=['睡得很好','还可以','起床仍有些累','说不清'] as const;
import {useUserStore} from '@/stores/user';
export type DiaryRecord={date:string;feeling:string;note:string;version:number;updatedAt:string};
function knownDiaryRecord(row:any){
 if(!row)return false;
 const {date,feeling,note,version,updatedAt,source,aiUse,externalSharing}=row;
 return validDiaryDate(date,new Date(Date.now()+28800000).toISOString().slice(0,10))&&typeof feeling==='string'&&!!feeling.trim()&&feeling.length<=40&&typeof note==='string'&&note.length<=1000&&Number.isInteger(version)&&version>0&&typeof updatedAt==='string'&&/(?:Z|[+-]\d{2}:\d{2})$/.test(updatedAt)&&Number.isFinite(Date.parse(updatedAt))&&source==='user_self_report'&&aiUse===false&&externalSharing===false;
}
export async function diaryRequest(data?:{date:string;feeling:string;note:string;version:number}):Promise<any>{
 const store=useUserStore(),token=store.token,owner=store.userInfo?.id;
 if(!token||owner==null)throw Error(t('请先登录'));
 const base=String((import.meta as any).env?.VITE_API_BASE||'').replace(/\/$/,'');
 return new Promise((resolve,reject)=>uni.request({url:base+'/app/body-diary',method:data?'POST':'GET',data,timeout:30000,header:{Authorization:token,token},success:r=>{
  if(store.token!==token||store.userInfo?.id!==owner){reject(Error(t('账号已切换，请重新读取')));return;}
  const body=r.data as any;
  if(r.statusCode===200&&body?.code===200){
   const value=body.data;
   const valid=data?knownDiaryRecord(value)&&value.date===data.date&&value.feeling===data.feeling&&value.note===data.note.trim()&&value.version===data.version+1:Array.isArray(value?.items)&&value.items.every(knownDiaryRecord)&&new Set(value.items.map((row:any)=>row.date)).size===value.items.length;
   if(valid)resolve(value);else reject(Error(t('日记未完整确认，输入保留，请重试')));
  }
  else reject(Object.assign(Error(typeof body?.detail==='string'?body.detail:body?.msg||t('日记暂时不可用，请重试')),{status:r.statusCode}));
 },fail:()=>reject(Error(t('保存或读取结果未确认，请重试')))}));
}
