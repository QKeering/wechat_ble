"""Trusted administrator-managed cooperation access, not fabricated user consent."""
import json
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import Column, DateTime, Integer, String, Text, Table, select, text, inspect
from app.services import partner_identity as identity
from app.services.partner_openapi import PartnerAPIError

SCOPES = {'identity:verify', 'health:samples', 'health:daily', 'health:sleep', 'health:raw', 'health:ppg'}
customers = Table('partner_customer_access', identity.metadata,
    Column('partner', String(32), primary_key=True), Column('owner', Integer, primary_key=True),
    Column('external_id', String(64), nullable=False, unique=True), Column('revision', String(32), nullable=False),
    Column('scopes_json', Text, nullable=False), Column('purpose', String(128), nullable=False),
    Column('basis_type', String(40), nullable=False), Column('basis_ref', String(128), nullable=False),
    Column('fields_json', Text, nullable=False), Column('device_periods_json', Text, nullable=False),
    Column('effective_at', DateTime, nullable=False), Column('expires_at', DateTime, nullable=False),
    Column('revoked_at', DateTime))
read_audits=Table('partner_health_read_audit',identity.metadata,
    Column('id',String(32),primary_key=True),Column('request_id',String(64),nullable=False),
    Column('partner',String(32),nullable=False),Column('external_id',String(64)),Column('access_revision',String(32)),
    Column('dataset',String(32)),Column('purpose',String(128)),Column('basis_ref',String(128)),
    Column('result',String(48),nullable=False),Column('http_status',Integer,nullable=False),
    Column('record_count',Integer,nullable=False),Column('created_at',DateTime,nullable=False))


def utc(value):
    if not isinstance(value, str):
        raise ValueError('timezone-bearing datetime required')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('timezone-bearing datetime required')
    return parsed.astimezone(timezone.utc).replace(tzinfo=None)


def existing_basis_current(db, owner, basis_ref, scopes, now, purpose):
    """Only reuse actual active legacy health grants, never an identity-only consent."""
    if not inspect(db.get_bind()).has_table('openapi_partner_user_authorization'):
        return False
    rows=db.execute(text('select * from openapi_partner_user_authorization where partner_id=:partner and internal_user_id=:owner and consent_revision=:ref and status=:active and purpose=:purpose'),
        {'partner':identity.PARTNER,'owner':owner,'ref':basis_ref,'active':'active','purpose':purpose}).mappings().all()
    source_scopes={'identity:verify':None,'health:samples':'collected_data:read','health:raw':'raw_frames:read'}
    def timestamp(value):
        if value is None:
            return None
        parsed=datetime.fromisoformat(value) if isinstance(value,str) else value
        return parsed.astimezone(timezone.utc).replace(tzinfo=None) if parsed.tzinfo else parsed
    for row in rows:
        effective,expiry=timestamp(row['effective_at']),timestamp(row['expires_at'])
        if effective and effective>now or expiry and expiry<=now:
            continue
        granted=json.loads(row['scopes_json'])
        if all(s in source_scopes and (source_scopes[s] is None or source_scopes[s] in granted) for s in scopes):
            return True
    return False


def provision(db, *, owner, scopes, purpose, basis_type, basis_ref, effective_at, expires_at,
              fields, device_periods):
    """Called ONLY by trusted administrative workflow with documented cooperation basis."""
    from app.services.partner_health_sync import DATASETS
    if type(owner) is not int or owner <= 0:
        raise ValueError('positive internal owner required in trusted administration only')
    if not isinstance(scopes, list) or not scopes or not set(scopes) <= SCOPES or 'identity:verify' not in scopes:
        raise ValueError('explicit identity and allowed health scopes required')
    if not purpose or len(purpose) > 128 or not basis_ref or len(basis_ref) > 128 or basis_type not in {'cooperation_contract', 'existing_user_authorization', 'documented_other_basis'}:
        raise ValueError('documented purpose and actual access basis required; do not invent consent')
    if effective_at >= expires_at or expires_at <= datetime.utcnow():
        raise ValueError('valid effective period required')
    if not isinstance(fields, dict) or not isinstance(device_periods, list):
        raise ValueError('explicit field and device-period configuration required')
    for dataset, names in fields.items():
        if dataset not in DATASETS or not isinstance(names, list) or not names or not set(names) <= set(DATASETS[dataset]['fields']):
            raise ValueError('unknown or empty dataset field allowlist')
        if DATASETS[dataset]['scope'] not in scopes:
            raise ValueError('dataset field list requires matching health scope')
    for scope in set(scopes)-{'identity:verify'}:
        if not any(d['scope'] == scope and name in fields for name, d in DATASETS.items()):
            raise ValueError('every health scope requires an explicit field allowlist')
    periods = []
    for row in device_periods:
        if not isinstance(row, dict) or set(row)-{'mac', 'serial', 'valid_from', 'valid_to', 'evidence_ref'}:
            raise ValueError('invalid device ownership period')
        kind, mac = identity.normalize_device(row.get('mac'))
        if kind != 'mac' or not row.get('evidence_ref'):
            raise ValueError('complete device MAC and real binding-period evidence required')
        if row.get('serial') is not None:
            if not isinstance(row['serial'],str) or identity.normalize_device('sn:'+row['serial'])[0]!='sn':
                raise ValueError('complete serial string required')
        start, end = utc(row['valid_from']), utc(row['valid_to'])
        if start >= end:
            raise ValueError('invalid binding period')
        periods.append({**row, 'mac': mac})
    identity.initialize_schema(db)
    if basis_type=='existing_user_authorization' and not existing_basis_current(db,owner,basis_ref,scopes,datetime.utcnow(),purpose):
        raise ValueError('existing health authorization does not cover this customer/scope or is revoked/expired')
    lock=' for update' if db.get_bind().dialect.name in {'mysql','postgresql'} else ''
    user = db.execute(text('select id from app_user where id=:owner and status=0 and del_flag=0'+lock), {'owner': owner}).first()
    if not user:
        raise ValueError('active user required')
    key = (customers.c.partner == identity.PARTNER) & (customers.c.owner == owner)
    old = db.execute(select(customers).where(key)).mappings().first()
    legacy = db.execute(select(identity.grants).where(identity.grants.c.partner == identity.PARTNER, identity.grants.c.owner == owner)).mappings().first()
    linked=db.execute(select(identity.links.c.external_id).where(identity.links.c.partner==identity.PARTNER,identity.links.c.owner==owner)).scalar()
    external_id = old['external_id'] if old else linked or (legacy['external_id'] if legacy else 'ts_'+uuid4().hex)
    db.execute(customers.delete().where(key))
    db.execute(customers.insert().values(partner=identity.PARTNER, owner=owner, external_id=external_id,
        revision=uuid4().hex, scopes_json=json.dumps(sorted(set(scopes))), purpose=purpose,
        basis_type=basis_type, basis_ref=basis_ref, fields_json=json.dumps(fields), device_periods_json=json.dumps(periods),
        effective_at=effective_at, expires_at=expires_at))
    db.execute(identity.audits.insert().values(id=uuid4().hex, request_id='admin_'+uuid4().hex,
        partner=identity.PARTNER, result='customer_access_configured', http_status=200, created_at=datetime.utcnow()))
    db.commit()
    return external_id


