import json
from uuid import uuid4
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.api.app import app_user
from app.core.responses import success
from app.core.security import decode_java_token, strip_token
from app.core.config import settings
from app.db.session import get_db
from app.services import activity_lottery as service, tiansui_activities as partner

router = APIRouter()
POOL = [(1500,4),(1600,6),(1700,12),(1800,20),(1900,120),(2000,120),(2100,20)]
def init(db): service.metadata.create_all(db.get_bind(), checkfirst=True)
def actor(request):
    # /admin middleware validates the live admin session before this route.
    return str(decode_java_token(strip_token(request.headers.get('Authorization') or request.headers.get('token'))) .get('sub') or 'admin')
def view(db, row, owner):
    pool = [dict(p) for p in db.execute(select(service.prizes).where(service.prizes.c.activity_id==row['id']).order_by(service.prizes.c.amount_yuan)).mappings()]
    order = db.execute(select(service.orders).where(service.orders.c.activity_id==row['id'],service.orders.c.user_id==owner)).mappings().first()
    remaining = sum(p['remaining'] for p in pool)
    status = 'ended' if row['state']!='published' or not remaining or (row['end_time'] and service.now()>=service.clock(row['end_time'])) else 'upcoming' if row['start_time'] and service.now()<service.clock(row['start_time']) else 'ongoing'
    return {**dict(row),'provider':'qkeer','kind':'lottery','summary':row['rules'],'status':status,
            'remaining':remaining,'prizes':pool,'order':dict(order) if order else None,'unread':False,
            'entry_path':'/pagesA/mines/activity-lottery?id='+row['id']}

@router.get('/app/activities')
def listing(offset:int=0,limit:int=20,user=Depends(app_user),db:Session=Depends(get_db)):
    if offset<0 or not 1<=limit<=100: raise HTTPException(422,'invalid pagination')
    init(db);owner=int(user['id'])
    rows=[{**r,'provider':'tiansui','kind':'content'} for r in partner.visible(db,owner)]
    for row in db.execute(select(service.campaigns).where(service.campaigns.c.state.in_(['published','ended']))).mappings():
        if service.permitted(db,row,owner): rows.append(view(db,row,owner))
    rows.sort(key=lambda r:(r.get('status')=='ongoing',r.get('unread',False),r['id']),reverse=True)
    return success({'eligible':bool(rows),'unread':sum(bool(r.get('unread')) for r in rows),'items':rows[offset:offset+limit],'has_more':len(rows)>offset+limit})

@router.get('/app/activity-lottery/{key}')
def detail(key:str,user=Depends(app_user),db:Session=Depends(get_db)):
    init(db);owner=int(user['id']);row=db.execute(select(service.campaigns).where(service.campaigns.c.id==key)).mappings().first()
    order=db.execute(select(service.orders.c.id).where(service.orders.c.activity_id==key,service.orders.c.user_id==owner)).first()
    if not row or row['state']=='draft' or (not service.permitted(db,row,owner) and not order):raise HTTPException(404,'活动不可用')
    return success(view(db,row,owner))

@router.post('/app/activity-lottery/{key}/draw')
def draw(key:str,user=Depends(app_user),db:Session=Depends(get_db)):
    init(db)
    try:return success(service.draw(db,key,int(user['id'])))
    except Exception:db.rollback();raise

class Create(BaseModel):
    title:str=Field(default='轻客幸运转盘',min_length=1,max_length=120)
    rules:str=Field(min_length=1,max_length=5000)
    audience:str='all'
    users:list[int]=Field(default_factory=list,max_length=1000)
    start_time:str|None=None
    end_time:str|None=None
    redeem_end:str|None=None

@router.get('/admin/qkeer-activities')
def admin_list(request:Request,db:Session=Depends(get_db)):
    actor(request);init(db)
    return success([dict(r) for r in db.execute(select(service.campaigns)).mappings()])

