"""Immutable, account-scoped explanation receipts. Never rewrite old targets."""
import hashlib,json
from datetime import datetime,timezone
from sqlalchemy import MetaData,Table,Column,String,Integer,Text,Float,select,inspect,text
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
meta=MetaData()
snapshots=Table('sleep_score_explanation_snapshot',meta,
    Column('id',String(64),primary_key=True),Column('user_id',Integer,nullable=False,index=True),
    Column('record_date',String(10),nullable=False),Column('source_signature',String(64),nullable=False,index=True),
    Column('target_minutes',Integer),Column('score',Float),Column('request_id',String(100)),
    Column('algorithm_version',String(100)),Column('stored_at',String(40),nullable=False),Column('content',Text,nullable=False),mysql_engine='InnoDB')

def target_minutes(db,owner):
    if not inspect(db.get_bind()).has_table('user_goal'):return None
    row=db.execute(text('SELECT * FROM user_goal WHERE user_id=:owner LIMIT 1'),{'owner':owner}).mappings().first()
    if not row:return None
    for key in ('sleep_hour','sleepHour','sleep','sleep_target','sleep_hours','target_sleep_hours','sleep_duration','sleep_duration_target','target_sleep_minutes'):
        raw=row.get(key)
        if raw is None or isinstance(raw,bool):continue
        try:value=float(raw)
        except (ValueError,TypeError):continue
        if key not in ('sleep_duration','sleep_duration_target','target_sleep_minutes') and value<=24:value*=60
        if 1<=value<=1440 and value.is_integer():return int(value)
    return None

def read_snapshot(db,owner,day,signature,target,historical):
    query=select(snapshots).where(snapshots.c.user_id==owner,snapshots.c.record_date==str(day),snapshots.c.source_signature==signature,snapshots.c.score.is_not(None))
    if not historical:query=query.where(snapshots.c.target_minutes==target if target is not None else snapshots.c.target_minutes.is_(None))
    row=db.execute(query.order_by(snapshots.c.stored_at.desc()).limit(1)).mappings().first()
    if not row:return None
    content=json.loads(row['content']);content['algorithm']['snapshotId']=row['id']
    return content['score'],content['algorithm']

def save_snapshot(db,owner,day,signature,target,score,algorithm):
    explanation=algorithm.get('scoreExplanation')
    if not isinstance(explanation,dict):return
    request_id=str(explanation.get('requestId') or algorithm.get('requestId') or '')
    content=json.dumps({'score':score,'algorithm':algorithm},ensure_ascii=False,default=str)
    key=hashlib.sha256(f'{owner}|{day}|{signature}|{target}|{request_id}|{content}'.encode()).hexdigest()
    # Separate transaction: persisting a receipt must never commit caller uploads.
    with Session(bind=db.get_bind()) as store:
        try:
            store.execute(snapshots.insert().values(id=key,user_id=owner,record_date=str(day),source_signature=signature,target_minutes=target,score=score,request_id=request_id,algorithm_version=algorithm.get('algorithmVersion'),stored_at=datetime.now(timezone.utc).isoformat(),content=content))
            store.commit()
        except IntegrityError:store.rollback()
    return key
