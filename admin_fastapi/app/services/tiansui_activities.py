"""Partner-targeted in-app activities. Plain text only; no external sends."""
import hashlib,json
from datetime import datetime,timezone
from sqlalchemy import Table,Column,String,Integer,Text,MetaData,select,text
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException
from app.services import partner_identity as identity
metadata=MetaData()
activities=Table('tiansui_activity',metadata,Column('id',String(64),primary_key=True),Column('version',Integer,nullable=False),Column('notice',Integer,nullable=False),Column('state',String(20),nullable=False),Column('content',Text,nullable=False),Column('published',String(40),nullable=False))
targets=Table('tiansui_activity_target',metadata,Column('activity',String(64),primary_key=True),Column('owner',Integer,primary_key=True))
reads=Table('tiansui_activity_read',metadata,Column('activity',String(64),primary_key=True),Column('owner',Integer,primary_key=True),Column('notice',Integer,primary_key=True))
receipts=Table('tiansui_activity_receipt',metadata,Column('request_id',String(64),primary_key=True),Column('digest',String(64),nullable=False),Column('response',Text,nullable=False))

def init(db):
    from app.services import activity_media  # register media table
    metadata.create_all(db.get_bind(),checkfirst=True)
    identity.initialize_schema(db)

def now(): return datetime.now(timezone.utc)
def clock(value):
    parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed.tzinfo is None: raise ValueError('timezone required')
    return parsed.astimezone(timezone.utc)
def eligible(db,owner):
    return bool(db.execute(select(identity.links.c.owner).where(identity.links.c.partner==identity.PARTNER,identity.links.c.owner==owner)).first()) and bool(db.execute(text('select id from app_user where id=:id and status=0 and del_flag=0'),{'id':owner}).first())

def receive(db,body):
    init(db)
    digest=hashlib.sha256(json.dumps(body,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    old_receipt=db.execute(select(receipts).where(receipts.c.request_id==body['request_id'])).mappings().first()
    if old_receipt:
        if old_receipt['digest']!=digest: raise HTTPException(409,'request_id conflict')
        return json.loads(old_receipt['response'])
    key=activities.c.id==body['source_activity_id']
    old=db.execute(select(activities).where(key)).mappings().first()
    if old and body['version']<=old['version']: raise HTTPException(409,'stale version')
    state={'publish':'published','update':old['state'] if old else 'draft','withdraw':'withdrawn','draft':'draft'}[body['action']]
    content=json.loads(old['content']) if old and body['action']=='withdraw' else body['content']
    if state=='published':
        try:
            if not content['title'].strip() or clock(content['start_time'])>=clock(content['end_time']): raise ValueError()
        except (ValueError,KeyError): raise HTTPException(422,'valid title/start/end required')
    owners=[]
    for external in body['target']:
        owner=db.execute(select(identity.links.c.owner).where(identity.links.c.partner==identity.PARTNER,identity.links.c.external_id==external)).scalar()
        if owner is None or not eligible(db,owner): raise HTTPException(422,'target must be currently linked')
        owners.append(owner)
    notice=(old['notice'] if old else 0)+int(state=='published' and (not old or old['state']!='published' or body['renotify']))
    values={'version':body['version'],'notice':notice,'state':state,'content':json.dumps(content,ensure_ascii=False),'published':old['published'] if old and old['state']=='published' else now().isoformat()}
    if old:
        changed=db.execute(activities.update().where(key,activities.c.version==old['version']).values(**values))
        if changed.rowcount!=1: raise HTTPException(409,'concurrent update')
    else: db.execute(activities.insert().values(id=body['source_activity_id'],**values))
    db.execute(targets.delete().where(targets.c.activity==body['source_activity_id']))
    for owner in set(owners): db.execute(targets.insert().values(activity=body['source_activity_id'],owner=owner))
    result={'source_activity_id':body['source_activity_id'],'version':body['version'],'state':state,'notification_version':notice}
    db.execute(receipts.insert().values(request_id=body['request_id'],digest=digest,response=json.dumps(result)))
    from uuid import uuid4
    db.execute(identity.audits.insert().values(id=uuid4().hex,request_id=body['request_id'],partner=identity.PARTNER,result='activity_'+state,http_status=200,created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
    db.commit();return result

def visible(db,owner):
    init(db)
    if not eligible(db,owner): return []
    rows=db.execute(select(activities).join(targets,targets.c.activity==activities.c.id).where(targets.c.owner==owner)).mappings().all()
    seen=set(db.execute(select(reads.c.activity,reads.c.notice).where(reads.c.owner==owner)).all())
    result=[]
    for row in rows:
        if row['state']=='draft': continue
        content=json.loads(row['content'])
        ended=clock(content['end_time'])<=now()
        status='withdrawn' if row['state']=='withdrawn' else 'ended' if ended else 'upcoming' if clock(content['start_time'])>now() else 'ongoing'
        result.append({**content,'id':row['id'],'version':row['version'],'notification_version':row['notice'],'status':status,'unread':status in ('upcoming','ongoing') and (row['id'],row['notice']) not in seen,'published_at':row['published']})
    return result
