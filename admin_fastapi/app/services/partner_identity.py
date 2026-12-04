"""Tiansui identity-only lookup. No public provisioning or health-data permission."""
import hashlib
import hmac
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import Column, Integer, MetaData, String, Table, DateTime, select, text
from sqlalchemy.exc import IntegrityError
from app.core.config import settings
from app.services.partner_openapi import PartnerAPIError

PARTNER = 'tiansui'
PURPOSE = 'crm_identity_verification'
metadata = MetaData()
phones = Table('partner_identity_phone_proof', metadata,
    Column('owner', Integer, primary_key=True), Column('phone_hash', String(64), nullable=False),
    Column('evidence_ref', String(128), nullable=False), Column('verified_at', DateTime, nullable=False),
    Column('expires_at', DateTime, nullable=False), Column('revoked_at', DateTime))
grants = Table('partner_identity_grant', metadata,
    Column('partner', String(32), primary_key=True), Column('owner', Integer, primary_key=True),
    Column('external_id', String(64), nullable=False, unique=True), Column('purpose', String(64), nullable=False),
    Column('consent_ref', String(128), nullable=False), Column('effective_at', DateTime, nullable=False),
    Column('expires_at', DateTime, nullable=False), Column('revoked_at', DateTime))
rates = Table('partner_identity_rate', metadata,
    Column('bucket', String(128), primary_key=True), Column('window', Integer, primary_key=True),
    Column('count', Integer, nullable=False))
audits = Table('partner_identity_audit', metadata,
    Column('id', String(32), primary_key=True), Column('request_id', String(64), nullable=False),
    Column('partner', String(32), nullable=False), Column('result', String(40), nullable=False),
    Column('http_status', Integer, nullable=False), Column('created_at', DateTime, nullable=False))
consistency_records = Table('partner_identity_consistency_record', metadata,
    Column('verification_id', String(40), primary_key=True), Column('request_id', String(64), nullable=False),
    Column('partner', String(32), nullable=False), Column('match_method', String(24), nullable=False),
    Column('verification_kind', String(32), nullable=False), Column('result', String(40), nullable=False),
    Column('http_status', Integer, nullable=False), Column('external_id', String(64)),
    Column('created_at', DateTime, nullable=False))


links = Table('partner_identity_link', metadata,
    Column('partner', String(32), primary_key=True), Column('owner', Integer, primary_key=True),
    Column('external_id', String(64), nullable=False, unique=True), Column('created_at', DateTime, nullable=False))


def initialize_schema(db):
    from app.services import partner_customer_access  # register cooperation tables before DDL
    metadata.create_all(db.get_bind(), checkfirst=True)


def digest_phone(phone):
    secret = settings.partner_identity_hash_secret
    if len(secret) < 32:
        raise PartnerAPIError(503, 'SERVICE_UNAVAILABLE', 'identity proof security is not configured')
    return hmac.new(secret.encode(), ('phone-proof:'+phone).encode(), hashlib.sha256).hexdigest()


def normalize_phone(value):
    if not isinstance(value, str):
        raise PartnerAPIError(400, 'INVALID_REQUEST', 'phone must be a string')
    value = value.strip()
    if value.startswith('+86'):
        value = value[3:]
    if not re.fullmatch(r'1[3-9][0-9]{9}', value):
        raise PartnerAPIError(400, 'INVALID_REQUEST', 'phone must be a complete mainland mobile number')
    return value


def normalize_device(value):
    if not isinstance(value, str):
        raise PartnerAPIError(400, 'INVALID_REQUEST', 'device_id must be a string')
    value = value.strip()
    # Explicit prefixes disambiguate numeric database IDs from serial numbers.
    if value.startswith('id:') and re.fullmatch(r'id:[1-9][0-9]{0,18}', value):
        return 'id', int(value[3:])
    if re.fullmatch(r'(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}|[0-9a-fA-F]{12}', value):
        mac=value.replace(':', '').replace('-', '').lower()
        if mac in {'000000000000','ffffffffffff'}:
            raise PartnerAPIError(400,'INVALID_REQUEST','placeholder MAC is not a stable device identifier')
        return 'mac', mac
    serial = value[3:] if value.startswith('sn:') else value
    if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{7,63}', serial) and (value.startswith('sn:') or not re.fullmatch(r'[0-9]+', serial)):
        return 'sn', serial
    raise PartnerAPIError(400, 'INVALID_REQUEST', 'use a complete MAC, serial number, or id:<stable device ID>')


def authenticate(header):
    configured = settings.tiansui_identity_token_sha256
    if not re.fullmatch(r'[0-9a-f]{64}', configured or ''):
        raise PartnerAPIError(503, 'SERVICE_UNAVAILABLE', 'partner identity credential is not configured')
    if not isinstance(header, str) or not header.startswith('Bearer '):
        raise PartnerAPIError(401, 'INVALID_CREDENTIAL', 'partner service credential required')
    token = header[7:]
    if not 32 <= len(token) <= 512 or not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), configured):
        raise PartnerAPIError(401, 'INVALID_CREDENTIAL', 'invalid partner service credential')
    if settings.tiansui_identity_scope != PURPOSE:
        raise PartnerAPIError(403, 'SCOPE_FORBIDDEN', 'partner identity purpose is not enabled')


def consume_rate(db, bucket, limit, now):
    window = int(now.replace(tzinfo=timezone.utc).timestamp()) // 60
    key = (rates.c.bucket == bucket) & (rates.c.window == window)
    # Insert in a savepoint; an existing cross-worker bucket must not reset its count.
    try:
        with db.begin_nested():
            db.execute(rates.insert().values(bucket=bucket, window=window, count=0))
    except IntegrityError:
        pass
    changed = db.execute(rates.update().where(key, rates.c.count < limit).values(count=rates.c.count+1))
    db.execute(rates.delete().where(rates.c.window < window-2))
    db.commit()
    if changed.rowcount != 1:
        raise PartnerAPIError(429, 'RATE_LIMITED', 'verification rate limit reached', retry_after=60)


