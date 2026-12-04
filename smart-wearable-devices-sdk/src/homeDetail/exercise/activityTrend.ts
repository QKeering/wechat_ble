type Sample = {time?: unknown; value?: unknown};
type TrendPoint = [number, number | null];

export function clockMinute(value: unknown): number | null {
  if(typeof value!=='string')return null;
  const match=value.trim().match(/^(?:\d{4}-\d{2}-\d{2}[T ])?(\d{1,2}):(\d{2})(?::\d{2}(?:\.\d+)?)?$/);
  if(!match||Number(match[1])>23||Number(match[2])>59)return null;
  return Number(match[1])*60+Number(match[2]);
}
export const trendClock=(value:number)=>`${String(Math.floor(value/60)).padStart(2,'0')}:${String(Math.floor(value%60)).padStart(2,'0')}`;

// Display a readable trend without inventing early samples or spreading totals.
export function activityTrend(samples: Sample[] = [], mode:'cumulative'|'intensity',intensityScale=100): TrendPoint[] {
  const byTime=new Map<number,number>();
  for(const sample of samples){
    const time=clockMinute(sample?.time),raw=sample?.value;
    if(time===null||(typeof raw!=='number'&&typeof raw!=='string')||String(raw).trim()==='')continue;
    const value=Number(raw);
    if(Number.isFinite(value)&&value>=0&&(mode!=='intensity'||value<=intensityScale))byTime.set(time,value);
  }
  const points=[...byTime].sort((a,b)=>a[0]-b[0]);
  const result:TrendPoint[]=[];
  let group:number[][]=[];
  const flush=()=>{
    if(!group.length)return;
    const last=group[group.length-1];
    const point:TrendPoint=[last[0],mode==='cumulative'?last[1]:group.reduce((sum,p)=>sum+p[1],0)/group.length];
    if(result[result.length-1]?.[0]!==point[0])result.push(point);
    group=[];
  };
  for(let index=0;index<points.length;index++){
    const point=points[index],previous=points[index-1];
    const gap=previous&&point[0]-previous[0]>60;
    const reset=previous&&mode==='cumulative'&&point[1]<previous[1];
    if(gap||reset){flush();result.push([previous[0]+0.01,null]);}
    if(group.length&&Math.floor(group[0][0]/30)!==Math.floor(point[0]/30))flush();
    if(mode==='cumulative'&&index===0)result.push([point[0],point[1]]);
    group.push(point);
  }
  flush();return result;
}

export function applyTrendAxis(option:any):void {
  option.xAxis={type:'value',min:0,max:1440,interval:360,boundaryGap:false,
    axisLabel:{show:true,fontSize:10,color:'#999',formatter:trendClock},
    axisLine:{show:false},axisTick:{show:false},splitLine:{show:false}};
  option.grid={...option.grid,left:'7%',right:'7%',bottom:'12%',containLabel:true};
  option.series[0]={...option.series[0],smooth:0.45,smoothMonotone:'x',smoothConstraint:true,connectNulls:false};
}

export function intervalCalorieTrend(samples:Sample[],basal:number,cutoff=1440):TrendPoint[] {
  const keyed=new Map<number,number>();
  for(const sample of samples){
    const time=clockMinute(sample?.time),raw=sample?.value;
    if(time===null||(typeof raw!=='number'&&typeof raw!=='string')||String(raw).trim()==='')continue;
    const value=Number(raw);
    if(Number.isFinite(value)&&value>=0&&time<=cutoff)keyed.set(time,value);
  }
  const records=[...keyed].sort((a,b)=>a[0]-b[0]);
  if(records.length<2)return [];
  const end=Math.floor(Math.min(cutoff,records[records.length-1][0])/30)*30;
  const buckets=Array.from({length:end/30},()=>({activity:0,coverage:0}));
  for(let i=1;i<records.length;i++){
    const [start,previous]=records[i-1],[finish,value]=records[i];
    const span=finish-start;
    if(span>60||value<previous)continue; // Unknown gap or device counter reset.
    for(let slot=Math.floor(start/30);slot<buckets.length&&slot*30<finish;slot++){
      const overlap=Math.max(0,Math.min(finish,(slot+1)*30)-Math.max(start,slot*30));
      buckets[slot].activity+=(value-previous)*overlap/span;
      buckets[slot].coverage+=overlap;
    }
  }
  // Basal expenditure remains estimated even when activity samples are absent.
  // Retain only observed activity increments; never scale partial coverage up.
  const baseline=Number.isFinite(basal)?Math.max(0,basal)/48:0;
  return buckets.map((bucket,index)=>[index*30+15,baseline>0||bucket.coverage>0
    ?Math.round((baseline+bucket.activity)*100)/100:null]);
}
