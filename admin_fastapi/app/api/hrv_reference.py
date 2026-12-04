"""Owner-scoped HRV evidence. No client endpoint to assert sensor quality."""
import json
from datetime import date, datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Column, Integer, MetaData, String, Table, Text, select
from sqlalchemy.orm import Session
from app.api.app import app_user
from app.db.session import get_db
from app.core.responses import success
from app.services.hrv_personal_reference import calculate, valid_night

router = APIRouter(prefix='/app/hrv-personal-reference', tags=['hrv-personal-reference'])
metadata = MetaData()
nights = Table('app_hrv_verified_night', metadata,
    Column('owner', String(40), primary_key=True), Column('date', String(10), primary_key=True),
    Column('version', Integer, nullable=False), Column('body', Text, nullable=False))


def save_verified_night(db, owner, record):
    """Only call from a trusted, provenance-aware ingestion integration, never raw client claims."""
    if date.fromisoformat(record['date']).isoformat() != record['date']:
        raise ValueError('Expected YYYY-MM-DD')
    if not valid_night(record):
        raise ValueError('Night quality/provenance does not meet HRV reference V1')
    metadata.create_all(db.get_bind(), checkfirst=True)
    match = (nights.c.owner == str(owner)) & (nights.c.date == record['date'])
    existing = db.execute(select(nights).where(match)).mappings().first()
    version = existing['version'] + 1 if existing else 1
    body = json.dumps({**record, 'version': version}, ensure_ascii=False)
    if existing:
        changed = db.execute(nights.update().where(match, nights.c.version == existing['version']).values(version=version, body=body))
        if changed.rowcount != 1:
            db.rollback()
            raise ValueError('Night changed; reload before replacing evidence')
    else:
        db.execute(nights.insert().values(owner=str(owner), date=record['date'], version=version, body=body))
    db.commit()


def reference_for(db, owner, selected_date):
    day = date.fromisoformat(selected_date)
    if day.isoformat() != selected_date:
        raise ValueError('Expected YYYY-MM-DD')
    if day > datetime.now(timezone(timedelta(hours=8))).date():
        raise HTTPException(422, '不能查询未来日期的个人参考')
    metadata.create_all(db.get_bind(), checkfirst=True)
    rows = db.execute(select(nights.c.body).where(nights.c.owner == str(owner),
        nights.c.date >= (day - timedelta(days=28)).isoformat(), nights.c.date <= selected_date)).scalars().all()
    return calculate(selected_date, [json.loads(row) for row in rows])


@router.get('')
def read_reference(date: str, user=Depends(app_user), db: Session = Depends(get_db)):
    try:
        return success(reference_for(db, user['id'], date))
    except ValueError:
        raise HTTPException(422, '请选择有效日期')