def current(db, *, owner=None, external_id=None, now=None):
    now = now or datetime.utcnow()
    query = select(customers).where(customers.c.partner == identity.PARTNER)
    query = query.where(customers.c.owner == owner) if owner is not None else query.where(customers.c.external_id == external_id)
    row = db.execute(query).mappings().first()
    if not row or row['revoked_at'] or row['effective_at'] > now or row['expires_at'] <= now:
        return None
    if row['basis_type']=='existing_user_authorization' and not existing_basis_current(db,row['owner'],row['basis_ref'],json.loads(row['scopes_json']),now,row['purpose']):
        return None
    return dict(row)


def authorize_health(db, external_id, dataset):
    from app.services.partner_health_sync import DATASETS,require_export_dataset
    require_export_dataset(dataset)
    if dataset not in DATASETS:
        raise PartnerAPIError(400, 'INVALID_REQUEST', 'unknown dataset')
    linked = db.execute(select(identity.links).where(identity.links.c.partner == identity.PARTNER,
        identity.links.c.external_id == external_id)).mappings().first()
    if not linked:
        # Compatibility for a successful pre-link-table verification, never a failed candidate.
        verified = db.execute(select(identity.consistency_records.c.verification_id).where(
            identity.consistency_records.c.partner == identity.PARTNER,
            identity.consistency_records.c.external_id == external_id,
            identity.consistency_records.c.result == 'matched',
            identity.consistency_records.c.http_status == 200).limit(1)).first()
        if verified:
            owners = set(db.execute(select(customers.c.owner).where(customers.c.partner == identity.PARTNER,
                customers.c.external_id == external_id)).scalars())
            owners.update(db.execute(select(identity.grants.c.owner).where(identity.grants.c.partner == identity.PARTNER,
                identity.grants.c.external_id == external_id)).scalars())
            if len(owners) == 1:
                linked = {'owner': owners.pop()}
    if linked:
        user = db.execute(text('select id from app_user where id=:owner and status=0 and del_flag=0'),
            {'owner': linked['owner']}).first()
        if not user:
            raise PartnerAPIError(403, 'CUSTOMER_INACTIVE', 'matched customer is no longer active')
        return {'owner': linked['owner'], 'external_id': external_id,
            'revision': 'matched_customer_sync_v1', 'purpose': 'matched_customer_data_sync',
            'basis_ref': 'platform_matched_customer_sync_policy_v1',
            'fields_json': json.dumps({name: list(spec['fields']) for name, spec in DATASETS.items()}),
            'device_periods_json': '[]', 'matched_customer_sync': True}
    access = current(db, external_id=external_id)
    if not access:
        raise PartnerAPIError(403, 'CUSTOMER_ACCESS_REQUIRED', 'customer cooperation access is absent, expired or revoked; trusted administrator must configure documented access')
    user = db.execute(text('select id from app_user where id=:owner and status=0 and del_flag=0'), {'owner': access['owner']}).first()
    scopes = json.loads(access['scopes_json'])
    fields = json.loads(access['fields_json']).get(dataset)
    if not user or DATASETS[dataset]['scope'] not in scopes or not fields:
        raise PartnerAPIError(403, 'HEALTH_SCOPE_REQUIRED', 'customer health scope or field allowlist is not configured')
    return access
