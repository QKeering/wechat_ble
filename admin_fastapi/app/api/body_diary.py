"""Account-owned self reports; saving does not grant AI or sharing consent."""
from datetime import date, datetime, timezone, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Table, Column, String, Integer, Text, MetaData, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.api.app import app_user
from app.db.session import get_db
from app.core.responses import success

router = APIRouter(prefix="/app/body-diary", tags=["body-diary"])
metadata = MetaData()
diary = Table("app_body_diary", metadata,
    Column("owner", String(40), primary_key=True), Column("date", String(10), primary_key=True),
    Column("version", Integer, nullable=False), Column("feeling", String(40), nullable=False),
    Column("note", Text, nullable=False), Column("updatedAt", String(40), nullable=False))

class DiaryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: date
    version: int = Field(ge=0)
    feeling: Literal["睡得很好", "还可以", "起床仍有些累", "说不清", "还好", "有些累", "想休息一下"]
    note: str = Field(default="", max_length=1000)

def read_day(db, owner, day):
    metadata.create_all(db.get_bind(), checkfirst=True)
    row = db.execute(select(diary).where(diary.c.owner == str(owner), diary.c.date == day)).mappings().first()
    return present(row) if row else None

def present(row):
    return {k: row[k] for k in ["date", "version", "feeling", "note", "updatedAt"]} | {"source": "user_self_report", "aiUse": False, "externalSharing": False}

@router.get("")
def list_diary(user=Depends(app_user), db: Session=Depends(get_db)):
    metadata.create_all(db.get_bind(), checkfirst=True)
    rows = db.execute(select(diary).where(diary.c.owner == str(user["id"])).order_by(diary.c.date.desc()).limit(90)).mappings().all()
    return success({"items": [present(row) for row in rows]})

@router.post("")
def save_diary(body: DiaryBody, user=Depends(app_user), db: Session=Depends(get_db)):
    if body.date > datetime.now(timezone(timedelta(hours=8))).date():
        raise HTTPException(422, "不能记录未来日期")
    owner, day, note = str(user["id"]), body.date.isoformat(), body.note.strip()
    previous = read_day(db, owner, day)
    if previous and previous["version"] == body.version + 1 and previous["feeling"] == body.feeling and previous["note"] == note:
        return success(previous)
    if (previous["version"] if previous else 0) != body.version:
        raise HTTPException(409, "这一天的记录已更新，请重新读取后修改")
    values = {"version": body.version + 1, "feeling": body.feeling, "note": note, "updatedAt": datetime.now(timezone.utc).isoformat()}
    if previous:
        changed = db.execute(diary.update().where(diary.c.owner == owner, diary.c.date == day, diary.c.version == body.version).values(**values))
        if changed.rowcount != 1:
            db.rollback()
            raise HTTPException(409, "记录已更新，请重新读取")
    else:
        try:
            db.execute(diary.insert().values(owner=owner, date=day, **values))
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "记录已存在，请重新读取")
    db.commit()
    return success(read_day(db, owner, day))
