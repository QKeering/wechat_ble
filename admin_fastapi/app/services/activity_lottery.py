"""Finite coupon pool. Server-side draw, unique participation and atomic redemption."""
import secrets
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import MetaData, Table, Column, String, Integer, Text, UniqueConstraint, select

metadata = MetaData()
campaigns = Table('qkeer_activity', metadata,
    Column('id', String(64), primary_key=True), Column('title', String(120), nullable=False),
    Column('state', String(20), nullable=False), Column('start_time', String(40)),
    Column('end_time', String(40)), Column('redeem_end', String(40)),
    Column('rules', Text), Column('audience', String(20), nullable=False), mysql_engine='InnoDB')
targets = Table('qkeer_activity_target', metadata,
    Column('activity_id', String(64), primary_key=True), Column('user_id', Integer, primary_key=True), mysql_engine='InnoDB')
prizes = Table('qkeer_activity_prize', metadata,
    Column('id', String(64), primary_key=True), Column('activity_id', String(64), nullable=False),
    Column('name', String(120), nullable=False), Column('amount_yuan', Integer, nullable=False),
    Column('initial_stock', Integer, nullable=False), Column('remaining', Integer, nullable=False), mysql_engine='InnoDB')
orders = Table('qkeer_activity_order', metadata,
    Column('id', String(64), primary_key=True), Column('activity_id', String(64), nullable=False),
    Column('user_id', Integer, nullable=False), Column('prize_id', String(64), nullable=False),
    Column('prize_name', String(120), nullable=False), Column('amount_yuan', Integer, nullable=False),
    Column('code', String(64), nullable=False, unique=True), Column('state', String(20), nullable=False),
    Column('created_at', String(40), nullable=False), Column('redeemed_at', String(40)),
    Column('redeemed_by', String(120)),
    UniqueConstraint('activity_id', 'user_id', name='uq_qkeer_activity_user'), mysql_engine='InnoDB')

def now():
    return datetime.now(timezone.utc)

def clock(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except (ValueError, TypeError):
        raise HTTPException(422, '活动时间格式不正确') from None
    if parsed.tzinfo is None:
        raise HTTPException(422, '活动时间必须包含时区')
    return parsed.astimezone(timezone.utc)

def permitted(db, campaign, owner):
    return campaign['audience'] == 'all' or bool(db.execute(select(targets.c.user_id).where(
        targets.c.activity_id == campaign['id'], targets.c.user_id == owner)).first())

def draw(db, activity_id, owner):
    # Lock campaign first: all concurrent draws serialize through one pool.
    campaign = db.execute(select(campaigns).where(campaigns.c.id == activity_id).with_for_update()).mappings().first()
    if not campaign:
        raise HTTPException(404, '活动不可用')
    old = db.execute(select(orders).where(orders.c.activity_id == activity_id, orders.c.user_id == owner)).mappings().first()
    if old:
        return dict(old)
    if campaign['state'] != 'published' or not permitted(db, campaign, owner):
        raise HTTPException(404, '活动不可用')
    if (campaign['start_time'] and now() < clock(campaign['start_time'])) or (campaign['end_time'] and now() >= clock(campaign['end_time'])):
        raise HTTPException(409, '活动尚未开始或已结束')
    pool = db.execute(select(prizes).where(prizes.c.activity_id == activity_id,
        prizes.c.remaining > 0).order_by(prizes.c.id).with_for_update()).mappings().all()
    total = sum(p['remaining'] for p in pool)
    if total <= 0:
        raise HTTPException(409, '优惠券已发完')
    position = secrets.randbelow(total)
    for prize in pool:
        position -= prize['remaining']
        if position < 0:
            break
    changed = db.execute(prizes.update().where(prizes.c.id == prize['id'], prizes.c.remaining > 0)
        .values(remaining=prizes.c.remaining - 1))
    if changed.rowcount != 1:
        raise HTTPException(409, '请重新查询抽奖结果')
    order = dict(id=uuid4().hex, activity_id=activity_id, user_id=owner,
        prize_id=prize['id'], prize_name=prize['name'], amount_yuan=prize['amount_yuan'],
        code=secrets.token_hex(16).upper(), state='pending', created_at=now().isoformat())
    db.execute(orders.insert().values(**order))
    if total == 1:
        db.execute(campaigns.update().where(campaigns.c.id == activity_id).values(state='ended'))
    db.commit()
    return order

def redeem(db, code, operator):
    order = db.execute(select(orders).where(orders.c.code == code).with_for_update()).mappings().first()
    if not order:
        raise HTTPException(404, '兑换记录不存在')
    if order['state'] != 'pending':
        raise HTTPException(409, '该记录已核销或已失效')
    campaign = db.execute(select(campaigns).where(campaigns.c.id == order['activity_id'])).mappings().one()
    if campaign['redeem_end'] and now() >= clock(campaign['redeem_end']):
        raise HTTPException(409, '已超过兑换有效期')
    changed = db.execute(orders.update().where(orders.c.id == order['id'], orders.c.state == 'pending')
        .values(state='redeemed', redeemed_at=now().isoformat(), redeemed_by=str(operator)))
    if changed.rowcount != 1:
        raise HTTPException(409, '该记录已被核销')
    db.commit()
    return {'id': order['id'], 'state': 'redeemed'}
