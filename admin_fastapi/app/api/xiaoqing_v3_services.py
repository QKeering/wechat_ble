"""Explicit service handoff drafts and platform receipts; no invented acceptance."""
import json
from datetime import datetime,timezone
from hashlib import sha256
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.responses import success
from app.api.xiaoqing_v3 import identity,objects,load,put,scope_get,stamp,ScopeBody,snapshot
router=APIRouter(prefix="/h5/xiaoqing/v3",tags=["xiaoqing-v3-services"])
def available_recipients(db):
 rows=db.execute(select(objects).where(objects.c.kind=="recipient")).mappings().all()
 return [json.loads(r["body"]) for r in rows if all(json.loads(r["body"]).get(k) is True for k in ["verified","enabled","serviceActive"])]
def recipient(db,key):
 found=next((r for r in available_recipients(db) if r["id"]==key),None)
 if not found:raise HTTPException(409,"没有可用的已核验服务对象，请保留草稿")
 return {k:found.get(k) for k in ["id","version","name","qualificationLabel"]}
@router.get("/service-recipients")
def recipients(owner=Depends(identity),db:Session=Depends(get_db)):
 return success({"items":[{k:r.get(k) for k in ["id","version","name","qualificationLabel"]} for r in available_recipients(db)],"state":"ready" if available_recipients(db) else "not_configured"})
class DraftBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 operationKey:str=Field(pattern=r"^[a-zA-Z0-9_-]{8,40}$")
 topicId:str=Field(pattern=r"^[0-9a-f]{32}$")
 question:str=Field(min_length=1,max_length=2000)
 recipientId:str|None=Field(default=None,max_length=40)
 scopeVersion:int|None=Field(default=None,ge=1)
 recordIds:list[str]=Field(default_factory=list,max_length=20)
 purpose:str=Field(default="就本次问题寻求专业说明",min_length=1,max_length=500)
def current_scope(db,owner,topic_id,version):
 scope=scope_get(topic_id,owner,db)["data"]
 if scope.get("revoked") or scope["version"]!=version or datetime.fromisoformat(scope["expiresAt"])<=datetime.now(timezone.utc):raise HTTPException(409,"资料范围已变化或到期，请重新核对")
 if snapshot(db,owner,ScopeBody(**scope["selection"]))!=scope["records"]:raise HTTPException(409,"源资料已更新，请重新核对")
 return scope
@router.get("/service-requests")
def listing(owner=Depends(identity),db:Session=Depends(get_db)):
 rows=db.execute(select(objects).where(objects.c.owner==owner,objects.c.kind=="service_request")).mappings().all()
 return success({"items":sorted([json.loads(r["body"]) for r in rows],key=lambda r:r["updatedAt"],reverse=True)[:100]})
@router.post("/service-requests/drafts")
def draft(body:DraftBody,owner=Depends(identity),db:Session=Depends(get_db)):
 topic=load(db,owner,body.topicId,"topic");payload=body.model_dump(mode="json")
 if not body.question.strip() or not body.purpose.strip():raise HTTPException(422,"请填写问题和用途")
 key=sha256((owner+":"+body.operationKey).encode()).hexdigest()[:32]
 existing=db.execute(select(objects).where(objects.c.id==key,objects.c.owner==owner,objects.c.kind=="service_request")).mappings().first()
 if existing:
  saved=json.loads(existing["body"])
  if saved["draftInput"]!=payload:raise HTTPException(409,"同一草稿请求内容已变化")
  return success(saved)
 records=[]
 if body.recordIds:
  scope=current_scope(db,owner,body.topicId,body.scopeVersion)
  selected={r["recordId"]:r for r in scope["records"]}
  if any(key not in selected for key in body.recordIds):raise HTTPException(422,"附件不属于本次资料范围")
  records=[selected[key] for key in dict.fromkeys(body.recordIds)]
 receiver=recipient(db,body.recipientId) if body.recipientId else None
 return success(put(db,owner,key,"service_request",0,{"topicId":body.topicId,"topicTitle":topic["title"],"draftInput":payload,"question":body.question.strip(),"purpose":body.purpose.strip(),"attachments":records,"recipient":receiver,"state":"draft","consentReceipt":None,"submittedAt":None,"acceptance":None,"appointment":None,"completion":None,"createdAt":stamp()}))
class ConfirmBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 version:int=Field(ge=1)
 operationKey:str=Field(pattern=r"^[a-zA-Z0-9_-]{8,40}$")
 confirmed:bool
@router.post("/service-requests/{request_id}/submit")
def submit(request_id:str,body:ConfirmBody,owner=Depends(identity),db:Session=Depends(get_db)):
 record=load(db,owner,request_id,"service_request")
 if not body.confirmed:raise HTTPException(422,"请明确确认对象、问题、附件与用途")
 if record.get("submitOperationKey")==body.operationKey and record["state"]=="submitted":
  if record.get("submitInput")!=body.model_dump():raise HTTPException(409,"同一提交请求内容已变化")
  return success(record)
 if record["state"]!="draft" or record["version"]!=body.version:raise HTTPException(409,"交接状态已变化，请重新读取")
 if not record.get("recipient"):raise HTTPException(409,"尚无已核验服务对象，本次仍为未提交草稿")
 if recipient(db,record["recipient"]["id"])!=record["recipient"]:raise HTTPException(409,"服务对象资料已变化，请重新预览")
 if record["attachments"]:
  scope=current_scope(db,owner,record["topicId"],record["draftInput"]["scopeVersion"])
  current={r["recordId"]:r for r in scope["records"]}
  if any(current.get(r["recordId"])!=r for r in record["attachments"]):raise HTTPException(409,"附件版本已变化，请重新核对")
 return success(put(db,owner,request_id,"service_request",body.version,{**record,"state":"submitted","submittedAt":stamp(),"submitOperationKey":body.operationKey,"submitInput":body.model_dump(),"consentReceipt":{"purpose":record["purpose"],"recipient":record["recipient"],"attachmentVersions":[{"recordId":r["recordId"],"version":r["version"]} for r in record["attachments"]],"confirmedAt":stamp()},"deliveryChannel":"platform_service_inbox","statusNote":"平台已记录提交，尚无合作方受理、预约或完成回执。"}))
class VersionBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 version:int=Field(ge=1)
@router.post("/service-requests/{request_id}/withdraw")
def withdraw(request_id:str,body:VersionBody,owner=Depends(identity),db:Session=Depends(get_db)):
 record=load(db,owner,request_id,"service_request")
 if record["state"] in ["withdrawn","cancelled"]:return success(record)
 state="cancelled" if record["state"]=="draft" else "withdrawn"
 return success(put(db,owner,request_id,"service_request",body.version,{**record,"state":state,"withdrawnAt":stamp(),"statusNote":"已停止后续共享；已提交或依法保留的既有资料不承诺删除全部外部副本。"}))