def record_phone_proof(db, owner, phone, evidence_ref, expires_at):
    """Trusted back-office adapter only: reference must identify real SMS/WeChat proof."""
    phone = normalize_phone(phone)
    now = datetime.utcnow()
    if not evidence_ref or expires_at <= now:
        raise ValueError('real phone verification evidence and future expiry required')
    initialize_schema(db)
    db.execute(phones.delete().where(phones.c.owner == owner))
    db.execute(phones.insert().values(owner=owner, phone_hash=digest_phone(phone), evidence_ref=evidence_ref,
                                     verified_at=now, expires_at=expires_at))
    db.commit()


def record_identity_grant(db, owner, consent_ref, expires_at):
    """Only after real user consent; never called by CRM matching or a public grant route."""
    now = datetime.utcnow()
    if not consent_ref or expires_at <= now:
        raise ValueError('real identity-sharing consent and future expiry required')
    initialize_schema(db)
    key = (grants.c.owner == owner) & (grants.c.partner == PARTNER)
    existing = db.execute(select(grants).where(key)).mappings().first()
    external_id = existing['external_id'] if existing else 'ts_'+uuid4().hex
    db.execute(grants.delete().where(key))
    db.execute(grants.insert().values(partner=PARTNER, owner=owner, external_id=external_id,
        purpose=PURPOSE, consent_ref=consent_ref, effective_at=now, expires_at=expires_at))
    db.commit()


def match(db, payload, now):
    if not isinstance(payload, dict) or set(payload)-{'phone', 'device_id', 'request_id'}:
        raise PartnerAPIError(400, 'INVALID_REQUEST', 'unknown or invalid request fields')
    request_id = payload.get('request_id')
    if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,64}', request_id):
        raise PartnerAPIError(400, 'INVALID_REQUEST', 'request_id must be 8-64 safe characters')
    # CRM currently sends the unused optional field as an empty string.
    present = lambda key: key in payload and not (isinstance(payload[key], str) and not payload[key].strip())
    phone = normalize_phone(payload['phone']) if present('phone') else None
    device = normalize_device(payload['device_id']) if present('device_id') else None
    if not phone and not device:
        raise PartnerAPIError(400, 'INVALID_REQUEST', 'phone or device_id is required')
    def result(status, user_id=None, reason=None):
        body = {'status': status, 'authorized': status == 'matched', 'request_id': request_id,
                'match_method': 'phone_and_device' if phone and device else 'phone' if phone else 'device'}
        if user_id:
            body['user_id'] = user_id
        if reason:
            body['reason'] = reason
            body['next_action'] = 'Contact the trusted QKeer cooperation administrator; no client confirmation page is required.'
        return body
    phone_rows = db.execute(text('select id,phone,status,del_flag from app_user where phone=:phone and status=0 and del_flag=0'), {'phone': phone}).mappings().all() if phone else None
    if phone_rows is not None:
        phone_rows = [r for r in phone_rows if r['phone'] == phone]
    if phone_rows is not None and len(phone_rows) > 1:
        return result('ambiguous')
    device_rows = None
    if device:
        kind, value = device
        expression = "lower(replace(replace(mac,':',''),'-',''))" if kind == 'mac' else kind
        device_rows = db.execute(text(f'select id,user_id,del_flag,sn,mac from device where {expression}=:value'), {'value': value}).mappings().all()
        if kind == 'sn':
            device_rows = [r for r in device_rows if r['sn'] == value]
        if len(device_rows) > 1:
            return result('ambiguous')
    if phone_rows is not None and not phone_rows or device_rows is not None and not device_rows:
        return result('not_found')
    phone_owner = phone_rows[0]['id'] if phone_rows else None
    device_owner = device_rows[0]['user_id'] if device_rows else None
    if phone_rows and device_rows and phone_owner != device_owner:
        return result('conflict')
    if device_rows and (device_rows[0]['del_flag'] != 0 or not device_owner):
        return result('not_found')
    if device_rows:
        count = db.execute(text('select count(*) from device where user_id=:owner and del_flag=0'), {'owner': device_owner}).scalar()
        if count != 1:
            return result('ambiguous')
    owner = phone_owner or device_owner
    user = db.execute(text('select id,status,del_flag from app_user where id=:owner'), {'owner': owner}).mappings().first()
    if not user or user['status'] != 0 or user['del_flag'] != 0:
        return result('not_found')
    # Record consistency only. No SMS proof or user-consent assertion is made here.
    from app.services.partner_customer_access import current, customers
    key=(links.c.partner==PARTNER)&(links.c.owner==owner)
    linked=db.execute(select(links).where(key)).mappings().first()
    if linked:
        external_id=linked['external_id']
    else:
        configured=db.execute(select(customers.c.external_id).where(customers.c.partner==PARTNER,customers.c.owner==owner)).scalar()
        legacy=db.execute(select(grants.c.external_id).where(grants.c.partner==PARTNER,grants.c.owner==owner)).scalar()
        external_id=configured or legacy or 'ts_'+uuid4().hex
        try:
            with db.begin_nested():
                db.execute(links.insert().values(partner=PARTNER,owner=owner,external_id=external_id,created_at=now))
        except IntegrityError:
            external_id=db.execute(select(links.c.external_id).where(key)).scalar_one()
    body=result('matched',external_id)
    body['access_basis']='record_consistency_identity_link'
    from app.services.partner_customer_access import SCOPES
    body['health_scopes']=sorted(SCOPES-{'identity:verify'})
    return body
