"""Durable read barrier for batched history ingestion; never infer completion by timeout."""
import json
from datetime import datetime,timedelta
from sqlalchemy import Table,Column,Integer,Text,MetaData,select,inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.mysql import LONGTEXT
meta=MetaData()
states=Table('sleep_sync_publication',meta,Column('user_id',Integer,primary_key=True),Column('content',Text().with_variant(LONGTEXT(),'mysql'),nullable=False),mysql_engine='InnoDB')

def read(db,owner):
    if not inspect(db.connection()).has_table(states.name):return None
    value=db.execute(select(states.c.content).where(states.c.user_id==owner)).scalar_one_or_none()
    return json.loads(value) if value else None

def begin(db,owner,session,loader):
    meta.create_all(db.get_bind(),checkfirst=True)
    state=read(db,owner)
    if state and state['pending']:
        # A retry or replacement session keeps the oldest published baseline.
        return
    rows,raw=loader()
    state={'pending':True,'session':session,'batches':{},'count':None,'completed':False,'rows':rows,'raw':raw}
    encoded=json.dumps(state,default=str)
    if state: 
        old=db.execute(select(states.c.user_id).where(states.c.user_id==owner).with_for_update()).first()
        if old:db.execute(states.update().where(states.c.user_id==owner).values(content=encoded))
        else:db.execute(states.insert().values(user_id=owner,content=encoded))
    db.commit()

def acknowledge(db,owner,session,index,count,complete,ok):
    value=db.execute(select(states.c.content).where(states.c.user_id==owner).with_for_update()).scalar_one_or_none()
    if not value:return False
    state=json.loads(value)
    if not state['pending']:return True
    if state['session']!=session:
        # Only a complete replacement upload can supersede an interrupted one.
        state.update(session=session,batches={},count=None,completed=False)
    if count and index is not None and 0<=index<count:
        if state['count'] not in (None,count):
            # Durable client retries re-chunk only the remaining records.
            # Preserve the baseline but require every receipt in the new layout.
            state.update(batches={},count=None,completed=False)
        state['count']=count
        state['batches'][str(index)]=bool(ok)
    state['completed']=state['completed'] or bool(complete and ok)
    ready=bool(state['completed'] and state['count'] and all(state['batches'].get(str(i)) for i in range(state['count'])))
    if ready:state={'pending':False,'session':session}
    db.execute(states.update().where(states.c.user_id==owner).values(content=json.dumps(state,default=str)));db.commit()
    return ready

def frozen_rows(db,owner,start,end):
    state=read(db,owner)
    if not state or not state['pending']:return None
    def inside(row,key):return str(start)<=str(row.get(key,''))<str(end)
    return ([r for r in state['rows'] if inside(r,'start_time')],[r for r in state['raw'] if inside(r,'record_time')])
