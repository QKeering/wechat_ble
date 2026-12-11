import { t } from '@/i18n';

export function validFamilyRows(value:any,kind:'members'|'guardians'|'invites') {
  if(!Array.isArray(value))return false;
  const ids=new Set<string>();
  const record=(row:any)=>row&&typeof row==='object'&&!Array.isArray(row);
  const id=(value:any)=>(typeof value==='number'&&Number.isSafeInteger(value)&&value>0)||(typeof value==='string'&&/^[1-9]\d*$/.test(value)&&Number.isSafeInteger(Number(value)));
  return value.every(row=>{
    if(!record(row))return false;
    const identity=kind==='guardians'?(id(row.memberId)&&id(row.guardianUserId)?`${Number(row.memberId)}:${Number(row.guardianUserId)}`:''):(id(row.id)?String(Number(row.id)):'');
    if(!identity||ids.has(identity))return false;
    ids.add(identity);
    if(row.relationId!=null&&!id(row.relationId))return false;
    if(row.permissions!=null&&(!record(row.permissions)||Object.values(row.permissions).some(flag=>typeof flag!=='boolean')))return false;
    if(kind!=='invites')return row.status==null||typeof row.status==='string';
    if(!((typeof row.status==='number'&&Number.isInteger(row.status))||(typeof row.status==='string'&&!!row.status.trim())))return false;
    if(row.direction!=null&&!['sent','received'].includes(row.direction))return false;
    for(const key of ['isReceived','isSent'])if(row[key]!=null&&typeof row[key]!=='boolean')return false;
    if(row.isReceived===true&&(row.direction==='sent'||row.isSent===true))return false;
    if(row.isSent===true&&row.direction==='received')return false;
    if(row.direction==='received'&&row.isReceived===false)return false;
    if(row.direction==='sent'&&row.isSent===false)return false;
    return true;
  });
}
export function guardianSharingState(row:any):string {
  const relation=row?.relationStatus;
  if(row?.status==='cancelled'||row?.status==='rejected'||relation===3||relation===4)return t('关系已结束');
  if(row?.status==='paused'||relation===2)return t('共享已暂停');
  if(row?.status==='pending'||relation===0)return t('关系待确认，尚未建立共享');
  if(row?.status==='active'&&relation===1)return t('关系已生效');
  return t('关系状态待核对');
}
