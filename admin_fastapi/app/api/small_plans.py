"""Authenticated, revisioned user-chosen plans and feedback; no reminder delivery."""
import json
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import re
from hashlib import sha256
from uuid import uuid4
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Table, Column, String, Integer, Text, MetaData, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.api.app import app_user
from app.db.session import get_db
from app.core.responses import success

router=APIRouter(prefix="/app/small-plans",tags=["small-plans"])
metadata=MetaData()
plans=Table("app_small_plan",metadata,Column("id",String(40),primary_key=True),Column("owner",String(40),nullable=False,index=True),Column("version",Integer,nullable=False),Column("body",Text,nullable=False))
events=Table("app_small_plan_event",metadata,Column("id",String(40),primary_key=True),Column("owner",String(40),primary_key=True),Column("request",Text,nullable=False),Column("result",Text,nullable=False))
contexts=Table("app_small_plan_context",metadata,Column("owner",String(40),primary_key=True),Column("context_key",String(64),primary_key=True),Column("plan_id",String(40),nullable=False,index=True))

def initialize_small_plan_schema(db):metadata.create_all(db.get_bind(),checkfirst=True)

def frozen(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"))
def now():return datetime.now(timezone.utc).isoformat()
class PlanBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    operationKey:str=Field(pattern=r"^[a-zA-Z0-9_-]{8,40}$")
    id:str|None=Field(default=None,pattern=r"^[0-9a-f]{32}$")
    version:int=Field(default=0,ge=0)
    title:str=Field(min_length=1,max_length=160)
    scheduledAt:datetime
    durationMinutes:int=Field(ge=1,le=240)
    state:Literal["active","stopped","cancelled"]="active"
    topicId:str|None=Field(default=None,pattern=r"^[0-9a-f]{32}$")
    actionId:str|None=Field(default=None,min_length=1,max_length=128)
    category:str|None=Field(default=None,min_length=1,max_length=80)
    timezone:str|None=Field(default=None,min_length=1,max_length=64)
    distinction:str|None=Field(default=None,min_length=1,max_length=160)
class FeedbackBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    operationKey:str=Field(pattern=r"^[a-zA-Z0-9_-]{8,40}$")
    id:str=Field(pattern=r"^[0-9a-f]{32}$")
    version:int=Field(ge=1)
    execution:Literal["done","not_done","skip","skipped"]
    feeling:str=Field(default="",max_length=1000)


PLAN_CONTEXT_FIELDS=("topicId","actionId","category","timezone")
def plan_context(body,previous):
    supplied=any(getattr(body,key) is not None for key in PLAN_CONTEXT_FIELDS)
    if not supplied and not any(key in previous for key in PLAN_CONTEXT_FIELDS):
        if body.distinction is not None:raise HTTPException(422,"另建说明必须关联明确的计划上下文")
        return {}
    values={key:(getattr(body,key) if getattr(body,key) is not None else previous.get(key)) for key in PLAN_CONTEXT_FIELDS}
    if not all(isinstance(values[key],str) and values[key].strip() for key in ("actionId","category","timezone")):raise HTTPException(422,"计划上下文需同时提供动作、类别与时区")
    for key in ("actionId","category","timezone"):values[key]=values[key].strip()
    name=values["timezone"];offset=re.fullmatch(r"([+-])(\d{2}):(\d{2})",name)
    if offset:
        hours,minutes=int(offset[2]),int(offset[3])
        if hours>14 or minutes>59 or (hours==14 and minutes):raise HTTPException(422,"计划时区偏移无效")
        zone=timezone(timedelta(minutes=(1 if offset[1]=="+" else -1)*(hours*60+minutes)))
    else:
        try:zone=ZoneInfo(name)
        except (ZoneInfoNotFoundError,ValueError):raise HTTPException(422,"计划时区尚未确认")
    if body.scheduledAt.tzinfo is None:raise HTTPException(422,"计划时间必须包含时区")
    distinction=body.distinction if body.distinction is not None else previous.get("distinction")
    if distinction is not None and not distinction.strip():raise HTTPException(422,"请说明另一份计划与已有安排的区别")
    return {**values,"date":body.scheduledAt.astimezone(zone).date().isoformat(),"distinction":distinction.strip() if distinction is not None else None}

def context_key(context):
    if not context:return None
    return sha256(frozen({key:context.get(key) for key in ("topicId","category","date","distinction")}).encode()).hexdigest()

def claim_plan_context(db,owner,pid,key,creating):
    def lookup():return db.execute(select(contexts).where(contexts.c.owner==owner,contexts.c.context_key==key)).mappings().first()
    claim=lookup()
    if not claim:
        try:
            db.execute(contexts.insert().values(owner=owner,context_key=key,plan_id=pid));return None
        except IntegrityError:
            db.rollback();claim=lookup()
    if claim and claim["plan_id"]==pid:return None
    existing=db.execute(select(plans).where(plans.c.owner==owner,plans.c.id==claim["plan_id"])).mappings().first() if claim else None
    record=json.loads(existing["body"]) if existing else None
    if creating and record and record["state"]=="active":return {**record,"reused":True}
    raise HTTPException(409,"同类计划上下文已变化，请核对已有计划；确实另建时需说明区别")

def save(db,user,body,feedback=False):
    metadata.create_all(db.get_bind(),checkfirst=True)
    owner=str(user["id"])
    payload=body.model_dump(mode="json")
    if not feedback:
        for key in (*PLAN_CONTEXT_FIELDS,"distinction"):
            if payload[key] is None:payload.pop(key)
    request=frozen({"feedback":feedback,**payload})
    existing=db.execute(select(events).where(events.c.id==body.operationKey,events.c.owner==owner)).mappings().first()
    if existing:
        if existing["request"]!=request:raise HTTPException(409,"同一请求内容已变化")
        return success(json.loads(existing["result"]))
    pid=body.id or uuid4().hex
    row=db.execute(select(plans).where(plans.c.id==pid,plans.c.owner==owner)).mappings().first()
    if body.id and not row:raise HTTPException(404,"计划不存在")
    if (row["version"] if row else 0)!=body.version:raise HTTPException(409,"计划已更新，请刷新后重试")
    if feedback:
        result={"planId":pid,"planVersion":body.version,"execution":body.execution,"feeling":body.feeling,"recordedAt":now(),"kind":"feedback"}
    else:
        if body.state=="cancelled":
            if not row:raise HTTPException(422,"只能取消已保存的计划")
            previous=json.loads(row["body"])
            if previous["state"]!="active":raise HTTPException(409,"只有未停止的计划可以取消，请重新核对")
            if body.title.strip()!=previous["title"] or body.scheduledAt!=datetime.fromisoformat(previous["scheduledAt"]) or body.durationMinutes!=previous["durationMinutes"]:raise HTTPException(422,"取消不能同时修改计划内容")
        if body.scheduledAt.tzinfo is None:raise HTTPException(422,"计划时间必须包含时区")
        if body.state=="active" and body.scheduledAt<=datetime.now(timezone.utc):raise HTTPException(422,"请选择未来的计划开始时间，历史记录仍可查看或反馈")
        previous=json.loads(row["body"]) if row else {}
        context=plan_context(body,previous)
        if body.state=="cancelled" and any(context.get(key)!=previous.get(key) for key in (*PLAN_CONTEXT_FIELDS,"distinction")):raise HTTPException(422,"取消不能同时修改计划上下文")
        if context.get("topicId"):
            from app.api import xiaoqing_v3
            xiaoqing_v3.metadata.create_all(db.get_bind(),checkfirst=True)
            xiaoqing_v3.load(db,owner,context["topicId"],"topic")
        result={**context,"id":pid,"version":body.version+1,"title":body.title.strip(),"scheduledAt":body.scheduledAt.isoformat(),"durationMinutes":body.durationMinutes,"state":body.state,"updatedAt":now()}
        if not result["title"]:raise HTTPException(422,"请输入计划内容")
        key=context_key(context) if body.state=="active" else None
        reused=claim_plan_context(db,owner,pid,key,not row) if key else None
        if reused:result=reused
        else:
            if row:
                updated=db.execute(plans.update().where(plans.c.id==pid,plans.c.owner==owner,plans.c.version==body.version).values(version=result["version"],body=frozen(result)))
                if updated.rowcount!=1:db.rollback();raise HTTPException(409,"计划已更新")
            else:db.execute(plans.insert().values(id=pid,owner=owner,version=result["version"],body=frozen(result)))
            cleanup=contexts.delete().where(contexts.c.owner==owner,contexts.c.plan_id==pid)
            if key:cleanup=cleanup.where(contexts.c.context_key!=key)
            db.execute(cleanup)
    # Scope operation key to owner without retaining any raw identity in the key.
    try:
        db.execute(events.insert().values(id=body.operationKey,owner=owner,request=request,result=frozen(result)))
        db.commit()
    except IntegrityError:
        db.rollback()
        existing=db.execute(select(events).where(events.c.id==body.operationKey,events.c.owner==owner)).mappings().first()
        if existing and existing["request"]==request:return success(json.loads(existing["result"]))
        raise HTTPException(409,"同一请求内容或计划版本已变化，请重新核对")
    return success(result)

@router.get("")
def listing(user:dict=Depends(app_user),db:Session=Depends(get_db)):
    metadata.create_all(db.get_bind(),checkfirst=True)
    rows=db.execute(select(plans).where(plans.c.owner==str(user["id"]))).mappings().all()
    items=sorted((json.loads(r["body"]) for r in rows),key=lambda r:r["updatedAt"],reverse=True)
    history=db.execute(select(events).where(events.c.owner==str(user["id"]))).mappings().all()
    feedback=sorted([v for v in (json.loads(r["result"]) for r in history) if v.get("kind")=="feedback"],key=lambda v:datetime.fromisoformat(v["recordedAt"]),reverse=True)
    latest={}
    for value in feedback:latest.setdefault((value["planId"],value["planVersion"]),value)
    for item in items:
        current=latest.get((item["id"],item["version"]))
        item["executionStatus"]=current["execution"] if current else None
    return success({"items":items[:100],"feedback":feedback[:100],"itemsTruncated":len(items)>100,"feedbackTruncated":len(feedback)>100})
@router.post("")
def write(body:PlanBody,user:dict=Depends(app_user),db:Session=Depends(get_db)):return save(db,user,body)
@router.post("/feedback")
def feedback(body:FeedbackBody,user:dict=Depends(app_user),db:Session=Depends(get_db)):return save(db,user,body,True)

@router.get("/review")
def weekly_review(user:dict=Depends(app_user),db:Session=Depends(get_db),endDate:date|None=None):
    # Reuse the same owner-scoped, read-only aggregation as V3. Mini Program
    # baseline records remain available without XiaoQing application approval.
    from app.api.xiaoqing_v3 import plan_review
    return plan_review(str(user["id"]),db,endDate)

class ReminderSelectionBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    version:int=Field(ge=0)
    planVersion:int=Field(ge=1)
    choice:Literal["none"]

@router.get("/{plan_id}/reminder")
def reminder_selection(plan_id:str,user:dict=Depends(app_user),db:Session=Depends(get_db)):
    from app.api import xiaoqing_v3 as shared
    shared.metadata.create_all(db.get_bind(),checkfirst=True)
    return shared.reminder_choice_get(plan_id,str(user["id"]),db)

@router.post("/{plan_id}/reminder")
def save_reminder_selection(plan_id:str,body:ReminderSelectionBody,user:dict=Depends(app_user),db:Session=Depends(get_db)):
    from app.api import xiaoqing_v3 as shared
    shared.metadata.create_all(db.get_bind(),checkfirst=True)
    return shared.reminder_choice_put(plan_id,shared.ReminderChoiceBody(**body.model_dump()),str(user["id"]),db)
