function number(...values:unknown[]):number|null{
 for(const value of values){
  if(typeof value!=='number'&&(typeof value!=='string'||!value.trim()))continue;
  const parsed=Number(value);if(Number.isFinite(parsed)&&parsed>=0)return parsed;
 }
 return null;
}
import { t } from '@/i18n';

export function elderBatteryText(device:any){
 const value=number(device?.battery,device?.electricity,device?.power);
 return value===null||value>100?t('电量尚未确认'):`${t('电量 {battery}%', { battery: Math.round(value) })}${value<=20?t('，请及时充电'):''}`;
}
export function elderSyncText(device:any){
 const value=device?.lastSyncTime;
 return typeof value==='string'&&value.trim()&&Number.isFinite(Date.parse(value))?t('最近记录的同步时间：{time}', { time: value.replace('T',' ').slice(0,16) }):t('最近完整同步时间尚未确认');
}
export function elderBoundSnapshot(bound:any,local:any,metrics:any,fresh:boolean){
 if(!bound||typeof bound!=='object'||Array.isArray(bound))return null;
 const mac=(device:any)=>{
  for(const value of [device?.mac,device?.deviceMac,device?.device_mac,device?.advertis?.macInfo,device?.uniMacId]){
   if(typeof value!=='string')continue;const text=value.trim().replace(/[:-]/g,'');if(/^[0-9a-f]{12}$/i.test(text))return text.toLowerCase();
  }
  return '';
 };
 const identity=mac(bound),same=fresh&&!!identity&&identity===mac(local);
 const battery=same?number(metrics?.battery):null;
 return {...bound,...(battery!==null&&battery<=100?{battery}:{})};
}
export function elderMetricRows(vital:any,sleep:any,motion:any,deviceReady:boolean,bound:boolean,battery:string){
 const heart=number(vital?.heartRate,vital?.heartRateAvg),oxygen=number(vital?.spo2,vital?.spo2Avg),score=number(sleep?.sleepScore),steps=number(motion?.step,motion?.totalSteps);
 const row=(label:string,value:number|null,unit:string,tip:string)=>({label,value:value===null?'--':Math.round(value),unit,status:value===null?t('待核对'):t('已记录'),recorded:value!==null,tip});
 return [
  row(t('心率'),heart!==null&&heart>0?heart:null,t('次/分'),t('设备记录仅供日常查看，不据此判断是否正常。')),
  row(t('血氧'),oxygen!==null&&oxygen>0&&oxygen<=100?oxygen:null,'%',t('缺失不代表偏低；设备记录不替代实测和专业判断。')),
  row(t('睡眠'),score!==null&&score<=100?score:null,t('分'),t('睡眠评分与本人感受分别核对。')),
  row(t('步数'),steps,t('步'),t('当前已记录步数，不代表完整全天。')),
  {label:t('设备'),value:!deviceReady?'--':bound?t('已绑定'):t('未绑定'),unit:'',status:deviceReady?t('绑定记录'):t('待核对'),recorded:false,tip:battery}
 ];
}
