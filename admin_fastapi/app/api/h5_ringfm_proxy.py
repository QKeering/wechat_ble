"""Same-origin H5 proxy using a short-lived HMAC service identity."""

import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request as UrlRequest, urlopen
from uuid import uuid4

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.api.app import app_user
from app.core.config import settings
from app.core.responses import error, success
from app.db.session import get_db


router = APIRouter(prefix="/h5/xiaoqing/ringfm", tags=["h5-ringfm-proxy"])
logger = logging.getLogger("qkeer.ringfm_bridge")
SUPPORTED_DAYS = {7, 15, 30, 90}
FEEDBACK_REASONS = {"too_high", "too_low", "feeling_mismatch", "data_issue", "unclear", "other"}


def _ensure_feedback_schema(db: Session) -> None:
    dialect = db.get_bind().dialect.name
    pk = "integer primary key autoincrement" if dialect == "sqlite" else "bigint primary key auto_increment"
    json_type = "text" if dialect == "sqlite" else "longtext"
    db.execute(text(f"""create table if not exists h5_ringfm_result_feedback (
      id {pk}, feedback_id varchar(64) not null unique, feedback_key varchar(64) not null,
      user_id bigint not null, disease_id varchar(128) not null, disease_name varchar(128) null,
      observation_days integer not null, data_cutoff varchar(64) null,
      research_index varchar(32) null, result_display varchar(128) null,
      feedback_value varchar(16) not null, reason_code varchar(64) null, comment text null,
      result_snapshot_json {json_type} not null, create_time datetime not null, update_time datetime not null,
      unique(user_id, feedback_key)
    )"""))
    columns = {column["name"] for column in inspect(db.get_bind()).get_columns("h5_ringfm_result_feedback")}
    if "reason_code" not in columns:
        db.execute(text("alter table h5_ringfm_result_feedback add column reason_code varchar(64) null"))
    if "comment" not in columns:
        db.execute(text("alter table h5_ringfm_result_feedback add column comment text null"))
    db.commit()


def _feedback_key(disease_id: str, days: int, data_cutoff: str | None, research_index) -> str:
    canonical = "|".join((
        disease_id.strip(), str(days), (data_cutoff or "").strip(),
        "" if research_index is None else str(research_index).strip(),
    ))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _get_feedback(
    db: Session, user_id: int, disease_id: str, days: int,
    data_cutoff: str | None, research_index,
):
    _ensure_feedback_schema(db)
    key = _feedback_key(disease_id, days, data_cutoff, research_index)
    row = db.execute(text("""select feedback_id,feedback_value,reason_code,comment,update_time
      from h5_ringfm_result_feedback where user_id=:uid and feedback_key=:fkey limit 1"""),
      {"uid": user_id, "fkey": key}).mappings().first()
    if not row:
        return None
    return {
        "feedbackId": row.get("feedback_id"), "feedback": row.get("feedback_value"),
        "reasonCode": row.get("reason_code"), "comment": row.get("comment") or "",
        "updatedAt": str(row.get("update_time") or ""),
    }


def _save_feedback(db: Session, user_id: int, disease_id: str, payload: dict):
    _ensure_feedback_schema(db)
    feedback = str(payload.get("feedback") or "").strip().lower()
    if feedback not in {"accurate", "inaccurate"}:
        raise ValueError("反馈只能是 accurate 或 inaccurate")
    reason = str(payload.get("reasonCode") or "").strip().lower()
    if feedback == "inaccurate" and reason not in FEEDBACK_REASONS:
        raise ValueError("请选择不符合的原因")
    if feedback == "accurate":
        reason = ""
    days = int(payload.get("days") or 30)
    if days not in SUPPORTED_DAYS:
        raise ValueError("观察窗口不可用")
    disease_id = disease_id.strip()[:128]
    if not disease_id:
        raise ValueError("研究信号不能为空")
    data_cutoff = str(payload.get("dataCutoff") or "").strip()[:64] or None
    research_index = payload.get("researchIndex")
    key = _feedback_key(disease_id, days, data_cutoff, research_index)
    now = datetime.now()
    params = {
        "fid": uuid4().hex, "fkey": key, "uid": user_id, "did": disease_id,
        "name": str(payload.get("diseaseName") or "").strip()[:128] or None,
        "days": days, "cutoff": data_cutoff,
        "idx": None if research_index is None else str(research_index)[:32],
        "display": str(payload.get("resultDisplay") or "").strip()[:128] or None,
        "feedback": feedback, "reason": reason or None,
        "comment": str(payload.get("comment") or "").strip()[:500] or None,
        "snapshot": json.dumps(
            payload.get("resultSnapshot") if isinstance(payload.get("resultSnapshot"), dict) else {},
            ensure_ascii=False, default=str,
        ),
        "now": now,
    }
    existing = db.execute(text("""select id,feedback_id from h5_ringfm_result_feedback
      where user_id=:uid and feedback_key=:fkey limit 1"""), params).mappings().first()
    if existing:
        db.execute(text("""update h5_ringfm_result_feedback set feedback_value=:feedback,
          reason_code=:reason,comment=:comment,disease_name=:name,result_display=:display,
          result_snapshot_json=:snapshot,update_time=:now where id=:id"""),
          {**params, "id": existing["id"]})
        feedback_id = existing["feedback_id"]
    else:
        db.execute(text("""insert into h5_ringfm_result_feedback
          (feedback_id,feedback_key,user_id,disease_id,disease_name,observation_days,data_cutoff,
           research_index,result_display,feedback_value,reason_code,comment,result_snapshot_json,create_time,update_time)
          values(:fid,:fkey,:uid,:did,:name,:days,:cutoff,:idx,:display,:feedback,:reason,:comment,:snapshot,:now,:now)"""), params)
        feedback_id = params["fid"]
    db.commit()
    return {
        "feedbackId": feedback_id, "feedback": feedback, "reasonCode": reason or None,
        "comment": params["comment"] or "", "updatedAt": now.isoformat(),
    }


