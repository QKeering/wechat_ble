"""Read-only cached record dates; absence is not proof of no wear or sleep."""
import calendar
import math
import re
from datetime import date, datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app.api.app import app_user
from app.db.session import get_db
from app.core.responses import success

router=APIRouter(prefix='/app/record-calendar',tags=['record-calendar'])

@router.get('')
def read_calendar(month:str,user=Depends(app_user),db:Session=Depends(get_db)):
    try:
        if not re.fullmatch(r'\d{4}-\d{2}',month):raise ValueError()
        first=date.fromisoformat(month+'-01')
    except ValueError:raise HTTPException(422,'请选择有效月份')
    today=datetime.now(timezone(timedelta(hours=8))).date()
    if first>today:raise HTTPException(422,'未来月份不可查询')
    end=min(date(first.year,first.month,calendar.monthrange(first.year,first.month)[1]),today)
    try:
        rows=db.execute(text('select record_date,sleep_total_time from health_daily_summary where user_id=:owner and record_date>=:first and record_date<=:end order by update_time desc,id desc'),{'owner':int(user['id']),'first':first.isoformat(),'end':end.isoformat()}).mappings().all()
    except SQLAlchemyError:
        db.rollback();raise HTTPException(503,'日期索引暂未读取，可继续选择日期查看记录')
    indexed={}
    for row in rows:
        day=str(row['record_date'])[:10]
        if day in indexed:continue
        try:minutes=float(row['sleep_total_time'])
        except (ValueError,TypeError):minutes=0
        indexed[day]='sleep_record' if math.isfinite(minutes) and minutes>0 else 'summary_without_sleep'
    return success({'month':month,'timezone':'Asia/Shanghai','source':'cached_daily_summary','items':[{'date':(first+timedelta(days=i)).isoformat(),'state':indexed.get((first+timedelta(days=i)).isoformat(),'not_indexed')} for i in range((end-first).days+1)],'limits':'只标识已存每日汇总；无索引或无睡眠时长不代表实际没有睡眠，也不触发同步或算法计算。'})
