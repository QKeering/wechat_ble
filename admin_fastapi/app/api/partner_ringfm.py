"""Server-only, read-only RingFM results for previously verified Tiansui customers."""
from urllib.parse import urlencode
from fastapi import APIRouter,Depends,Request,Query
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.services import partner_identity as identity,partner_customer_access as access
from app.services.partner_openapi import PartnerAPIError
from app.api.h5_ringfm_proxy import _proxy,SUPPORTED_DAYS
router=APIRouter(prefix='/openapi/v1/tiansui/ringfm',tags=['partner-ringfm'])

@router.get('/dashboard')
def dashboard(request:Request,user_id:str=Query(min_length=1,max_length=128),days:int=30,db:Session=Depends(get_db)):
    headers={'Cache-Control':'no-store'}
    try:
        identity.authenticate(request.headers.get('Authorization'))
        if request.headers.get('Origin'):
            raise PartnerAPIError(403,'SERVER_ONLY','server-to-server access required')
        if days not in SUPPORTED_DAYS:
            raise PartnerAPIError(422,'INVALID_OBSERVATION_WINDOW','days must be 7, 15, 30 or 90')
        # Same trusted external identity and customer access policy as existing sync.
        customer=access.authorize_health(db,user_id,'daily')
        result=_proxy('/v1/me/ringfm/dashboard?'+urlencode({'days':days}),int(customer['owner']))
        if result.get('code')!=200:
            code=int(result.get('code') or 502)
            return JSONResponse(status_code=code if 400<=code<=599 else 502,content={'status':'upstream_error','message':'RingFM result service unavailable'},headers=headers)
        if not isinstance(result.get('data'),dict):
            return JSONResponse(status_code=502,content={'status':'error','code':'INVALID_UPSTREAM_RESPONSE'},headers=headers)
        return JSONResponse(content={'status':'ok','user_id':user_id,'days':days,'data':result['data'],
            'notice':'研究结果仅供参考，不用于诊断，也不代表未来患病概率。'},headers=headers)
    except PartnerAPIError as exc:
        return JSONResponse(status_code=exc.status_code,content={'status':'error','code':exc.code,'message':str(exc)},headers=headers)
