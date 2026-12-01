"""Synchronous server-only recognition; original reports remain in CRM."""
import re
from app.services import ocr_diagnostics as diag
from fastapi import APIRouter,Request
from fastapi.responses import JSONResponse
from app.core.config import settings
from app.services.partner_identity import authenticate
from app.services.partner_openapi import PartnerAPIError
from app.services import partner_report_ocr as service
router=APIRouter(prefix='/openapi/v1/tiansui',tags=['partner-report-ocr'])

@router.post('/report-ocr')
async def report_ocr(request:Request):
    with diag.request_trace(request.headers.get('X-Request-ID','')):
        return await _report_ocr(request)

async def _report_ocr(request:Request):
    request_id=request.headers.get('X-Request-ID','')
    def failure(status,code,error_code=None):
        diag.emit("response", "failed", http_status=status, error_code=error_code or code)
        return JSONResponse(status_code=status,content={'status':code,'request_id':request_id,'needs_review':True, 'error_code':error_code or code},headers={'Cache-Control':'no-store'})
    try:
        authenticate(request.headers.get('Authorization'))
    except PartnerAPIError as exc:
        return failure(exc.status_code,exc.code.lower())
    if request.headers.get('Origin') or not settings.tiansui_report_ocr_enabled:
        return failure(403,'ocr_scope_not_enabled')
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,64}',request_id):
        return failure(400,'invalid_request_id')
    if request.query_params:
        return failure(400,'query_parameters_not_supported')
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>service.MAX_BYTES:
            return failure(413,'file_too_large')
    mime=request.headers.get('Content-Type','').split(';')[0]
    try:
        diag.emit("receive", "succeeded", bytes=len(data))
        with diag.stage("validate", bytes=len(data)):
            pages=service.validate_file(bytes(data),mime)
    except service.Unsupported as exc:
        return failure(422,diag.safe_unsupported(exc))
    except Exception:
        return failure(400,'invalid_report_file')
    try:
        with diag.stage("recognize", pages=pages):
            result=await service.recognize(bytes(data),mime,request_id,pages)
    except service.Unsupported as exc:
        return failure(422,diag.safe_unsupported(exc))
    except Exception as exc:
        return failure(502,'recognition_service_failed',diag.error_code(exc))
    diag.emit('response','succeeded',pages=pages,candidates=len(result.get('items',[])),imaging=len(result.get('imaging_text',[])))
    return JSONResponse(content={'status':'candidates','request_id':request_id,'needs_review':True,**result},headers={'Cache-Control':'no-store'})