@router.post('/admin/qkeer-activities')
def create(body:Create,request:Request,db:Session=Depends(get_db)):
    actor(request);init(db)
    if not body.title.strip() or not body.rules.strip() or any(uid<=0 for uid in body.users):raise HTTPException(422,'请填写有效的活动内容与用户ID')
    if body.audience not in ('all','targeted') or (body.audience=='targeted' and not body.users):raise HTTPException(422,'请配置活动权限')
    for t in [body.start_time,body.end_time,body.redeem_end]:
        if t:service.clock(t)
    if body.start_time and body.end_time and service.clock(body.start_time)>=service.clock(body.end_time):raise HTTPException(422,'结束时间必须晚于开始时间')
    key=uuid4().hex
    db.execute(service.campaigns.insert().values(id=key,title=body.title,state='draft',rules=body.rules,audience=body.audience,start_time=body.start_time,end_time=body.end_time,redeem_end=body.redeem_end))
    for uid in set(body.users):db.execute(service.targets.insert().values(activity_id=key,user_id=uid))
    for amount,stock in POOL:db.execute(service.prizes.insert().values(id=uuid4().hex,activity_id=key,name=f'{amount}元优惠券',amount_yuan=amount,initial_stock=stock,remaining=stock))
    db.commit();return success({'id':key})

class State(BaseModel):
    state:str
@router.post('/admin/qkeer-activities/{key}/state')
def state(key:str,body:State,request:Request,db:Session=Depends(get_db)):
    actor(request);init(db)
    if body.state not in ('published','ended','withdrawn'):raise HTTPException(422,'invalid state')
    row=db.execute(select(service.campaigns).where(service.campaigns.c.id==key).with_for_update()).mappings().first()
    if not row:raise HTTPException(404,'活动不存在')
    if body.state=='published' and row['state']!='draft':raise HTTPException(409,'仅草稿可发布，已结束活动不能重新开放')
    db.execute(service.campaigns.update().where(service.campaigns.c.id==key).values(state=body.state));db.commit();return success()

@router.get('/admin/qkeer-activities/{key}/orders')
def admin_orders(key:str,request:Request,offset:int=0,limit:int=50,db:Session=Depends(get_db)):
    actor(request);init(db)
    if offset<0 or not 1<=limit<=200:raise HTTPException(422,'invalid pagination')
    rows=[dict(r) for r in db.execute(select(service.orders).where(service.orders.c.activity_id==key).order_by(service.orders.c.created_at.desc()).offset(offset).limit(limit)).mappings()]
    return success(rows)

class Redeem(BaseModel):
    code:str=Field(min_length=32,max_length=32,pattern='^[A-F0-9]+$')
@router.get('/admin/qkeer-activities/redemption-preview')
def preview(code:str,request:Request,db:Session=Depends(get_db)):
    actor(request);init(db)
    row=db.execute(select(service.orders).where(service.orders.c.code==code)).mappings().first()
    if not row:raise HTTPException(404,'兑换记录不存在')
    return success(dict(row))
@router.post('/admin/qkeer-activities/redeem')
def redeem(body:Redeem,request:Request,db:Session=Depends(get_db)):
    init(db)
    try:return success(service.redeem(db,body.code,actor(request)))
    except Exception:db.rollback();raise

@router.get('/admin/qkeer-activities/{key}/qrcode')
def qrcode(key:str,request:Request,db:Session=Depends(get_db)):
    import base64
    import urllib.request
    import urllib.parse
    actor(request);init(db)
    if not db.execute(select(service.campaigns.c.id).where(service.campaigns.c.id==key)).first():raise HTTPException(404,'活动不存在')
    if not settings.wx_miniapp_appid or not settings.wx_miniapp_secret:raise HTTPException(409,'请先配置小程序AppID与密钥')
    try:
        query=urllib.parse.urlencode({'grant_type':'client_credential','appid':settings.wx_miniapp_appid,'secret':settings.wx_miniapp_secret})
        with urllib.request.urlopen('https://api.weixin.qq.com/cgi-bin/token?'+query,timeout=15) as response:token=json.load(response).get('access_token')
        if not token:raise ValueError('token unavailable')
        payload=json.dumps({'scene':key,'page':'pagesA/mines/activity-lottery','check_path':True,'env_version':'release','width':430}).encode()
        req=urllib.request.Request('https://api.weixin.qq.com/wxa/getwxacodeunlimit?access_token='+urllib.parse.quote(token),data=payload,headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=20) as response:picture=response.read(2*1024*1024)
        if not picture.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('code unavailable')
        return success({'image':'data:image/png;base64,'+base64.b64encode(picture).decode()})
    except Exception:raise HTTPException(502,'小程序码生成失败，请确认正式版已包含抽奖页面及微信接口配置正确') from None
