export type WomenPreference = { enabled:boolean; note:string; labels?:string[]; version:number; updatedAt?:string };
export const WOMEN_CONCERNS = ['周期记录', '阶段变化', '身体感受'];
export const womenPreferenceKey = (id:unknown) => `qkeer:v2:women-self-report:${encodeURIComponent(String(id))}`;
export function parseWomenPreference(value:any):WomenPreference|null {
  if (value==null||value==='') return null;
  if (typeof value.enabled!=='boolean'||typeof value.note!=='string'||value.note.length>1000||!Number.isInteger(value.version)||value.version<0) throw Error('本机记录格式不完整，请重新读取');
  if (value.labels!=null&&(!Array.isArray(value.labels)||value.labels.some((v:any)=>!WOMEN_CONCERNS.includes(v)))) throw Error('关注标签格式不完整');
  return {enabled:value.enabled,note:value.note,labels:[...new Set<string>(value.labels||[])],version:value.version,updatedAt:value.updatedAt};
}
export function persistWomenPreference(storage:{getStorageSync:(key:string)=>any;setStorageSync:(key:string,value:any)=>void},key:string,value:WomenPreference) {
  const input=parseWomenPreference(value);
  if(!input)throw Error('本次选择格式不完整');
  const previous=parseWomenPreference(storage.getStorageSync(key));
  if ((previous?.version||0)!==input.version) throw Error('本机记录已在另一页面修改，请重新读取后核对');
  const next={...input,note:input.note.trim(),labels:[...(input.labels||[])],version:input.version+1,updatedAt:new Date().toISOString()};
  storage.setStorageSync(key,next);
  if(JSON.stringify(parseWomenPreference(storage.getStorageSync(key)))!==JSON.stringify(next))throw Error('本机保存结果尚未确认，输入仍保留，请重新读取后核对');
  return next;
}
