import { t } from "@/i18n";

export function durationParts(value:unknown){if(typeof value!=="number"||!Number.isFinite(value)||value<0||value>1440)return null;const minutes=Math.round(value);return {hours:Math.floor(minutes/60),minutes:minutes%60};}
export function duration(value:unknown){const parts=durationParts(value);return parts?t("{hours}小时{minutes}分",{hours:parts.hours,minutes:parts.minutes}):t("暂无可计算时长");}
export function count(value:unknown){return typeof value==="number"&&Number.isInteger(value)&&value>=0?String(value):t("待核对");}
export function execution(value:unknown){return value==="done"?t("做了"):value==="not_done"?t("暂时没做"):value==="skip"?t("暂不反馈"):value==="skipped"?t("跳过这次"):t("执行状态待核对");}
export function rows(value:unknown):Record<string,any>[]{return Array.isArray(value)?value.filter(item=>item&&typeof item==="object"&&!Array.isArray(item)):[];}

export function weeklyDetails(value:any,kind:'feedback'|'diary'):Record<string,any>[]|null{
 const start=value?.windowStart,end=value?.windowEnd;
 if(typeof start!=='string'||typeof end!=='string')return null;
 const list=kind==='feedback'?value?.items:value?.diary?.items;
 if(!Array.isArray(list))return null;
 for(const row of list){
  if(!row||typeof row!=='object'||Array.isArray(row)||typeof row.feeling!=='string')return null;
  let day:string;
  if(kind==='feedback'){
   if(typeof row.planId!=='string'||!/^[0-9a-f]{32}$/.test(row.planId)||!Number.isInteger(row.planVersion)||row.planVersion<=0||!['done','not_done','skip','skipped'].includes(row.execution)||typeof row.recordedAt!=='string'||!/(?:Z|[+-]\d{2}:\d{2})$/.test(row.recordedAt))return null;
   const time=Date.parse(row.recordedAt);if(!Number.isFinite(time))return null;
   day=new Date(time+8*3600000).toISOString().slice(0,10);
  }else{
   if(typeof row.date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(row.date)||typeof row.note!=='string')return null;
   const time=Date.parse(row.date+'T12:00:00Z');if(!Number.isFinite(time)||new Date(time).toISOString().slice(0,10)!==row.date)return null;day=row.date;
  }
  if(day<start||day>end)return null;
 }
 return list;
}

export function knownFeedbackCounts(value:any):boolean{
 if(value?.source!=='user_reported_feedback'||value.timezone!=='Asia/Shanghai'||typeof value.truncated!=='boolean'||!Number.isSafeInteger(value.total)||value.total<0)return false;
 const counts=['done','not_done','skipped','skip'].map(key=>value.counts?.[key]);
 return counts.every(n=>Number.isSafeInteger(n)&&n>=0)&&counts.reduce((sum,n)=>sum+n,0)===value.total;
}
