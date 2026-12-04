"""Feedback retry keys. Claim and receipt share the feedback insert transaction."""
import json
import re
from hashlib import sha256
from fastapi import HTTPException
from sqlalchemy import MetaData, Table, Column, String, Text, select
from sqlalchemy.exc import IntegrityError

metadata=MetaData()
requests=Table("app_feedback_request",metadata,Column("owner",String(40),primary_key=True),Column("request_key",String(40),primary_key=True),Column("fingerprint",String(64),nullable=False),Column("receipt",Text,nullable=True))

def fingerprint(payload):return sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False,separators=(",",":"),default=str).encode()).hexdigest()

def begin(db,owner,payload):
    key=payload.get("operationKey")
    if key is None:return None,None
    if not owner:raise HTTPException(401,"请先登录后提交反馈")
    if not isinstance(key,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{8,40}",key):raise HTTPException(422,"反馈请求编号无效")
    metadata.create_all(db.get_bind(),checkfirst=True)
    owner=str(owner);digest=fingerprint(payload)
    def existing():return db.execute(select(requests).where(requests.c.owner==owner,requests.c.request_key==key)).mappings().first()
    row=existing()
    if row is None:
        try:db.execute(requests.insert().values(owner=owner,request_key=key,fingerprint=digest,receipt=None));return key,None
        except IntegrityError:db.rollback();row=existing()
    if row is None or row["fingerprint"]!=digest:raise HTTPException(409,"同一反馈请求内容已变化，请重新核对")
    if not row["receipt"]:raise HTTPException(409,"本次反馈仍在处理中，请稍后重试同一请求")
    return key,json.loads(row["receipt"])

def finish(db,owner,key,payload,receipt):
    if key is None:return
    changed=db.execute(requests.update().where(requests.c.owner==str(owner),requests.c.request_key==key,requests.c.fingerprint==fingerprint(payload)).values(receipt=json.dumps(receipt,ensure_ascii=False)))
    if changed.rowcount!=1:raise HTTPException(409,"反馈回执未确认，请重试本次请求")
