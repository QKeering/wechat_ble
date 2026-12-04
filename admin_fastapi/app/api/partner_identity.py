"""Server-to-server, identity-only verification; flat CRM response contract."""
import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.core.config import settings
from app.db.session import get_db
from app.services import partner_identity as service
from app.services.partner_openapi import PartnerAPIError

router = APIRouter(prefix='/openapi/v1/tiansui', tags=['partner-identity'])
logger = logging.getLogger('qkeer.partner_identity')
# Dedicated diagnostics survive server logging configurations that discard child loggers.
from pathlib import Path
from logging.handlers import RotatingFileHandler
_sync_log_path=Path(__file__).resolve().parents[2]/'logs'/'partner_health_sync.log'
_sync_log_path.parent.mkdir(parents=True,exist_ok=True)
if not any(isinstance(h,RotatingFileHandler) and h.baseFilename==str(_sync_log_path) for h in logger.handlers):
    _sync_handler=RotatingFileHandler(_sync_log_path,maxBytes=2*1024*1024,backupCount=2,encoding='utf-8')
    _sync_handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'))
    logger.addHandler(_sync_handler)
logger.setLevel(logging.INFO)
logger.info('partner_health_sync_diagnostics_ready version=20261129-file-v1')




@router.post('/verify-user')
async def verify_user(request: Request, db: Session = Depends(get_db)):
    request_id, status, code = 'iv_'+uuid4().hex, 503, 'SERVICE_UNAVAILABLE'
    verification_id, match_method = 'cv_'+uuid4().hex, 'not_evaluated'
    now = datetime.utcnow()
    headers = {'Cache-Control': 'no-store'}
    try:
        # Disabled by default, and never accepts ordinary application tokens.
        if not settings.tiansui_identity_token_sha256:
            raise PartnerAPIError(503, 'SERVICE_UNAVAILABLE', 'partner identity verification is not configured')
        service.initialize_schema(db)
        address = request.client.host if request.client else 'unknown'
        bucket = 'ip:'+hashlib.sha256(address.encode()).hexdigest()
        service.consume_rate(db, bucket, 30, now)
        service.authenticate(request.headers.get('Authorization'))
        if request.headers.get('Origin'):
            raise PartnerAPIError(403, 'SCOPE_FORBIDDEN', 'server-to-server verification only')
        service.consume_rate(db, 'partner:'+service.PARTNER, 60, now)
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 2048:
                raise PartnerAPIError(400, 'INVALID_REQUEST', 'request body is too large')
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            raise PartnerAPIError(400, 'INVALID_REQUEST', 'request body must be JSON')
        if isinstance(payload,dict) and isinstance(payload.get('request_id'),str) and re.fullmatch(r'[A-Za-z0-9_-]{8,64}',payload['request_id']):
            request_id=payload['request_id']
        result = service.match(db, payload, now)
        match_method=result['match_method']
        request_id = result['request_id']
        status, code = 200, result['status']
        response = result
    except PartnerAPIError as exc:
        db.rollback()
        status, code = exc.status_code, exc.code
        response = {'status': code.lower(), 'authorized': False, 'request_id': request_id, 'message': exc.message}
        if exc.status_code == 401:
            headers['WWW-Authenticate'] = 'Bearer'
        if exc.retry_after:
            headers['Retry-After'] = str(exc.retry_after)
    except Exception:
        db.rollback()
        logger.error('identity verification unavailable request_id=%s', request_id)
        status, code = 503, 'SERVICE_UNAVAILABLE'
        response = {'status': 'service_unavailable', 'authorized': False, 'request_id': request_id}
    # Successful disclosures must be auditable. Never log raw phone/device/credential/body.
    try:
        service.initialize_schema(db)
        db.execute(service.audits.insert().values(id=uuid4().hex, request_id=request_id,
            partner=service.PARTNER, result=code, http_status=status, created_at=now))
        db.execute(service.consistency_records.insert().values(verification_id=verification_id,
            request_id=request_id, partner=service.PARTNER, match_method=match_method,
            verification_kind='record_consistency', result=code, http_status=status,
            external_id=response.get('user_id') if status==200 and response.get('authorized') is True else None,
            created_at=now))
        db.commit()
        response['verification_id']=verification_id
        response['verification_kind']='record_consistency'
        response['verification_at']=now.replace(tzinfo=timezone.utc).isoformat()
    except Exception:
        db.rollback()
        if status == 200:
            status = 503
            response = {'status': 'service_unavailable', 'authorized': False, 'request_id': request_id}
    return JSONResponse(status_code=status, content=response, headers=headers)


