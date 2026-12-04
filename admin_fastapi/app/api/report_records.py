"""Basic owner report records, independent of XiaoQing service approval.

These endpoints record user-declared sources only. They do not grant AI use,
verify laboratory results, order tests, or share records externally.
"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.api.app import app_user
from app.api import xiaoqing_v3_reports as reports
from app.api.xiaoqing_v3 import metadata
from app.db.session import get_db

router = APIRouter(prefix="/app/reports", tags=["report-records"])

def report_owner(user=Depends(app_user), db: Session=Depends(get_db)):
    metadata.create_all(db.get_bind(), checkfirst=True)
    return str(user["id"])

@router.get("")
def listing(owner=Depends(report_owner), db: Session=Depends(get_db), cursor: str|None=None, limit: int=100):
    return reports.listing(owner, db, cursor=cursor, limit=limit)

@router.get("/capabilities")
def capabilities(owner=Depends(report_owner)):
    return reports.capabilities(owner)

@router.post("")
def create(body: reports.ReportBody, owner=Depends(report_owner), db: Session=Depends(get_db)):
    return reports.create(body, owner, db)

@router.get("/{report_id}")
def detail(report_id: str, owner=Depends(report_owner), db: Session=Depends(get_db)):
    return reports.detail(report_id, owner, db)

@router.post("/{report_id}/withdraw")
def withdraw(report_id: str, body: reports.WithdrawBody, owner=Depends(report_owner), db: Session=Depends(get_db)):
    return reports.withdraw(report_id, body, owner, db)
