"""User-declared report intake, separate from verified laboratory results."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.core.responses import success
from app.api.xiaoqing_v3 import identity, objects, load, put
router=APIRouter(prefix="/h5/xiaoqing/v3",tags=["xiaoqing-v3-reports"])
class ReportBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 operationKey:str=Field(pattern=r"^[a-zA-Z0-9_-]{8,40}$")
 projectId:str=Field(min_length=1,max_length=120)
 projectName:str=Field(min_length=1,max_length=160)
 sampleType:str=Field(min_length=1,max_length=120)
 sampledAt:datetime
 timezone:str=Field(default="UTC",min_length=1,max_length=80)
 assessor:str=Field(min_length=1,max_length=160)
 method:str=Field(min_length=1,max_length=160)
 methodVersion:str=Field(min_length=1,max_length=80)
 result:str=Field(min_length=1,max_length=2000)
 unit:str=Field(min_length=1,max_length=80)
 referenceSource:str=Field(min_length=1,max_length=1000)
 sourceName:str=Field(min_length=1,max_length=160)
 qualityNote:str=Field(default="",max_length=1000)
 @field_validator("sampledAt")
 @classmethod
 def aware(cls,value):
  if value.tzinfo is None or value>datetime.now(timezone.utc):raise ValueError("报告时间必须包含时区且不能是未来")
  return value
 @field_validator("projectId","projectName","sampleType","assessor","method","methodVersion","result","unit","referenceSource","sourceName")
 @classmethod
 def trim(cls,value):
  if not value.strip():raise ValueError("报告来源字段不能留空")
  return value.strip()
@router.get("/reports")
def listing(owner=Depends(identity),db:Session=Depends(get_db),cursor:str|None=None,limit:int=100):
 if not 1<=limit<=100:raise HTTPException(422,"每页数量需在1至100之间")
 boundary=None
 if cursor:
  parts=cursor.rsplit("~",1)
  try:
   if len(parts)!=2 or not re.fullmatch(r"[0-9a-f]{32}",parts[1]) or datetime.fromisoformat(parts[0]).tzinfo is None:raise ValueError()
  except (ValueError,TypeError):raise HTTPException(422,"翻页位置无效，请重新读取")
  boundary=tuple(parts)
 rows=db.execute(select(objects).where(objects.c.owner==owner,objects.c.kind=="report")).mappings().all()
 records=sorted([json.loads(r["body"]) for r in rows],key=lambda r:(r["updatedAt"],r["id"]),reverse=True)
 remaining=[r for r in records if boundary is None or (r["updatedAt"],r["id"])<boundary]
 page=remaining[:limit];more=len(remaining)>limit
 return success({"items":page,"total":len(records),"hasMore":more,"nextCursor":f"{page[-1]['updatedAt']}~{page[-1]['id']}" if more else None})
@router.get("/reports/capabilities")
def capabilities(owner=Depends(identity)):
 return success({"state":"partner_not_configured","projects":[],"manualIntake":True,"message":"可整理已有报告；合作方项目、样本、时机、费用及交付时间尚未确认，不启动新检测。"})
@router.post("/reports")
def create(body:ReportBody,owner=Depends(identity),db:Session=Depends(get_db)):
 payload=body.model_dump(mode="json");key=sha256((owner+":"+body.operationKey).encode()).hexdigest()[:32]
 row=db.execute(select(objects).where(objects.c.id==key,objects.c.owner==owner,objects.c.kind=="report")).mappings().first()
 if row:
  saved=json.loads(row["body"])
  if saved["declared"]!=payload:raise HTTPException(409,"同一请求内容已改变，请重新核对")
  return success(saved)
 return success(put(db,owner,key,"report",0,{"declared":payload,"validity":"review_required","sourceVerified":False,"quality":"user_declared_not_verified","withdrawn":False}))
@router.get("/reports/{report_id}")
def detail(report_id:str,owner=Depends(identity),db:Session=Depends(get_db)):
 return success(load(db,owner,report_id,"report"))
class WithdrawBody(BaseModel):
 model_config=ConfigDict(extra="forbid")
 version:int=Field(ge=1)
@router.post("/reports/{report_id}/withdraw")
def withdraw(report_id:str,body:WithdrawBody,owner=Depends(identity),db:Session=Depends(get_db)):
 record=load(db,owner,report_id,"report")
 return success(put(db,owner,report_id,"report",body.version,{**record,"withdrawn":True,"validity":"withdrawn"}))
