from typing import Literal,Annotated
from datetime import datetime
from fastapi import APIRouter,Depends,Request,HTTPException
from pydantic import BaseModel,ConfigDict,Field
from sqlalchemy.orm import Session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from app.api.app import app_user
from app.db.session import get_db
from app.core.config import settings
from app.core.responses import success
from app.services import tiansui_activities as service,partner_identity as identity
from app.services.partner_openapi import PartnerAPIError
router=APIRouter()
class TextBlock(BaseModel):
    model_config=ConfigDict(extra='forbid')
    type:Literal['text']
    text:str=Field(min_length=1,max_length=5000)
class ImageBlock(BaseModel):
    model_config=ConfigDict(extra='forbid')
    type:Literal['image']
    path:str=Field(max_length=160)
    alt:str=Field(default='',max_length=200)
class Content(BaseModel):
    model_config=ConfigDict(extra='forbid')
    title:str=Field(max_length=120)
    summary:str=Field(default='',max_length=500)
    body:str=Field(default='',max_length=20000)
    start_time:str
    end_time:str
    timezone:Literal['Asia/Shanghai']='Asia/Shanghai'
    format:Literal['online','offline']='offline'
    location:str=Field(default='',max_length=500)
    organizer:str=Field(default='',max_length=120)
    contact:str=Field(default='',max_length=120)
    content_blocks:list[Annotated[TextBlock|ImageBlock,Field(discriminator='type')]]=Field(default_factory=list,max_length=50)
    cover:str=Field(default='',max_length=500)
class Publish(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id:str=Field(pattern=r'^[A-Za-z0-9_-]{8,64}$')
    source_activity_id:str=Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    version:int=Field(ge=1)
    action:Literal['draft','publish','update','withdraw']
    content:Content
    target:list[Annotated[str,Field(pattern=r'^ts_[0-9a-f]{32}$')]]=Field(max_length=1000)
    renotify:bool=False

@router.post('/openapi/v1/tiansui/activities')
def receive(body:Publish,request:Request,db:Session=Depends(get_db)):
    try: identity.authenticate(request.headers.get('Authorization'))
    except PartnerAPIError as exc: raise HTTPException(exc.status_code,exc.code)
    if request.headers.get('Origin') or not settings.tiansui_activities_enabled: raise HTTPException(403,'activity scope disabled')
    service.init(db)
    try: identity.consume_rate(db,'activities:'+identity.PARTNER,30,datetime.utcnow())
    except PartnerAPIError as exc: raise HTTPException(exc.status_code,exc.code)
    if body.content.cover and not body.content.cover.startswith('/profile/'):
        raise HTTPException(422,'cover requires trusted /profile/ upload path')
    if '..' in body.content.cover or any(c in body.content.cover for c in ('?', '#', '<', '>')): raise HTTPException(422,'invalid cover')
    if body.action in ('publish','update') and not body.target: raise HTTPException(422,'explicit targets required')
    from app.services.activity_media import validate_paths
    validate_paths(db,body.content.model_dump())
    try: return service.receive(db,body.model_dump())
    except IntegrityError:
        db.rollback();raise HTTPException(409,'concurrent request; retry identical request')

@router.get('/app/tiansui-activities')
def listing(offset:int=0,limit:int=20,user=Depends(app_user),db:Session=Depends(get_db)):
    if offset<0 or not 1<=limit<=100: raise HTTPException(422,'invalid pagination')
    rows=service.visible(db,int(user['id']))
    rows.sort(key=lambda r:(r['unread'],r['published_at']),reverse=True)
    rows=[{k:v for k,v in row.items() if k not in ('body','content_blocks','contact')} for row in rows]
    for row in rows:
        if row['status']=='withdrawn':
            row['summary']='';row['cover']=''
    return success({'eligible':bool(rows),'unread':sum(r['unread'] for r in rows),'items':rows[offset:offset+limit],'has_more':len(rows)>offset+limit})

@router.get('/app/tiansui-activities/{activity}')
def detail(activity:str,user=Depends(app_user),db:Session=Depends(get_db)):
    rows=service.visible(db,int(user['id']))
    item=next((r for r in rows if r['id']==activity),None)
    if not item: raise HTTPException(404,'not available')
    if item['status']=='withdrawn': return success({'id':activity,'status':'withdrawn'})
    return success(item)

@router.post('/app/tiansui-activities/{activity}/read')
def mark(activity:str,notice:int,user=Depends(app_user),db:Session=Depends(get_db)):
    owner=int(user['id']);rows=service.visible(db,owner)
    item=next((r for r in rows if r['id']==activity and r['notification_version']==notice and r['status']!='withdrawn'),None)
    if not item: raise HTTPException(404,'not available')
    exists=db.execute(select(service.reads).where(service.reads.c.owner==owner,service.reads.c.activity==activity,service.reads.c.notice==notice)).first()
    if not exists:
        try:
            with db.begin_nested(): db.execute(service.reads.insert().values(owner=owner,activity=activity,notice=notice))
        except IntegrityError: pass
    db.commit();return success({'read':True})

@router.post('/openapi/v1/tiansui/activity-media')
async def upload_activity_image(request:Request,db:Session=Depends(get_db)):
    try:identity.authenticate(request.headers.get('Authorization'))
    except PartnerAPIError as exc:raise HTTPException(exc.status_code,exc.code)
    if request.headers.get('Origin') or not settings.tiansui_activities_enabled:raise HTTPException(403,'activity scope disabled')
    service.init(db)
    try:identity.consume_rate(db,'activity-media:'+identity.PARTNER,20,datetime.utcnow())
    except PartnerAPIError as exc:raise HTTPException(exc.status_code,exc.code)
    from app.services.activity_media import upload,MAX_BYTES
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>MAX_BYTES:raise HTTPException(413,'image exceeds 5MiB')
    try:return upload(db,bytes(data),request.headers.get('Content-Type','').split(';')[0],request.headers.get('X-Request-ID',''))
    except IntegrityError:
        db.rollback();raise HTTPException(409,'concurrent upload; retry identical request')
