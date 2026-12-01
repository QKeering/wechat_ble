from app.services.ocr_candidate_contract import validate_result
from app.services import ocr_diagnostics as diag
"""Explicitly enabled report candidate adapter. No medical inference or storage."""
import io
import json
import math
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field
from app.core.config import settings

MAX_BYTES=10*1024*1024
MAX_PAGES=20

class Unsupported(ValueError):
    pass

class Candidate(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    original_name: str = Field(min_length=1,max_length=500)
    standard_code: str|None = None
    value_text: str = Field(max_length=2000)
    numeric_value: float|int|None = None
    comparator: str|None = None
    unit: str|None = None
    reference_text: str|None = None
    abnormal_mark: str|None = None
    source_page: int = Field(ge=1,le=MAX_PAGES)
    source_text: str = Field(min_length=1,max_length=4000)
    confidence: float|None = Field(default=None,ge=0,le=1)
    needs_review: bool = True

class Imaging(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    modality: str|None = None
    findings: str|None = None
    conclusion: str|None = None
    source_page: int = Field(ge=1,le=MAX_PAGES)
    source_text: str = Field(min_length=1,max_length=20000)

class Result(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    engine_version: str = Field(min_length=1,max_length=100)
    template_version: str = Field(min_length=1,max_length=100)
    institution: str|None = None
    report_date: str|None = None
    items: list[Candidate] = Field(max_length=3000)
    imaging_text: list[Imaging] = Field(default_factory=list,max_length=100)

def validate_file(data, mime):
    if not data or len(data)>MAX_BYTES:
        raise ValueError('file_size_invalid')
    if mime=='application/pdf':
        if not data.startswith(b'%PDF-'):
            raise ValueError('file_type_mismatch')
        try:
            from pypdf import PdfReader
        except ImportError:
            raise Unsupported('pdf_parser_not_installed')
        reader=PdfReader(io.BytesIO(data),strict=True)
        if reader.is_encrypted:
            raise Unsupported('encrypted_pdf')
        pages=len(reader.pages)
        if not 1<=pages<=MAX_PAGES:
            raise ValueError('page_limit_exceeded')
        for page in reader.pages:
            if any(k in page for k in ('/AA','/OpenAction')):
                raise Unsupported('active_pdf')
        return pages
    if mime not in ('image/png','image/jpeg'):
        raise Unsupported('unsupported_media_type')
    try:
        from PIL import Image
    except ImportError:
        raise Unsupported('image_parser_not_installed')
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != ('PNG' if mime=='image/png' else 'JPEG') or image.width*image.height>25000000 or getattr(image,'n_frames',1)!=1:
                raise ValueError('file_type_or_pixel_limit')
            image.verify()
    except Exception:
        raise ValueError('invalid_image')
    return 1

async def recognize(data,mime,request_id,pages):
    try:
        import httpx
    except ImportError:
        raise Unsupported("recognition_http_client_not_installed")
    if not settings.tiansui_report_ocr_endpoint:
        from app.services.report_vision import recognize_report
        return await recognize_report(data,mime,request_id,pages)
    endpoint=settings.tiansui_report_ocr_endpoint
    parsed=urlsplit(endpoint)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise Unsupported('recognition_service_not_configured')
    # Only operator-configured endpoint; no URL accepted from caller; redirects disabled.
    with diag.stage("model_request"):
        async with httpx.AsyncClient(timeout=httpx.Timeout(45,connect=5),follow_redirects=False) as client:
            async with client.stream('POST',endpoint,content=data,headers={'Authorization':'Bearer '+settings.tiansui_report_ocr_token,
                    'Content-Type':mime,'X-Request-ID':request_id}) as response:
                response.raise_for_status()
                body=bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body)>4*1024*1024:
                        raise ValueError('engine_response_too_large')
    with diag.stage("parse"):
        decoded=json.loads(body)
    with diag.stage("contract"):
        result=validate_result(decoded, Result)
    with diag.stage("contract"):
        if any(item.source_page>pages for item in result.imaging_text):
            raise ValueError("engine_page_invalid")
        for item in result.items:
            if item.source_page>pages or item.numeric_value is not None and not math.isfinite(item.numeric_value):
                raise ValueError('engine_candidate_invalid')
            item.needs_review=True
        if not result.items and not result.imaging_text:
            raise Unsupported('no_extractable_candidates')
    return result.model_dump()
