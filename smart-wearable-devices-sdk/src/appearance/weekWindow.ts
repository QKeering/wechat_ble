export function weekWindowMatches(value:any,end:string):boolean{
 if(!/^\d{4}-\d{2}-\d{2}$/.test(end)||Number(end.slice(0,4))<1)return false;
 const day=new Date(`${end}T12:00:00Z`);
 if(!Number.isFinite(day.getTime())||day.toISOString().slice(0,10)!==end)return false;
 day.setUTCDate(day.getUTCDate()-6);
 return value?.windowEnd===end&&value?.windowStart===day.toISOString().slice(0,10)&&value?.timezone==='Asia/Shanghai';
}

export function knownWeekSleep(sleep:any,start:string,end:string):boolean{
 if(!sleep||!Array.isArray(sleep.items)||sleep.items.length!==7||sleep.quality!=='not_provided'||sleep.validNights!==null)return false;
 const days=new Set<string>(),values:number[]=[];let missing=0,failed=0;
 for(const row of sleep.items){
  if(!row||typeof row.date!=='string'||row.date<start||row.date>end||days.has(row.date)||!/^\d{4}-\d{2}-\d{2}$/.test(row.date))return false;
  const day=new Date(row.date+'T12:00:00Z');if(!Number.isFinite(day.getTime())||day.toISOString().slice(0,10)!==row.date)return false;days.add(row.date);
  if(row.state==='unavailable'){if(row.minutes!==null)return false;failed++;}
  else{if(row.source!=='account_daily_summary'||row.quality!=='not_provided')return false;
   if(row.state==='reported_duration'){if(typeof row.minutes!=='number'||!Number.isFinite(row.minutes)||row.minutes<=0||row.minutes>960)return false;values.push(row.minutes);}
   else if(row.state==='missing_or_out_of_range'&&row.minutes===null)missing++;else return false;
  }
 }
 const average=values.length?values.reduce((a,b)=>a+b,0)/values.length:null;
 return sleep.reportedNights===values.length&&sleep.missingNights===missing&&sleep.failedNights===failed&&(average===null?sleep.averageMinutes===null:typeof sleep.averageMinutes==='number'&&Math.abs(sleep.averageMinutes-average)<1e-7);
}
