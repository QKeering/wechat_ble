import { t } from "@/i18n";
export type ReportFilter={project:string;from:string;to:string};
export function reportDate(record:any){
 const raw=String(record?.declared?.sampledAt||''),zone=String(record?.declared?.timezone||'');
 const parts=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/.exec(raw);
 if(!parts)return '';
 const day=new Date(Date.UTC(Number(parts[1]),Number(parts[2])-1,Number(parts[3])));
 if(day.toISOString().slice(0,10)!==raw.slice(0,10)||Number(parts[4])>23||Number(parts[5])>59||Number(parts[6]||0)>59)return '';
 const offset=/^([+-])(\d{2}):(\d{2})$/.exec(zone);
 if(zone!=='UTC'&&(!offset||Number(offset[2])>14||Number(offset[3])>59||(Number(offset[2])===14&&Number(offset[3])!==0)))return '';
 const at=new Date(raw);if(!Number.isFinite(at.getTime()))return '';
 const minutes=offset?(offset[1]==='-'?-1:1)*(Number(offset[2])*60+Number(offset[3])):0;
 return new Date(at.getTime()+minutes*60000).toISOString().slice(0,10);
}
export function reportHistory(items:any[],filter:ReportFilter){
 if(filter.from&&filter.to&&filter.from>filter.to)return {error:t('起始日期不能晚于结束日期'),items:[],unknownDates:0};
 const project=items.filter(r=>!filter.project||r.declared?.projectName===filter.project);
 return {error:'',unknownDates:project.filter(r=>!reportDate(r)).length,items:project.filter(r=>{const date=reportDate(r);return (!filter.from&&!filter.to)||!!date&&(!filter.from||date>=filter.from)&&(!filter.to||date<=filter.to);}).sort((a,b)=>reportDate(b).localeCompare(reportDate(a)))};
}
