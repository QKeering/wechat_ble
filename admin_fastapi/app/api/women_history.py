"""Explicit calendar records, separate from algorithmic cycle predictions."""
import json
import re
from datetime import date, datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import MetaData, Table, Column, String, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.api.app import app_user
from app.db.session import get_db
from app.core.responses import success
from app.services import health

router=APIRouter(prefix="/app/women-history",tags=["women-history"])
metadata=MetaData()
records=Table("app_women_recorded_date",metadata,Column("owner",String(40),primary_key=True),Column("date",String(10),primary_key=True),Column("confirmedAt",String(40),nullable=False))

def legacy_dates(value):
    if isinstance(value,str):
        try: value=json.loads(value)
        except (ValueError,TypeError):value=re.split(r"[,，\s]+",value)
    if not isinstance(value,list):return []
    days=set()
    for item in value:
        if not isinstance(item,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",item):continue
        try:day=date.fromisoformat(item)
        except ValueError:continue
        if day<=datetime.now(timezone(timedelta(hours=8))).date():days.add(item)
    return sorted(days,reverse=True)

@router.get("")
def history(user=Depends(app_user),db:Session=Depends(get_db)):
    metadata.create_all(db.get_bind(),checkfirst=True)
    profile=health.get_girl_health(db,int(user["id"])) or {}
    rows=db.execute(select(records).where(records.c.owner==str(user["id"])).order_by(records.c.date.desc())).mappings().all()
    merged={day:{"date":day,"source":"existing_cycle_profile","confirmedAt":None} for day in legacy_dates(profile.get("lastPeriodTime"))}
    for row in rows:merged[row["date"]]={"date":row["date"],"source":"user_confirmed_date","confirmedAt":row["confirmedAt"]}
    return success({"items":sorted(merged.values(),key=lambda x:x["date"],reverse=True),"predictionsIncluded":False})

class DateBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    date:date

@router.post("")
def record_date(body:DateBody,user=Depends(app_user),db:Session=Depends(get_db)):
    if body.date>datetime.now(timezone(timedelta(hours=8))).date():raise HTTPException(422,"不能确认未来日期")
    metadata.create_all(db.get_bind(),checkfirst=True)
    owner,day=str(user["id"]),body.date.isoformat()
    row=db.execute(select(records).where(records.c.owner==owner,records.c.date==day)).mappings().first()
    if not row:
        try:
            db.execute(records.insert().values(owner=owner,date=day,confirmedAt=datetime.now(timezone.utc).isoformat()));db.commit()
        except IntegrityError:db.rollback()
        row=db.execute(select(records).where(records.c.owner==owner,records.c.date==day)).mappings().first()
    if not row:raise HTTPException(409,"日期记录未确认，请重新读取")
    return success({"date":row["date"],"source":"user_confirmed_date","confirmedAt":row["confirmedAt"]})

class ChangeDateBody(DateBody):
    expectedConfirmedAt: str

class DeleteDateBody(BaseModel):
    model_config=ConfigDict(extra="forbid")
    expectedConfirmedAt: str

@router.put("/{original}")
def change_date(original:date,body:ChangeDateBody,user=Depends(app_user),db:Session=Depends(get_db)):
    if body.date>datetime.now(timezone(timedelta(hours=8))).date():raise HTTPException(422,"不能确认未来日期")
    metadata.create_all(db.get_bind(),checkfirst=True)
    owner,old,new=str(user["id"]),original.isoformat(),body.date.isoformat()
    row=db.execute(select(records).where(records.c.owner==owner,records.c.date==old)).mappings().first()
    if not row or row["confirmedAt"]!=body.expectedConfirmedAt:raise HTTPException(409,"记录已变化，请重新读取后修改")
    if old==new:return success({"date":old,"source":"user_confirmed_date","confirmedAt":row["confirmedAt"]})
    if db.execute(select(records).where(records.c.owner==owner,records.c.date==new)).first():raise HTTPException(409,"目标日期已有确认记录，请先核对")
    try:
        changed=db.execute(records.update().where(records.c.owner==owner,records.c.date==old,records.c.confirmedAt==body.expectedConfirmedAt).values(date=new,confirmedAt=datetime.now(timezone.utc).isoformat()))
        if changed.rowcount!=1:
            db.rollback();raise HTTPException(409,"记录已变化，请重新读取后修改")
        db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,"目标日期已有确认记录，请先核对")
    row=db.execute(select(records).where(records.c.owner==owner,records.c.date==new)).mappings().one()
    return success({"date":new,"source":"user_confirmed_date","confirmedAt":row["confirmedAt"]})

@router.delete("/{original}")
def delete_date(original:date,body:DeleteDateBody,user=Depends(app_user),db:Session=Depends(get_db)):
    metadata.create_all(db.get_bind(),checkfirst=True)
    owner,day=str(user["id"]),original.isoformat()
    row=db.execute(select(records).where(records.c.owner==owner,records.c.date==day)).mappings().first()
    if not row:return success({"deleted":True})
    if row["confirmedAt"]!=body.expectedConfirmedAt:raise HTTPException(409,"记录已变化，请重新读取后删除")
    changed=db.execute(records.delete().where(records.c.owner==owner,records.c.date==day,records.c.confirmedAt==body.expectedConfirmedAt))
    if changed.rowcount!=1:
        db.rollback();raise HTTPException(409,"记录已变化，请重新读取后删除")
    db.commit()
    return success({"deleted":True})
