"""Partner-only OpenAPI routes.

These routes intentionally return real HTTP failure statuses.  They do not use
the legacy ``app.core.responses`` envelope because that layer returns HTTP 200
for historical App compatibility.
"""

from __future__ import annotations

import base64
import binascii
import logging
import time
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.partner_openapi import (
    PartnerAPIError,
    PartnerAccess,
    audit_event,
    authorize,
    bearer_token,
    collected_data_page,
    fixed_external_user_id,
    issue_access_token,
    parse_rfc3339,
    raw_frames_page,
    ringfm_result,
)


router = APIRouter(prefix="/openapi/v1", tags=["partner-openapi"])
logger = logging.getLogger("qkeer.partner_openapi")
_NO_STORE = {"Cache-Control": "no-store"}


def _request_id() -> str:
    return "op_" + uuid4().hex


def _success(request_id: str, data: dict[str, Any]) -> JSONResponse:
    return JSONResponse(status_code=200, content={"code": "OK", "request_id": request_id, "data": data}, headers=_NO_STORE)


def _failure(request_id: str, exc: PartnerAPIError, *, basic: bool = False) -> JSONResponse:
    headers = dict(_NO_STORE)
    if exc.status_code == 401:
        headers["WWW-Authenticate"] = "Basic realm=partner-openapi" if basic else "Bearer"
    if exc.retry_after:
        headers["Retry-After"] = str(exc.retry_after)
    return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message, "request_id": request_id, "data": None}, headers=headers)


def _unexpected(request_id: str) -> JSONResponse:
    return JSONResponse(status_code=503, content={"code": "SERVICE_UNAVAILABLE", "message": "partner OpenAPI is temporarily unavailable", "request_id": request_id, "data": None}, headers=_NO_STORE)


async def _body_object(request: Request) -> dict[str, Any]:
    try:
        payload = await request.json()
    except Exception as exc:
        raise PartnerAPIError(400, "INVALID_REQUEST", "request body must be JSON") from exc
    if not isinstance(payload, dict):
        raise PartnerAPIError(400, "INVALID_REQUEST", "request body must be an object")
    return payload


def _basic_credentials(authorization: str | None) -> tuple[str, str]:
    if not authorization or not authorization.startswith("Basic "):
        raise PartnerAPIError(401, "INVALID_CLIENT", "HTTP Basic client credentials are required")
    try:
        decoded = base64.b64decode(authorization[6:].strip(), validate=True).decode("utf-8")
        client_id, client_secret = decoded.split(":", 1)
    except (ValueError, UnicodeDecodeError, binascii.Error) as exc:
        raise PartnerAPIError(401, "INVALID_CLIENT", "HTTP Basic client credentials are invalid") from exc
    if not client_id or not client_secret:
        raise PartnerAPIError(401, "INVALID_CLIENT", "HTTP Basic client credentials are invalid")
    return client_id, client_secret


def _audit(
    db: Session, request_id: str, endpoint: str, access: PartnerAccess | None,
    status_code: int, result_code: str, count: int | None, started: float,
    range_start=None, range_end=None,
) -> None:
    audit_event(
        db, request_id=request_id, endpoint=endpoint, access=access, status_code=status_code,
        result_code=result_code, record_count=count, duration_ms=int((time.perf_counter() - started) * 1000),
        range_start=range_start, range_end=range_end,
    )


@router.post("/auth/token")
async def partner_token(request: Request, db: Session = Depends(get_db)):
    request_id = _request_id()
    try:
        client_id, client_secret = _basic_credentials(request.headers.get("Authorization"))
        body = await _body_object(request)
        token, expires_in, granted_scopes = issue_access_token(
            db, client_id=client_id, client_secret=client_secret, user_id=body.get("user_id"),
            scopes=body.get("scopes"), purpose=body.get("purpose"),
        )
        return _success(request_id, {
            "access_token": token, "token_type": "Bearer", "expires_in": expires_in,
            "user_id": fixed_external_user_id(), "scopes": granted_scopes,
        })
    except PartnerAPIError as exc:
        return _failure(request_id, exc, basic=True)
    except Exception:
        logger.exception("partner token issuance failed request_id=%s", request_id)
        return _unexpected(request_id)