def log_sync_failure(request_id, dataset, stage, exc):
    """Only diagnostic categories; never SQL, parameters, health rows or exception text."""
    original = getattr(exc, 'orig', None)
    args = getattr(original, 'args', ())
    errno = args[0] if args and type(args[0]) is int else None
    logger.error('cooperation health read unavailable request_id=%s dataset=%s stage=%s error_type=%s db_errno=%s',
                 request_id, dataset if dataset in {'samples','daily','sleep','raw_frames','ppg'} else 'invalid',
                 stage, type(exc).__name__, errno)
    return {'stage':stage,'error_type':type(exc).__name__,'db_errno':errno}


@router.get('/users/{external_id}/ring-data')
async def ring_data(request: Request, external_id: str, db: Session = Depends(get_db)):
    import re
    from app.services.partner_customer_access import authorize_health, read_audits
    from app.services.partner_health_sync import page
    request_id='hd_'+uuid4().hex
    access=None;dataset=None;count=0;status=503;code='SERVICE_UNAVAILABLE'
    headers={'Cache-Control':'no-store'}
    stage='schema'
    try:
        service.initialize_schema(db)
        address=request.client.host if request.client else 'unknown'
        service.consume_rate(db,'health-ip:'+hashlib.sha256(address.encode()).hexdigest(),60,datetime.utcnow())
        service.authenticate(request.headers.get('Authorization'))
        if request.headers.get('Origin'):
            raise PartnerAPIError(403,'SCOPE_FORBIDDEN','server-to-server access only')
        service.consume_rate(db,'health-partner:'+service.PARTNER,120,datetime.utcnow())
        if not re.fullmatch(r'ts_[0-9a-f]{32}',external_id):
            raise PartnerAPIError(400,'INVALID_REQUEST','a Tiansui external user identifier is required')
        query=dict(request.query_params)
        allowed={'dataset','start_time','end_time','updated_since','cursor','limit'}
        if set(query)-allowed or any(len(request.query_params.getlist(k))!=1 for k in query):
            raise PartnerAPIError(400,'INVALID_REQUEST','unknown or repeated query parameters')
        dataset=query.pop('dataset',None)
        stage='customer_access'
        access=authorize_health(db,external_id,dataset)
        stage='source_page'
        response=page(db,access,dataset,start_time=query.pop('start_time',None),end_time=query.pop('end_time',None),**query)
        count=len(response['items']);status=200;code=response['status']
        response['request_id']=request_id
        stage='response_serialization'
        json.dumps(response,allow_nan=False)
    except PartnerAPIError as exc:
        db.rollback();status=exc.status_code;code=exc.code
        if status>=500:
            logger.error('cooperation health read rejected request_id=%s dataset=%s stage=%s code=%s',request_id,dataset,stage,code)
        response={'status':code.lower(),'authorized':False,'message':exc.message,'request_id':request_id}
        if status==401:
            headers['WWW-Authenticate']='Bearer'
        if exc.retry_after:
            headers['Retry-After']=str(exc.retry_after)
    except Exception as exc:
        db.rollback();status=503;code='SERVICE_UNAVAILABLE'
        diagnostic=log_sync_failure(request_id, dataset, stage, exc)
        response={'status':'service_unavailable','request_id':request_id,'diagnostic':diagnostic}
    try:
        db.execute(read_audits.insert().values(id=uuid4().hex,request_id=request_id,partner=service.PARTNER,
            external_id=access['external_id'] if access else None,access_revision=access['revision'] if access else None,
            dataset=dataset if dataset in {'samples','daily','sleep','raw_frames','ppg'} else None,
            purpose=access['purpose'] if access else None,basis_ref=access['basis_ref'] if access else None,
            result=code,http_status=status,record_count=count,created_at=datetime.utcnow()))
        db.commit()
    except Exception as exc:
        db.rollback()
        diagnostic=log_sync_failure(request_id, dataset, 'audit', exc)
        if status==200:
            status=503;response={'status':'service_unavailable','request_id':request_id,'diagnostic':diagnostic}
    return JSONResponse(status_code=status,content=response,headers=headers)
