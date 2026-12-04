"""V3-owned topics, revisioned input scopes and explicit memory preferences."""
import json
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import MetaData, Table, Column, String, Integer, Text, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.api.app import app_user
from app.db.session import get_db
from app.core.responses import success
from app.services import ai_lab
router=APIRouter(prefix="/h5/xiaoqing/v3",tags=["xiaoqing-v3"])
metadata=MetaData()
objects=Table("xiaoqing_v3_object",metadata,Column("id",String(40),primary_key=True),Column("owner",String(40),nullable=False,index=True),Column("kind",String(20),nullable=False),Column("version",Integer,nullable=False),Column("body",Text,nullable=False))
def stamp():return datetime.now(timezone.utc).isoformat()
def memory_digest(note):return __import__("hashlib").sha256(json.dumps(note,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def identity(user=Depends(app_user),db:Session=Depends(get_db)):
 if ai_lab.get_status(db,int(user["id"])).get("status")!=1:raise HTTPException(403,"小轻尚未开放，请先完成申请审核")
 metadata.create_all(db.get_bind(),checkfirst=True)
 return str(user["id"])

@router.get("/wechat-connection")
def wechat_connection(owner=Depends(identity)):
 from app.core.config import settings
 from app.services.xiaoqing_wechat import connection
 return success(connection(settings.xiaoqing_wechat_corp_id,settings.xiaoqing_wechat_kf_url))
def load(db,owner,key,kind):
 row=db.execute(select(objects).where(objects.c.id==key,objects.c.owner==owner,objects.c.kind==kind)).mappings().first()
 if not row:raise HTTPException(404,"记录不存在")
 return json.loads(row["body"])
def put(db,owner,key,kind,version,body):
 body={**body,"id":key,"version":version+1,"updatedAt":stamp()}
 if version:
  changed=db.execute(objects.update().where(objects.c.id==key,objects.c.owner==owner,objects.c.kind==kind,objects.c.version==version).values(version=version+1,body=json.dumps(body,ensure_ascii=False)))
  if changed.rowcount!=1:db.rollback();raise HTTPException(409,"资料已更新，请重新读取")
 else:
  try:db.execute(objects.insert().values(id=key,owner=owner,kind=kind,version=1,body=json.dumps(body,ensure_ascii=False)))
  except IntegrityError:
   db.rollback();raise HTTPException(409,"资料已存在，请重新读取")
 db.commit();return body
class TopicBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 title:str=Field(min_length=1,max_length=160)
 operationKey:str|None=Field(default=None,pattern=r"^[a-zA-Z0-9_-]{8,40}$")
@router.get("/topics")
def topics(owner=Depends(identity),db:Session=Depends(get_db)):
 rows=db.execute(select(objects).where(objects.c.owner==owner,objects.c.kind=="topic")).mappings().all()
 return success({"items":sorted([json.loads(r["body"]) for r in rows],key=lambda r:r["updatedAt"],reverse=True)[:100]})
@router.post("/topics")
def create_topic(body:TopicBody,owner=Depends(identity),db:Session=Depends(get_db)):
 title=body.title.strip()
 if not title:raise HTTPException(422,"请输入想聊的事")
 if not body.operationKey:return success(put(db,owner,uuid4().hex,"topic",0,{"title":title,"state":"open","createdAt":stamp()}))
 from hashlib import sha256
 key=sha256(f"{owner}:topic:{body.operationKey}".encode()).hexdigest()[:32]
 def existing():
  row=db.execute(select(objects).where(objects.c.id==key,objects.c.owner==owner,objects.c.kind=="topic")).mappings().first()
  if not row:return None
  value=json.loads(row["body"])
  if value.get("title")!=title:raise HTTPException(409,"本次新建请求内容已变化，请核对原话题")
  return value
 previous=existing()
 if previous:return success(previous)
 try:return success(put(db,owner,key,"topic",0,{"title":title,"state":"open","createdAt":stamp()}))
 except HTTPException as exc:
  if exc.status_code!=409:raise
  db.rollback();previous=existing()
  if previous:return success(previous)
  raise

class MemoryBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 version:int=Field(ge=0)
 enabled:bool
 note:str=Field(default="",max_length=1000)
@router.get("/memory")
def memory(owner=Depends(identity),db:Session=Depends(get_db)):
 key="memory-"+owner
 row=db.execute(select(objects).where(objects.c.id==key,objects.c.owner==owner,objects.c.kind=="memory")).mappings().first()
 return success(json.loads(row["body"]) if row else {"version":0,"enabled":False,"note":""})
@router.put("/memory")
def save_memory(body:MemoryBody,owner=Depends(identity),db:Session=Depends(get_db)):
 # Only an explicit user-authored note; never infer memory from conversation.
 return success(put(db,owner,"memory-"+owner,"memory",body.version,{"enabled":body.enabled,"note":body.note.strip() if body.enabled else ""}))
@router.delete("/memory")
def delete_memory(owner=Depends(identity),db:Session=Depends(get_db),expectedVersion:int|None=None):
 if expectedVersion is None:raise HTTPException(428,"请重新读取记忆并确认删除版本")
 if expectedVersion<0:raise HTTPException(422,"记忆版本无效")
 current=memory(owner,db)["data"]
 # Keep only an empty version marker so an old editor cannot recreate an ABA version.
 if current["version"]==expectedVersion+1 and not current["enabled"] and not current["note"]:return success(current)
 if current["version"]==0 and expectedVersion==0:return success(current)
 return success(put(db,owner,"memory-"+owner,"memory",expectedVersion,{"enabled":False,"note":""}))

# Scope revisions freeze only server-owned selected daily summaries.
from datetime import date as Date, timedelta
from hashlib import sha256
from app.api.app import daily_summary
from app.services import ai_growth, ai_xiaoqing_v3 as ai_v3
class ScopeBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 version:int=Field(ge=0)
 date:Date
 sleep:bool=False
 vital:bool=False
 activity:bool=False
 feeling:bool=False
 useMemory:bool=False
 hours:int=Field(default=24,ge=1,le=24)
 reportIds:list[str]=Field(default_factory=list,max_length=10)
class ChatBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 operationKey:str=Field(pattern=r"^[a-zA-Z0-9_-]{8,40}$")
 question:str=Field(min_length=1,max_length=4000)
 scopeVersion:int=Field(ge=1)
def snapshot(db,owner,body):
 reports=[]
 for report_id in dict.fromkeys(body.reportIds):
  report=load(db,owner,report_id,"report")
  if report.get("withdrawn"):raise HTTPException(409,"所选报告已停止使用，请重新核对")
  declared=report["declared"]
  # User-declared values are not verified laboratory evidence. Do not send
  # numeric results to AI as professional facts before source verification.
  reports.append({"recordId":report_id,"type":"report","source":"user_declared_report","date":declared["sampledAt"],"version":str(report["version"]),"values":{k:declared[k] for k in ["projectId","projectName","sampleType","sampledAt","timezone","assessor","method","methodVersion","referenceSource","sourceName"]},"quality":"review_required","limits":"来源尚未核验；不引用填写结果作专业结论"})
 if body.feeling:
  from app.api.body_diary import read_day
  diary=read_day(db,owner,body.date.isoformat())
  if diary:reports.append({"recordId":"diary:"+body.date.isoformat(),"type":"feeling","source":"user_self_report","date":diary["date"],"version":str(diary["version"]),"values":{"feeling":diary["feeling"],"note":diary["note"]},"limits":"用户自述，与设备估计和专业检测分别保留，不推断病因或改善"})
 if not (body.sleep or body.vital or body.activity):return reports
 result=daily_summary(db,int(owner),body.date.isoformat()) or {}
 groups={"sleep":["sleepTotalTime","sleepScore","sleepAwakeCount","sleepAwakeTime"],"vital":["heartRateAvg","hrvAvg","spo2Avg","temperatureAvg"],"activity":["totalSteps","activeTime"]}
 records=reports
 for kind,fields in groups.items():
  if getattr(body,kind):
   values=json.loads(json.dumps({k:result.get(k) for k in fields},default=str))
   records.append({"recordId":body.date.isoformat()+":"+kind,"type":kind,"source":"account_daily_summary","date":body.date.isoformat(),"timezone":"Asia/Shanghai","values":values,"version":sha256(json.dumps(values,sort_keys=True,default=str).encode()).hexdigest()})
 return records
@router.get("/topics/{topic_id}/scope")
def scope_get(topic_id:str,owner=Depends(identity),db:Session=Depends(get_db)):
 load(db,owner,topic_id,"topic")
 row=db.execute(select(objects).where(objects.c.id=="s-"+topic_id,objects.c.owner==owner,objects.c.kind=="scope")).mappings().first()
 return success(json.loads(row["body"]) if row else {"version":0,"records":[],"revoked":True})

@router.put("/topics/{topic_id}/scope")
def scope_put(topic_id:str,body:ScopeBody,owner=Depends(identity),db:Session=Depends(get_db)):
 load(db,owner,topic_id,"topic")
 if body.date>datetime.now(timezone(timedelta(hours=8))).date():raise HTTPException(422,"不能选择未来记录")
 note=memory(owner,db)["data"]
 if body.useMemory and not note.get("enabled"):raise HTTPException(409,"记忆未启用，请重新核对")
 return success(put(db,owner,"s-"+topic_id,"scope",body.version,{"topicId":topic_id,"selection":body.model_dump(mode="json"),"records":snapshot(db,owner,body),"memoryVersion":note["version"] if body.useMemory else None,"memoryDigest":memory_digest(note) if body.useMemory else None,"purpose":"本话题本次解释","expiresAt":(datetime.now(timezone.utc)+timedelta(hours=body.hours)).isoformat(),"revoked":False,"confirmedAt":stamp()}))
@router.delete("/topics/{topic_id}/scope")
def scope_revoke(topic_id:str,owner=Depends(identity),db:Session=Depends(get_db)):
 scope=scope_get(topic_id,owner,db)["data"]
 if scope["version"]==0:return success(scope)
 return success(put(db,owner,"s-"+topic_id,"scope",scope["version"],{**scope,"revoked":True,"records":[],"memoryVersion":None,"revokedAt":stamp()}))
@router.get("/topics/{topic_id}/messages")
def messages(topic_id:str,owner=Depends(identity),db:Session=Depends(get_db)):
 load(db,owner,topic_id,"topic")
 rows=db.execute(select(objects).where(objects.c.owner==owner,objects.c.kind=="message")).mappings().all()
 return success({"items":sorted([json.loads(r["body"]) for r in rows if json.loads(r["body"]).get("topicId")==topic_id],key=lambda r:r["updatedAt"])[-100:]})
@router.post("/topics/{topic_id}/chat")
def topic_chat(topic_id:str,body:ChatBody,owner=Depends(identity),db:Session=Depends(get_db)):
 topic=load(db,owner,topic_id,"topic");scope=scope_get(topic_id,owner,db)["data"]
 if scope.get("revoked") or scope["version"]!=body.scopeVersion:raise HTTPException(409,"本次资料范围已变化，请重新确认")
 if datetime.fromisoformat(scope["expiresAt"])<=datetime.now(timezone.utc):raise HTTPException(409,"本次授权已到期，请重新确认")
 selection=ScopeBody(**scope["selection"])
 if snapshot(db,owner,selection)!=scope["records"]:raise HTTPException(409,"资料版本已变化，请重新确认")
 prefs=memory(owner,db)["data"]
 if selection.useMemory and (not prefs.get("enabled") or prefs["version"]!=scope["memoryVersion"] or memory_digest(prefs)!=scope.get("memoryDigest")):raise HTTPException(409,"记忆设置已变化，请重新确认")
 key=sha256((owner+":"+topic_id+":"+body.operationKey).encode()).hexdigest()[:40]
 existing=db.execute(select(objects).where(objects.c.id==key,objects.c.owner==owner,objects.c.kind=="message")).mappings().first()
 if existing:
  saved=json.loads(existing["body"])
  if saved["question"]!=body.question or saved["scopeVersion"]!=body.scopeVersion:raise HTTPException(409,"重复请求内容不同")
  return success(saved)
 request_key="q-"+key[:38]
 fingerprint=sha256(json.dumps(body.model_dump(),sort_keys=True,ensure_ascii=False).encode()).hexdigest()
 row=db.execute(select(objects).where(objects.c.id==request_key,objects.c.owner==owner,objects.c.kind=="chat_request")).mappings().first()
 request_state=json.loads(row["body"]) if row else None
 if request_state:
  if request_state.get("state")=="cancelled":raise HTTPException(409,"本次回应已停止，请重新发送")
  if request_state.get("fingerprint")!=fingerprint:raise HTTPException(409,"同一请求内容已变化")
  if request_state.get("state")=="processing":raise HTTPException(409,"本次回应仍在处理中，请稍后重试同一请求")
 request_state=put(db,owner,request_key,"chat_request",request_state["version"] if request_state else 0,{"topicId":topic_id,"fingerprint":fingerprint,"state":"processing"})
 def failed():
  changed=db.execute(objects.update().where(objects.c.id==request_key,objects.c.owner==owner,objects.c.version==request_state["version"]).values(version=request_state["version"]+1,body=json.dumps({**request_state,"state":"failed","version":request_state["version"]+1,"updatedAt":stamp()})))
  db.commit()
  return changed.rowcount==1
 context={"evidence":ai_v3.evidence_from_records(scope["records"],body.scopeVersion),"topic":topic["title"],"authorizedRecords":scope["records"],"conversation":[{"question":m["question"],"answer":m["text"]} for m in messages(topic_id,owner,db)["data"]["items"] if m["scopeVersion"]==body.scopeVersion][-6:],"userPreference":prefs["note"] if selection.useMemory else "","limits":"仅解释本次明确授权资料；缺失不推断，不做诊断，不承诺疗效"}
 try:result=ai_v3.chat(body.question,context)
 except ai_growth.GrowthAIError:
  failed();raise HTTPException(503,"本次回应未完成，请重试")
 if result.get("provider")!="qwen" or not result.get("text"):
  failed();raise HTTPException(503,"AI服务暂不可用，未生成替代回复")
 # Re-check revocation and versions after the provider call before retaining output.
 db.rollback()
 db.expire_all()
 try:
  if ai_lab.get_status(db,int(owner)).get("status")!=1:raise HTTPException(403,"小轻资格已变化，本次回应已停止")
  fresh=scope_get(topic_id,owner,db)["data"]
  if fresh.get("revoked") or fresh["version"]!=body.scopeVersion:raise HTTPException(409,"资料范围已变化，本次回应已停止")
  if datetime.fromisoformat(fresh["expiresAt"])<=datetime.now(timezone.utc) or snapshot(db,owner,selection)!=scope["records"]:raise HTTPException(409,"资料已更新或授权到期，本次回应已停止")
  if selection.useMemory and memory_digest(memory(owner,db)["data"])!=scope.get("memoryDigest"):raise HTTPException(409,"记忆设置已变化，本次回应已停止")
 except HTTPException:
  failed();raise
 # Completion and message retention are one transaction. A concurrent cancel
 # increments request version, preventing this compare-and-swap from succeeding.
 completed={**request_state,"state":"completed","version":request_state["version"]+1,"updatedAt":stamp()}
 changed=db.execute(objects.update().where(objects.c.id==request_key,objects.c.owner==owner,objects.c.version==request_state["version"]).values(version=completed["version"],body=json.dumps(completed)))
 if changed.rowcount!=1:db.rollback();raise HTTPException(409,"本次回应已停止，未保存为完整回答")
 answer={"id":key,"version":1,"updatedAt":stamp(),"topicId":topic_id,"question":body.question,"text":result["text"],"scopeVersion":body.scopeVersion,"inputRecordVersions":[{"id":r["recordId"],"version":r["version"]} for r in scope["records"]],"model":result.get("model"),"provider":result.get("provider"),"promptVersion":result.get("promptVersion"),"evidence":context["evidence"],"memoryVersion":scope["memoryVersion"]}
 db.execute(objects.insert().values(id=key,owner=owner,kind="message",version=1,body=json.dumps(answer,ensure_ascii=False)))
 db.commit();return success(answer)

@router.post("/topics/{topic_id}/requests/{operation_key}/cancel")
def cancel_chat(topic_id:str,operation_key:str,owner=Depends(identity),db:Session=Depends(get_db)):
 import re
 if not re.fullmatch(r"[a-zA-Z0-9_-]{8,40}",operation_key):raise HTTPException(422,"请求编号无效")
 load(db,owner,topic_id,"topic")
 key="q-"+sha256((owner+":"+topic_id+":"+operation_key).encode()).hexdigest()[:38]
 row=db.execute(select(objects).where(objects.c.id==key,objects.c.owner==owner,objects.c.kind=="chat_request")).mappings().first()
 state=json.loads(row["body"]) if row else None
 if state and state["state"] in ["completed","cancelled"]:return success({"state":state["state"]})
 result=put(db,owner,key,"chat_request",state["version"] if state else 0,{**(state or {}),"topicId":topic_id,"state":"cancelled"})
 return success({"state":result["state"]})

from fastapi import UploadFile
from starlette.concurrency import run_in_threadpool
from tempfile import TemporaryDirectory
from pathlib import Path
VOICE_TYPES={"audio/webm":".webm","audio/mp4":".m4a","audio/wav":".wav","audio/x-wav":".wav","audio/mpeg":".mp3","audio/ogg":".ogg"}
VOICE_MAX_BYTES=8*1024*1024
@router.post("/voice/transcribe")
async def transcribe(file:UploadFile,owner=Depends(identity),db:Session=Depends(get_db)):
 mime=(file.content_type or "").split(";")[0].strip().lower()
 if mime not in VOICE_TYPES:raise HTTPException(415,"音频格式暂不支持，请改用文字")
 content=await file.read(VOICE_MAX_BYTES+1)
 if not content:raise HTTPException(422,"没有收到录音，请重新录制")
 if len(content)>VOICE_MAX_BYTES:raise HTTPException(413,"录音过大，请分段表达")
 # Private temporary path only; no public upload URL and no durable source audio.
 with TemporaryDirectory(prefix="qkeer-v3-asr-") as folder:
  path=Path(folder)/("recording"+VOICE_TYPES[mime]);path.write_bytes(content)
  try:result=await run_in_threadpool(ai_growth.transcribe_audio_file,path)
  except ai_growth.GrowthAIError:raise HTTPException(503,"转写暂时失败，可重试或改用文字")
 db.rollback()
 if ai_lab.get_status(db,int(owner)).get("status")!=1:raise HTTPException(403,"小轻资格已变化，转写已停止")
 if result.get("status")!="ok" or not str(result.get("text") or "").strip():raise HTTPException(503,"未获得有效转写，可重试或改用文字")
 return success({"text":result["text"],"state":"review_required","source":"user_voice_transcription","provider":result.get("provider"),"model":result.get("model")})

# The V3 plan journey reuses the same account plan ledger as the Mini Program.
from app.api import small_plans
@router.get("/plans")
def plan_listing(owner=Depends(identity),db:Session=Depends(get_db)):
 return small_plans.listing({"id":owner},db)
@router.post("/plans")
def plan_write(body:small_plans.PlanBody,owner=Depends(identity),db:Session=Depends(get_db)):
 return small_plans.save(db,{"id":owner},body)
@router.post("/plans/feedback")
def plan_feedback(body:small_plans.FeedbackBody,owner=Depends(identity),db:Session=Depends(get_db)):
 return small_plans.save(db,{"id":owner},body,True)
@router.get("/plans/reminders")
def plan_reminders(owner=Depends(identity)):
 return success({"state":"not_configured","permission":"not_requested_by_service","sending":"not_started","delivery":"unknown","message":"计划已保存不等于订阅提醒，当前尚未接入提醒发送。"})

def review_sleep_records(db,owner,first):
 from math import isfinite
 from sqlalchemy.exc import SQLAlchemyError
 rows=[];unavailable=False
 for offset in range(7):
  day=(first+timedelta(days=offset)).isoformat()
  if unavailable:rows.append({"date":day,"minutes":None,"state":"unavailable"});continue
  try:raw=daily_summary(db,int(owner),day) or {}
  except SQLAlchemyError:
   db.rollback();unavailable=True;rows.append({"date":day,"minutes":None,"state":"unavailable"});continue
  value=raw.get("sleepTotalTime")
  try:minutes=float(value) if value is not None and not isinstance(value,bool) else None
  except (ValueError,TypeError):minutes=None
  if minutes is None or not isfinite(minutes) or not 0<minutes<=960:minutes=None
  rows.append({"date":day,"minutes":minutes,"state":"reported_duration" if minutes is not None else "missing_or_out_of_range","source":"account_daily_summary","quality":"not_provided"})
 values=[r["minutes"] for r in rows if r["minutes"] is not None]
 return {"items":rows,"reportedNights":len(values),"missingNights":sum(r["state"]=="missing_or_out_of_range" for r in rows),"failedNights":sum(r["state"]=="unavailable" for r in rows),"averageMinutes":sum(values)/len(values) if values else None,"validNights":None,"quality":"not_provided","limits":"来源为账号每日汇总，仅对大于0且不超过16小时的已提供时长求平均。缺失不补零；未提供逐晚质量和有效样本数，暂不用于个人参考或效果判断。"}

@router.get("/plans/review")
def plan_review(owner=Depends(identity),db:Session=Depends(get_db),endDate:Date|None=None):
 small_plans.initialize_small_plan_schema(db)
 zone=timezone(timedelta(hours=8));actual_today=datetime.now(zone).date();today=endDate or actual_today
 if today>actual_today or today<Date.min+timedelta(days=6):raise HTTPException(422,"请选择不晚于今天的有效周结束日期")
 first=today-timedelta(days=6)
 rows=db.execute(select(small_plans.events).where(small_plans.events.c.owner==owner)).mappings().all()
 feedback=[]
 for row in rows:
  record=json.loads(row["result"])
  if record.get("kind")!="feedback":continue
  recorded=datetime.fromisoformat(record["recordedAt"]).astimezone(zone).date()
  if first<=recorded<=today:feedback.append(record)
 feedback.sort(key=lambda r:r["recordedAt"],reverse=True)
 sleep=review_sleep_records(db,owner,first)
 from sqlalchemy.exc import SQLAlchemyError
 try:
  diary_items=body_diary.list_diary({"id":owner},db)["data"]["items"]
  diary_items=[r for r in diary_items if first.isoformat()<=r["date"]<=today.isoformat()]
  diary_state="loaded"
 except SQLAlchemyError:
  db.rollback();diary_items=[];diary_state="unavailable"
 return success({"sleep":sleep,"diary":{"state":diary_state,"items":diary_items,"source":"user_self_report"},"windowStart":first.isoformat(),"windowEnd":today.isoformat(),"timezone":"Asia/Shanghai","counts":{key:sum(r["execution"]==key for r in feedback) for key in ["done","not_done","skip","skipped"]},"total":len(feedback),"items":feedback[:100],"truncated":len(feedback)>100,"source":"user_reported_feedback"})

@router.get("/access")
def access_status(user=Depends(app_user),db:Session=Depends(get_db)):
 status=ai_lab.get_status(db,int(user["id"]))
 value=status.get("status",-1)
 return success({"approved":value==1,"status":value,"label":{-1:"未申请",0:"审核中",1:"已开放",2:"未通过"}.get(value,"暂未确认"),"remark":str(status.get("remark") or "")[:500]})


class ReflectionBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 version:int=Field(ge=0)
 duration:str=Field(default="",max_length=160)
 impact:str=Field(default="",max_length=1000)
 note:str=Field(default="",max_length=2000)

@router.get("/topics/{topic_id}/reflection")
def reflection_get(topic_id:str,owner=Depends(identity),db:Session=Depends(get_db)):
 load(db,owner,topic_id,"topic")
 row=db.execute(select(objects).where(objects.c.id=="r-"+topic_id,objects.c.owner==owner,objects.c.kind=="reflection")).mappings().first()
 return success(json.loads(row["body"]) if row else {"version":0,"duration":"","impact":"","note":""})

@router.put("/topics/{topic_id}/reflection")
def reflection_put(topic_id:str,body:ReflectionBody,owner=Depends(identity),db:Session=Depends(get_db)):
 previous=reflection_get(topic_id,owner,db)["data"]
 values={k:getattr(body,k).strip() for k in ["duration","impact","note"]}
 if not any(values.values()):raise HTTPException(422,"请先留下想记录的内容，或选择暂不记录")
 # A lost acknowledgement may be retried without duplicating a revision.
 if previous["version"]==body.version+1 and all(previous.get(k)==v for k,v in values.items()):return success(previous)
 if previous["version"]!=body.version:raise HTTPException(409,"这份记录已更新，请重新读取后修改")
 return success(put(db,owner,"r-"+topic_id,"reflection",body.version,{**values,"topicId":topic_id,"source":"user_self_report","aiUse":False,"externalSharing":False}))

class TopicReviewBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 version:int=Field(ge=0)
 note:str=Field(min_length=1,max_length=2000)

def topic_review_status(topic_id,owner,db):
 scope=scope_get(topic_id,owner,db)["data"]
 active=False
 try:active=bool(scope.get("version") and not scope.get("revoked") and datetime.fromisoformat(scope["expiresAt"])>datetime.now(timezone.utc))
 except (ValueError,KeyError,TypeError):pass
 records=scope.get("records",[]) if active else []
 rows=db.execute(select(objects).where(objects.c.owner==owner,objects.c.kind=="service_request")).mappings().all()
 services=[value for value in map(lambda row:json.loads(row["body"]),rows) if value.get("topicId")==topic_id]
 latest=max(services,key=lambda value:value.get("updatedAt","")) if services else None
 return {"scope":"active" if active else "not_current","deviceRecordCount":sum(r.get("type") in ["sleep","vital","activity"] for r in records),"reportSourceCount":sum(r.get("type")=="report" for r in records),"service":({"state":latest.get("state"),"submitted":bool(latest.get("submittedAt")),"acceptance":bool(latest.get("acceptance")),"appointment":bool(latest.get("appointment")),"completion":bool(latest.get("completion"))} if latest else None),"outcome":"not_assessed"}

@router.get("/topics/{topic_id}/review")
def topic_review_get(topic_id:str,owner=Depends(identity),db:Session=Depends(get_db)):
 load(db,owner,topic_id,"topic")
 row=db.execute(select(objects).where(objects.c.id=="rv-"+topic_id,objects.c.owner==owner,objects.c.kind=="topic_review")).mappings().first()
 review=json.loads(row["body"]) if row else {"version":0,"note":""}
 return success({"review":review,"status":topic_review_status(topic_id,owner,db)})

@router.put("/topics/{topic_id}/review")
def topic_review_put(topic_id:str,body:TopicReviewBody,owner=Depends(identity),db:Session=Depends(get_db)):
 load(db,owner,topic_id,"topic")
 row=db.execute(select(objects).where(objects.c.id=="rv-"+topic_id,objects.c.owner==owner,objects.c.kind=="topic_review")).mappings().first()
 previous=json.loads(row["body"]) if row else {"version":0,"note":""}
 note=body.note.strip()
 if not note:raise HTTPException(422,"请留下想记录的内容，或选择暂不记录")
 if previous["version"]==body.version+1 and previous["note"]==note:return success(previous)
 if previous["version"]!=body.version:raise HTTPException(409,"回顾已更新，请重新读取后修改")
 return success(put(db,owner,"rv-"+topic_id,"topic_review",body.version,{"topicId":topic_id,"note":note,"source":"user_review","aiUse":False,"externalSharing":False}))


@router.get("/records")
def view_records(date:Date,owner=Depends(identity),db:Session=Depends(get_db)):
 if date>datetime.now(timezone(timedelta(hours=8))).date():raise HTTPException(422,"不能查看未来日期")
 selection=ScopeBody(version=0,date=date,sleep=True,vital=True,activity=True)
 records=snapshot(db,owner,selection)
 return success({"date":date.isoformat(),"records":records,"evidence":ai_v3.evidence_from_records(records,0),"aiUse":False,"scopeConfirmed":False})


from app.api import body_diary
@router.get("/diary")
def diary_listing(owner=Depends(identity),db:Session=Depends(get_db)):
 return body_diary.list_diary({"id":owner},db)
@router.post("/diary")
def diary_write(body:body_diary.DiaryBody,owner=Depends(identity),db:Session=Depends(get_db)):
 return body_diary.save_diary(body,{"id":owner},db)


from typing import Literal
class ReminderChoiceBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 version:int=Field(ge=0)
 planVersion:int=Field(ge=1)
 choice:Literal["none"]

def reminder_plan(db,owner,plan_id):
 small_plans.initialize_small_plan_schema(db)
 row=db.execute(select(small_plans.plans).where(small_plans.plans.c.id==plan_id,small_plans.plans.c.owner==owner)).mappings().first()
 if not row:raise HTTPException(404,"计划不存在")
 return json.loads(row["body"])

@router.get("/plans/{plan_id}/reminder")
def reminder_choice_get(plan_id:str,owner=Depends(identity),db:Session=Depends(get_db)):
 plan=reminder_plan(db,owner,plan_id)
 row=db.execute(select(objects).where(objects.c.id=="n-"+plan_id,objects.c.owner==owner,objects.c.kind=="reminder_choice")).mappings().first()
 saved=json.loads(row["body"]) if row else None
 status="cancelled" if plan["state"] in ("stopped","cancelled") else "invalidated" if saved and saved["planVersion"]!=plan["version"] else "none" if saved else "not_requested"
 return success({"planId":plan_id,"planVersion":plan["version"],"version":saved["version"] if saved else 0,"choice":status,"savedPlanVersion":saved["planVersion"] if saved else None,"permission":"not_requested_by_service","sending":"not_started","delivery":"unknown","providerState":"not_configured","updatedAt":saved["updatedAt"] if saved else None})

@router.post("/plans/{plan_id}/reminder")
def reminder_choice_put(plan_id:str,body:ReminderChoiceBody,owner=Depends(identity),db:Session=Depends(get_db)):
 plan=reminder_plan(db,owner,plan_id)
 if plan["version"]!=body.planVersion:raise HTTPException(409,"计划已修改，请重新核对提醒选择")
 if plan["state"]!="active":raise HTTPException(409,"计划已停止，不再创建提醒选择")
 previous=reminder_choice_get(plan_id,owner,db)["data"]
 if previous["version"]==body.version+1 and previous["choice"]=="none" and previous["savedPlanVersion"]==body.planVersion:return success(previous)
 if previous["version"]!=body.version:raise HTTPException(409,"提醒选择已更新，请重新读取")
 put(db,owner,"n-"+plan_id,"reminder_choice",body.version,{"planId":plan_id,"planVersion":body.planVersion,"choice":"none","source":"user_explicit_choice"})
 return reminder_choice_get(plan_id,owner,db)