def _signed_headers(method: str, path: str, user_id: int) -> dict[str, str]:
    secret = settings.ringfm_bridge_secret.strip()
    if not secret:
        raise RuntimeError("RINGFM_BRIDGE_SECRET 未配置")
    timestamp = str(int(time.time()))
    nonce = secrets.token_urlsafe(18)
    canonical_path = urlsplit(path).path
    canonical = "\n".join((method.upper(), canonical_path, str(user_id), timestamp, nonce))
    signature = hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-QKeer-User-Id": str(user_id),
        "X-QKeer-Timestamp": timestamp,
        "X-QKeer-Nonce": nonce,
        "X-QKeer-Signature": signature,
    }


def _proxy(path: str, user_id: int, method: str = "GET", body: dict | None = None):
    encoded_body = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    try:
        headers = _signed_headers(method, path, user_id)
    except RuntimeError as exc:
        return error(str(exc), code=503)
    request = UrlRequest(
        f"{settings.ringfm_base_url.rstrip('/')}{path}",
        data=encoded_body,
        method=method,
        headers=headers,
    )
    try:
        with urlopen(request, timeout=settings.ringfm_timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
            return success(payload)
    except HTTPError as exc:
        try:
            payload = json.loads(exc.read().decode("utf-8") or "{}")
            detail = payload.get("detail") or payload.get("message") or f"ringfm_http_{exc.code}"
        except (ValueError, json.JSONDecodeError):
            detail = f"ringfm_http_{exc.code}"
        return error(str(detail), code=int(exc.code))
    except (URLError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        logger.warning(
            "RingFM bridge unavailable error_type=%s method=%s path=%s user_id=%s",
            type(exc).__name__,
            method.upper(),
            urlsplit(path).path,
            user_id,
        )
        return error("RingFM 服务暂时不可用", code=502)


@router.get("/catalog")
def catalog(user: dict = Depends(app_user)):
    return _proxy("/v1/me/ringfm/catalog", int(user["id"]))


@router.get("/dashboard")
def dashboard(days: int = 30, user: dict = Depends(app_user)):
    if days not in SUPPORTED_DAYS:
        return error("invalid_observation_window", code=422)
    return _proxy(f"/v1/me/ringfm/dashboard?{urlencode({'days': days})}", int(user["id"]))


@router.get("/diseases/{disease_id}")
def disease(disease_id: str, days: int = 30, user: dict = Depends(app_user)):
    if days not in SUPPORTED_DAYS:
        return error("invalid_observation_window", code=422)
    safe_id = quote(disease_id, safe="")
    return _proxy(f"/v1/me/ringfm/diseases/{safe_id}?{urlencode({'days': days})}", int(user["id"]))


@router.post("/diseases/{disease_id}/explanation")
async def explanation(disease_id: str, request: Request, user: dict = Depends(app_user)):
    safe_id = quote(disease_id, safe="")
    body = await request.json()
    return _proxy(
        f"/v1/me/ringfm/diseases/{safe_id}/explanation",
        int(user["id"]),
        method="POST",
        body=body,
    )


@router.get("/diseases/{disease_id}/feedback")
def get_result_feedback(
    disease_id: str, days: int = Query(default=30), data_cutoff: str | None = None,
    research_index: str | None = None, user: dict = Depends(app_user), db: Session = Depends(get_db),
):
    if days not in SUPPORTED_DAYS:
        return error("invalid_observation_window", code=422)
    item = _get_feedback(db, int(user["id"]), disease_id, days, data_cutoff, research_index)
    return success(item)


@router.post("/diseases/{disease_id}/feedback")
async def save_result_feedback(
    disease_id: str, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db),
):
    try:
        payload = await request.json()
        return success(_save_feedback(db, int(user["id"]), disease_id, payload))
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        return error(str(exc) or "反馈内容无效", code=422)