@router.get("/collected-data")
async def partner_collected_data(
    request: Request, start_time: str | None = None, end_time: str | None = None,
    limit: str | None = None, cursor: str | None = None, updated_since: str | None = None,
    db: Session = Depends(get_db),
):
    request_id, started, access, status, code, count = _request_id(), time.perf_counter(), None, 500, "SERVICE_UNAVAILABLE", None
    audit_start = audit_end = None
    try:
        access = authorize(db, bearer_token(request.headers.get("Authorization")), fixed_external_user_id(), "collected_data:read")
        data, count = collected_data_page(db, access, start_time=start_time, end_time=end_time, limit=limit, cursor=cursor, updated_since=updated_since)
        audit_start, _ = parse_rfc3339(start_time, "start_time")
        audit_end, _ = parse_rfc3339(end_time, "end_time")
        status, code = 200, "OK"
        return _success(request_id, data)
    except PartnerAPIError as exc:
        status, code = exc.status_code, exc.code
        return _failure(request_id, exc)
    except Exception:
        logger.exception("partner collected-data failed request_id=%s", request_id)
        return _unexpected(request_id)
    finally:
        _audit(db, request_id, "/openapi/v1/collected-data", access, status, code, count, started, audit_start, audit_end)


@router.get("/raw-frames")
async def partner_raw_frames(
    request: Request, start_time: str | None = None, end_time: str | None = None,
    limit: str | None = None, cursor: str | None = None, updated_since: str | None = None,
    db: Session = Depends(get_db),
):
    request_id, started, access, status, code, count = _request_id(), time.perf_counter(), None, 500, "SERVICE_UNAVAILABLE", None
    audit_start = audit_end = None
    try:
        access = authorize(db, bearer_token(request.headers.get("Authorization")), fixed_external_user_id(), "raw_frames:read")
        data, count = raw_frames_page(db, access, start_time=start_time, end_time=end_time, limit=limit, cursor=cursor, updated_since=updated_since)
        audit_start, _ = parse_rfc3339(start_time, "start_time")
        audit_end, _ = parse_rfc3339(end_time, "end_time")
        status, code = 200, "OK"
        return _success(request_id, data)
    except PartnerAPIError as exc:
        status, code = exc.status_code, exc.code
        return _failure(request_id, exc)
    except Exception:
        logger.exception("partner raw-frames failed request_id=%s", request_id)
        return _unexpected(request_id)
    finally:
        _audit(db, request_id, "/openapi/v1/raw-frames", access, status, code, count, started, audit_start, audit_end)


async def _ringfm_response(
    *, request: Request, days: str | None, disease_id: str | None, db: Session, endpoint: str,
) -> JSONResponse:
    request_id, started, access, status, code = _request_id(), time.perf_counter(), None, 500, "SERVICE_UNAVAILABLE"
    try:
        access = authorize(db, bearer_token(request.headers.get("Authorization")), fixed_external_user_id(), "ringfm:read")
        data = ringfm_result(db, access, days=days, disease_id=disease_id)
        status, code = 200, "OK"
        return _success(request_id, data)
    except PartnerAPIError as exc:
        status, code = exc.status_code, exc.code
        return _failure(request_id, exc)
    except Exception:
        logger.exception("partner RingFM failed request_id=%s", request_id)
        return _unexpected(request_id)
    finally:
        _audit(db, request_id, endpoint, access, status, code, None, started)


@router.get("/ringfm/dashboard")
async def partner_ringfm_dashboard(request: Request, days: str | None = None, db: Session = Depends(get_db)):
    return await _ringfm_response(request=request, days=days, disease_id=None, db=db, endpoint="/openapi/v1/ringfm/dashboard")


@router.get("/ringfm/diseases/{signal_id}")
async def partner_ringfm_disease(signal_id: str, request: Request, days: str | None = None, db: Session = Depends(get_db)):
    return await _ringfm_response(request=request, days=days, disease_id=signal_id, db=db, endpoint="/openapi/v1/ringfm/diseases/{signal_id}")
