export function nextPlanRecordDate(scheduledAt:unknown,now=new Date()):string|null{
 if(typeof scheduledAt!=='string'||!/(?:Z|[+-]\d{2}:\d{2})$/.test(scheduledAt))return null;
 const date=new Date(scheduledAt);if(!Number.isFinite(date.getTime())||!Number.isFinite(now.getTime()))return null;
 date.setDate(date.getDate()+1);
 const day=(d:Date)=>`${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
 const value=day(date);return value<=day(now)?value:null;
}
