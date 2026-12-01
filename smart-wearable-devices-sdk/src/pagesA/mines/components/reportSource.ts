export function sourceValue(value:unknown){return value==null||value===''?'未提供':typeof value==='string'||typeof value==='number'?String(value):'内容待核对';}
export function sourceValidity(record:any){return record?.withdrawn||record?.validity==='withdrawn'?'已停止使用':record?.validity==='review_required'?'来源与有效性待核验':'有效性尚未确认';}
export function sourceTime(record:any){
 const raw=record?.declared?.sampledAt,zone=record?.declared?.timezone;
 if(typeof raw!=='string'||typeof zone!=='string')return '时间与时区待核对';
 const parts=/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/.exec(raw);
 if(!parts)return '时间与时区待核对';
 const day=new Date(Date.UTC(Number(parts[1]),Number(parts[2])-1,Number(parts[3])));
 if(day.toISOString().slice(0,10)!==raw.slice(0,10)||Number(parts[4])>23||Number(parts[5])>59||Number(parts[6]||0)>59)return '时间与时区待核对';
 const offset=/^([+-])(\d{2}):(\d{2})$/.exec(zone),at=Date.parse(raw);
 if(!Number.isFinite(at)||(zone!=='UTC'&&(!offset||Number(offset[2])>14||Number(offset[3])>59||(Number(offset[2])===14&&Number(offset[3])!==0))))return '时间与时区待核对';
 const minutes=offset?(offset[1]==='+'?1:-1)*(Number(offset[2])*60+Number(offset[3])):0;
 const shifted=new Date(at+minutes*60000);if(!Number.isFinite(shifted.getTime()))return '时间与时区待核对';
 return shifted.toISOString().slice(0,19).replace('T',' ')+`（${zone==='UTC'?'UTC':'UTC'+zone}）`;
}
