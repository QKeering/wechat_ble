"""Allowlisted metadata only. Never log exception messages, payloads or tracebacks."""
import json
import logging
import re
import time
from contextvars import ContextVar
from contextlib import contextmanager

logger = logging.getLogger("qkeer.report_ocr")
_context = ContextVar("ocr_diagnostics", default=None)

KNOWN = {"model_response_incomplete": "output_truncated", "model_response_too_large": "response_too_large",
    "engine_response_too_large": "response_too_large", "no_extractable_candidates": "no_extractable_candidates"}
UNSUPPORTED = {"pdf_renderer_not_installed", "pdf_parser_not_installed", "image_parser_not_installed",
    "recognition_http_client_not_installed", "vision_model_credentials_not_configured", "vision_model_endpoint_invalid",
    "recognition_service_not_configured", "page_limit_exceeded", "encrypted_pdf", "active_pdf", "unsupported_media_type",
    "no_extractable_candidates"}

def safe_unsupported(exc):
    return str(exc) if str(exc) in UNSUPPORTED else "unsupported_report"

def classify(exc, stage):
    import httpx
    from pydantic import ValidationError
    if isinstance(exc, httpx.HTTPStatusError): return "upstream_http_error"
    if isinstance(exc, httpx.ConnectTimeout): return "connect_timeout"
    if isinstance(exc, httpx.ReadTimeout): return "read_timeout"
    if isinstance(exc, httpx.TimeoutException): return "transport_timeout"
    if isinstance(exc, TimeoutError): return "total_timeout"
    if isinstance(exc, httpx.TransportError): return "transport_error"
    if isinstance(exc, (ImportError, ModuleNotFoundError)): return "dependency_missing"
    if isinstance(exc, json.JSONDecodeError): return "invalid_json"
    if isinstance(exc, ValidationError): return "candidate_contract_invalid"
    if str(exc) in KNOWN: return KNOWN[str(exc)]
    if str(exc) in UNSUPPORTED:
        return "dependency_missing" if "installed" in str(exc) else "configuration_missing" if "configured" in str(exc) or "endpoint_invalid" in str(exc) else str(exc)
    if stage == "validate": return "file_validation_failed"
    if stage == "render": return "pdf_processing_failed"
    if stage == "contract": return "candidate_contract_invalid"
    if stage == "parse": return "response_envelope_invalid"
    return "recognition_failed"

def emit(stage, outcome, elapsed_ms=0, **fields):
    ctx = _context.get()
    if ctx is None: return
    allowed = {k:v for k,v in fields.items() if k in {"bytes", "pages", "candidates", "imaging", "http_status", "error_code", "exception_type", "field_path", "error_type"} and isinstance(v, (int, str))}
    logger.warning("report_ocr %s", json.dumps({"request_id":ctx["request_id"], "stage":stage,
        "outcome":outcome, "elapsed_ms":round(elapsed_ms), **allowed}, ensure_ascii=True))

@contextmanager
def request_trace(request_id):
    token = _context.set({"request_id":request_id if re.fullmatch(r"[A-Za-z0-9_-]{8,64}", request_id) else "invalid", "stage":"receive", "error_code":None})
    start = time.monotonic()
    try: yield
    finally:
        emit("end", "finished", (time.monotonic()-start)*1000)
        _context.reset(token)

@contextmanager
def stage(name, **fields):
    ctx = _context.get()
    if ctx is not None: ctx["stage"] = name
    start=time.monotonic()
    emit(name, "started", **fields)
    try: yield
    except Exception as exc:
        code=classify(exc,name)
        if ctx is not None:
            if ctx["error_code"] is None: ctx["error_code"] = code
            code = ctx["error_code"]
        status=getattr(getattr(exc,"response",None),"status_code",None)
        emit(name,"failed",(time.monotonic()-start)*1000,error_code=code,
            exception_type=type(exc).__name__, **({"http_status":status} if isinstance(status,int) else {}))
        raise
    else: emit(name,"succeeded",(time.monotonic()-start)*1000,**fields)

def error_code(exc):
    ctx=_context.get()
    return (ctx or {}).get("error_code") or classify(exc,(ctx or {}).get("stage","recognize"))
