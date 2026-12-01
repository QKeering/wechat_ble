"""Storage and access-control helpers for the partner-facing OpenAPI.

This module deliberately has no public provisioning HTTP endpoint.  Partners,
user mappings, and consent records are maintained by trusted back-office jobs;
the public routes can only read data after those records exist.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request as UrlRequest, urlopen
from uuid import uuid4

from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings


logger = logging.getLogger("qkeer.partner_openapi")
SHANGHAI_TZ = timezone(timedelta(hours=8))
SUPPORTED_SCOPES = {"collected_data:read", "raw_frames:read", "ringfm:read"}
SUPPORTED_DAYS = {7, 15, 30, 90}
_PATH_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)*$")


class PartnerAPIError(Exception):
    def __init__(self, status_code: int, code: str, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retry_after = retry_after


@dataclass(frozen=True)
class PartnerAccess:
    partner_id: str
    user_id: str
    internal_user_id: int
    scopes: frozenset[str]
    purpose: str
    consent_revision: str
    token_hash: str
    available_from: datetime | None
    available_to: datetime | None


def _now() -> datetime:
    return datetime.utcnow()


def _db_now() -> datetime:
    """Health tables use Asia/Shanghai naive datetimes in the current schema."""
    return datetime.now(SHANGHAI_TZ).replace(tzinfo=None)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _json_list(value: Any) -> list[str]:
    if not value:
        return []
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError, json.JSONDecodeError):
        return []
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


def _security_secret() -> str:
    secret = settings.openapi_token_hash_secret.strip()
    if not secret:
        raise PartnerAPIError(503, "SERVICE_UNAVAILABLE", "partner OpenAPI security secret is not configured")
    return secret


def fixed_external_user_id() -> str:
    user_id = settings.openapi_fixed_external_user_id.strip()
    if not user_id:
        raise PartnerAPIError(503, "SERVICE_UNAVAILABLE", "partner OpenAPI fixed user is not configured")
    return user_id


def _fixed_internal_user_id() -> int:
    return _coerce_internal_user_id(settings.openapi_fixed_internal_user_id)


def _cursor_secret() -> str:
    secret = settings.openapi_cursor_secret.strip()
    if not secret:
        raise PartnerAPIError(503, "SERVICE_UNAVAILABLE", "partner OpenAPI cursor secret is not configured")
    return secret


def _digest(value: str, purpose: str) -> str:
    return hmac.new(
        _security_secret().encode("utf-8"), f"{purpose}:{value}".encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _normalise_scopes(scopes: Any) -> set[str]:
    if not isinstance(scopes, list):
        raise PartnerAPIError(400, "INVALID_REQUEST", "scopes must be a non-empty array")
    result = {str(scope).strip() for scope in scopes if str(scope).strip()}
    if not result or not result.issubset(SUPPORTED_SCOPES):
        raise PartnerAPIError(400, "INVALID_REQUEST", "one or more scopes are invalid")
    return result


def _coerce_internal_user_id(value: Any) -> int:
    try:
        user_id = int(value)
    except (TypeError, ValueError) as exc:
        raise PartnerAPIError(400, "INVALID_REQUEST", "internal user mapping is invalid") from exc
    if user_id <= 0:
        raise PartnerAPIError(400, "INVALID_REQUEST", "internal user mapping is invalid")
    return user_id


def _as_datetime(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, str):
        raw = value.strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            return None
    return None


def parse_rfc3339(value: str | None, name: str) -> tuple[datetime, datetime]:
    if not isinstance(value, str) or not value.strip():
        raise PartnerAPIError(400, "INVALID_REQUEST", f"{name} is required and must be RFC3339")
    parsed = _as_datetime(value)
    if parsed is None or parsed.tzinfo is None:
        raise PartnerAPIError(400, "INVALID_REQUEST", f"{name} must include an RFC3339 timezone")
    return parsed.astimezone(SHANGHAI_TZ).replace(tzinfo=None), parsed


def to_rfc3339(value: Any) -> str | None:
    parsed = _as_datetime(value)
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=SHANGHAI_TZ)
    return parsed.isoformat()


def _json_scalar(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return to_rfc3339(value)
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def initialize_schema(db: Session) -> None:
    """Create the OpenAPI operational tables without modifying health tables."""
    dialect = db.get_bind().dialect.name
    pk = "integer primary key autoincrement" if dialect == "sqlite" else "bigint primary key auto_increment"
    blob = "text" if dialect == "sqlite" else "longtext"
    db.execute(text(f"""create table if not exists openapi_partner (
        partner_id varchar(96) primary key,
        client_id varchar(128) not null unique,
        client_secret_hash varchar(128) not null,
        allowed_scopes_json {blob} not null,
        allowed_purposes_json {blob} not null,
        status varchar(24) not null default 'active',
        create_time datetime not null, update_time datetime not null
    )"""))
    db.execute(text(f"""create table if not exists openapi_partner_user_authorization (
        id {pk}, partner_id varchar(96) not null, external_user_id varchar(128) not null,
        internal_user_id bigint not null, scopes_json {blob} not null, purpose varchar(128) not null,
        consent_revision varchar(96) not null, status varchar(24) not null default 'active',
        effective_at datetime null, expires_at datetime null,
        data_available_from datetime null, data_available_to datetime null,
        create_time datetime not null, update_time datetime not null,
        unique(partner_id, external_user_id, purpose)
    )"""))
    db.execute(text(f"""create table if not exists openapi_partner_token (
        token_id varchar(64) primary key, token_hash varchar(128) not null unique,
        partner_id varchar(96) not null, external_user_id varchar(128) not null,
        internal_user_id bigint not null, scopes_json {blob} not null, purpose varchar(128) not null,
        consent_revision varchar(96) not null, issued_at datetime not null, expires_at datetime not null,
        revoked_at datetime null, create_time datetime not null
    )"""))
    db.execute(text(f"""create table if not exists openapi_partner_audit (
        id {pk}, request_id varchar(64) not null, partner_id varchar(96) null,
        internal_user_id bigint null, endpoint varchar(192) not null,
        range_start datetime null, range_end datetime null, scopes_json {blob} null,
        purpose varchar(128) null, consent_revision varchar(96) null,
        status_code integer not null, result_code varchar(64) not null,
        record_count integer null, duration_ms integer null, create_time datetime not null
    )"""))
    db.execute(text(f"""create table if not exists openapi_ringfm_rate_window (
        partner_id varchar(96) not null, internal_user_id bigint not null, days integer not null,
        window_started_at datetime not null, request_count integer not null default 0,
        in_flight integer not null default 0, update_time datetime not null,
        primary key(partner_id, internal_user_id, days)
    )"""))
    db.commit()


def provision_partner(
    db: Session,
    *,
    partner_id: str,
    client_id: str,
    client_secret: str,
    allowed_scopes: list[str],
    allowed_purposes: list[str],
) -> None:
    """Trusted back-office helper.  It never returns or stores the plaintext secret."""
    initialize_schema(db)
    partner_id = str(partner_id).strip()
    client_id = str(client_id).strip()
    if not partner_id or not client_id or not client_secret:
        raise ValueError("partner_id, client_id and client_secret are required")
    scopes = _normalise_scopes(allowed_scopes)
    purposes = sorted({str(item).strip() for item in allowed_purposes if str(item).strip()})
    if not purposes:
        raise ValueError("at least one allowed purpose is required")
    now = _now()
    params = {
        "partner_id": partner_id, "client_id": client_id,
        "secret_hash": _digest(client_secret, "client"), "scopes": _json(sorted(scopes)),
        "purposes": _json(purposes), "now": now,
    }
    existing = db.execute(text("select partner_id from openapi_partner where partner_id=:partner_id"), params).first()
    if existing:
        db.execute(text("""update openapi_partner set client_id=:client_id,client_secret_hash=:secret_hash,
            allowed_scopes_json=:scopes,allowed_purposes_json=:purposes,status='active',update_time=:now
            where partner_id=:partner_id"""), params)
    else:
        db.execute(text("""insert into openapi_partner(partner_id,client_id,client_secret_hash,allowed_scopes_json,
            allowed_purposes_json,status,create_time,update_time)
            values(:partner_id,:client_id,:secret_hash,:scopes,:purposes,'active',:now,:now)"""), params)
    db.commit()


def grant_user_access(
    db: Session,
    *,
    partner_id: str,
    external_user_id: str,
    internal_user_id: int,
    scopes: list[str],
    purpose: str,
    consent_revision: str,
    effective_at: datetime | None = None,
    expires_at: datetime | None = None,
    data_available_from: datetime | None = None,
    data_available_to: datetime | None = None,
) -> None:
    """Trusted back-office helper for a consented user mapping."""
    initialize_schema(db)
    external_user_id = str(external_user_id).strip()
    purpose = str(purpose).strip()
    consent_revision = str(consent_revision).strip()
    if not external_user_id or not purpose or not consent_revision:
        raise ValueError("external_user_id, purpose and consent_revision are required")
    if external_user_id != fixed_external_user_id() or _coerce_internal_user_id(internal_user_id) != _fixed_internal_user_id():
        raise ValueError("partner OpenAPI is temporarily restricted to the configured fixed user")
    requested_scopes = _normalise_scopes(scopes)
    partner = db.execute(text("select allowed_scopes_json,allowed_purposes_json from openapi_partner where partner_id=:id and status='active'"), {"id": partner_id}).mappings().first()
    if not partner:
        raise ValueError("active partner not found")
    if not requested_scopes.issubset(set(_json_list(partner["allowed_scopes_json"]))):
        raise ValueError("requested scopes exceed partner scope")
    if purpose not in set(_json_list(partner["allowed_purposes_json"])):
        raise ValueError("purpose is not enabled for partner")
    now = _now()
    params = {
        "partner_id": str(partner_id), "external_user_id": external_user_id,
        "internal_user_id": _coerce_internal_user_id(internal_user_id), "scopes": _json(sorted(requested_scopes)),
        "purpose": purpose, "revision": consent_revision, "effective": effective_at,
        "expires": expires_at, "available_from": data_available_from, "available_to": data_available_to,
        "now": now,
    }
    found = db.execute(text("""select id from openapi_partner_user_authorization
        where partner_id=:partner_id and external_user_id=:external_user_id and purpose=:purpose"""), params).mappings().first()
    if found:
        db.execute(text("""update openapi_partner_user_authorization set internal_user_id=:internal_user_id,
          scopes_json=:scopes,consent_revision=:revision,status='active',effective_at=:effective,
          expires_at=:expires,data_available_from=:available_from,data_available_to=:available_to,update_time=:now
          where id=:id"""), {**params, "id": found["id"]})
    else:
        db.execute(text("""insert into openapi_partner_user_authorization(partner_id,external_user_id,internal_user_id,
          scopes_json,purpose,consent_revision,status,effective_at,expires_at,data_available_from,data_available_to,create_time,update_time)
          values(:partner_id,:external_user_id,:internal_user_id,:scopes,:purpose,:revision,'active',:effective,
          :expires,:available_from,:available_to,:now,:now)"""), params)
    db.commit()


def _active_grant(db: Session, partner_id: str, user_id: str, purpose: str) -> dict[str, Any]:
    row = db.execute(text("""select * from openapi_partner_user_authorization
        where partner_id=:partner_id and external_user_id=:user_id and purpose=:purpose and status='active'
        limit 1"""), {"partner_id": partner_id, "user_id": user_id, "purpose": purpose}).mappings().first()
    if not row:
        raise PartnerAPIError(403, "USER_ACCESS_DENIED", "current credential is not authorised for this user")
    now = _now()
    effective = _as_datetime(row.get("effective_at"))
    expires = _as_datetime(row.get("expires_at"))
    if (effective and now < effective) or (expires and now >= expires):
        raise PartnerAPIError(403, "CONSENT_REVOKED", "current user authorisation is not active")
    return dict(row)


def issue_access_token(
    db: Session, *, client_id: str, client_secret: str, user_id: str, scopes: Any, purpose: str
) -> tuple[str, int, list[str]]:
    initialize_schema(db)
    client_id = str(client_id).strip()
    requested_user_id = "" if user_id is None else str(user_id).strip()
    user_id = fixed_external_user_id()
    purpose = str(purpose).strip()
    if not client_id or not client_secret or not purpose:
        raise PartnerAPIError(400, "INVALID_REQUEST", "client credentials and purpose are required")
    if requested_user_id and not secrets.compare_digest(requested_user_id, user_id):
        raise PartnerAPIError(403, "USER_ACCESS_DENIED", "partner OpenAPI is temporarily restricted to its fixed user")
    requested = _normalise_scopes(scopes)
    partner = db.execute(text("select * from openapi_partner where client_id=:client_id and status='active' limit 1"), {"client_id": client_id}).mappings().first()
    if not partner or not secrets.compare_digest(str(partner["client_secret_hash"]), _digest(client_secret, "client")):
        raise PartnerAPIError(401, "INVALID_CLIENT", "client credentials are invalid")
    allowed_scopes = set(_json_list(partner["allowed_scopes_json"]))
    allowed_purposes = set(_json_list(partner["allowed_purposes_json"]))
    if not requested.issubset(allowed_scopes) or purpose not in allowed_purposes:
        raise PartnerAPIError(403, "SCOPE_DENIED", "requested scopes or purpose are not enabled")
    grant = _active_grant(db, str(partner["partner_id"]), user_id, purpose)
    grant_scopes = set(_json_list(grant["scopes_json"]))
    if not requested.issubset(grant_scopes):
        raise PartnerAPIError(403, "SCOPE_DENIED", "requested scopes exceed user authorisation")
    ttl = max(60, min(int(settings.openapi_token_ttl_seconds), 3600))
    now = _now()
    token = "qkop_" + secrets.token_urlsafe(32)
    db.execute(text("""insert into openapi_partner_token(token_id,token_hash,partner_id,external_user_id,internal_user_id,
       scopes_json,purpose,consent_revision,issued_at,expires_at,revoked_at,create_time)
       values(:id,:hash,:partner,:user,:internal,:scopes,:purpose,:revision,:issued,:expires,null,:issued)"""), {
        "id": uuid4().hex, "hash": _digest(token, "token"), "partner": partner["partner_id"], "user": user_id,
        "internal": _coerce_internal_user_id(grant["internal_user_id"]), "scopes": _json(sorted(requested)),
        "purpose": purpose, "revision": grant["consent_revision"], "issued": now, "expires": now + timedelta(seconds=ttl),
    })
    db.commit()
    return token, ttl, sorted(requested)


def bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise PartnerAPIError(401, "INVALID_TOKEN", "Bearer token is required")
    token = authorization[7:].strip()
    if not token:
        raise PartnerAPIError(401, "INVALID_TOKEN", "Bearer token is required")
    return token


def authorize(db: Session, token: str, path_user_id: str, required_scope: str) -> PartnerAccess:
    initialize_schema(db)
    user_id = str(path_user_id).strip()
    if not secrets.compare_digest(user_id, fixed_external_user_id()):
        raise PartnerAPIError(403, "USER_ACCESS_DENIED", "partner OpenAPI is temporarily restricted to its fixed user")
    token_hash = _digest(token, "token")
    row = db.execute(text("""select t.*,p.status as partner_status,p.allowed_scopes_json from openapi_partner_token t
        join openapi_partner p on p.partner_id=t.partner_id where t.token_hash=:hash limit 1"""), {"hash": token_hash}).mappings().first()
    if not row:
        raise PartnerAPIError(401, "INVALID_TOKEN", "token is invalid")
    if row.get("revoked_at") is not None:
        raise PartnerAPIError(401, "INVALID_TOKEN", "token is revoked")
    expiry = _as_datetime(row.get("expires_at"))
    if expiry is None or _now() >= expiry:
        raise PartnerAPIError(401, "TOKEN_EXPIRED", "token has expired")
    if row.get("partner_status") != "active":
        raise PartnerAPIError(403, "USER_ACCESS_DENIED", "partner is not active")
    if not user_id or not secrets.compare_digest(str(row["external_user_id"]), user_id):
        raise PartnerAPIError(403, "USER_ACCESS_DENIED", "current credential is not authorised for this user")
    token_scopes = set(_json_list(row["scopes_json"]))
    current_partner_scopes = set(_json_list(row.get("allowed_scopes_json")))
    # A back-office scope reduction applies to still-live tokens immediately.
    if not token_scopes.issubset(current_partner_scopes):
        raise PartnerAPIError(403, "CONSENT_REVOKED", "partner scope configuration has changed")
    if required_scope not in token_scopes:
        raise PartnerAPIError(403, "SCOPE_DENIED", "required scope is not granted")
    grant = _active_grant(db, str(row["partner_id"]), user_id, str(row["purpose"]))
    if _coerce_internal_user_id(grant["internal_user_id"]) != _fixed_internal_user_id():
        raise PartnerAPIError(403, "USER_ACCESS_DENIED", "partner OpenAPI is temporarily restricted to its fixed user")
    if str(grant["consent_revision"]) != str(row["consent_revision"]):
        raise PartnerAPIError(403, "CONSENT_REVOKED", "user authorisation has changed")
    grant_scopes = set(_json_list(grant["scopes_json"]))
    if required_scope not in grant_scopes or not token_scopes.issubset(grant_scopes):
        raise PartnerAPIError(403, "CONSENT_REVOKED", "user authorisation no longer grants this scope")
    return PartnerAccess(
        partner_id=str(row["partner_id"]), user_id=user_id, internal_user_id=_coerce_internal_user_id(grant["internal_user_id"]),
        scopes=frozenset(token_scopes), purpose=str(row["purpose"]), consent_revision=str(row["consent_revision"]),
        token_hash=token_hash, available_from=_as_datetime(grant.get("data_available_from")),
        available_to=_as_datetime(grant.get("data_available_to")),
    )


def reauthorize(db: Session, access: PartnerAccess, required_scope: str) -> PartnerAccess:
    """Re-read consent after a slow upstream call before returning data."""
    row = db.execute(text("select token_hash from openapi_partner_token where token_hash=:hash limit 1"), {"hash": access.token_hash}).first()
    if not row:
        raise PartnerAPIError(401, "INVALID_TOKEN", "token is invalid")
    # The token itself is never reconstructed or logged; validation below uses its stored digest.
    token_row = db.execute(text("""select t.*,p.status as partner_status,p.allowed_scopes_json from openapi_partner_token t
      join openapi_partner p on p.partner_id=t.partner_id where t.token_hash=:hash limit 1"""), {"hash": access.token_hash}).mappings().first()
    if not token_row or token_row.get("revoked_at") is not None or _as_datetime(token_row.get("expires_at")) is None or _now() >= _as_datetime(token_row.get("expires_at")):
        raise PartnerAPIError(401, "INVALID_TOKEN", "token is no longer active")
    if token_row.get("partner_status") != "active":
        raise PartnerAPIError(403, "USER_ACCESS_DENIED", "partner is not active")
    if not set(access.scopes).issubset(set(_json_list(token_row.get("allowed_scopes_json")))):
        raise PartnerAPIError(403, "CONSENT_REVOKED", "partner scope configuration has changed")
    grant = _active_grant(db, access.partner_id, access.user_id, access.purpose)
    grant_scopes = set(_json_list(grant["scopes_json"]))
    if (
        str(grant["consent_revision"]) != access.consent_revision
        or _coerce_internal_user_id(grant["internal_user_id"]) != access.internal_user_id
        or required_scope not in grant_scopes
    ):
        raise PartnerAPIError(403, "CONSENT_REVOKED", "user authorisation has changed")
    return access


def _require_window(
    access: PartnerAccess, start_time: str | None, end_time: str | None, updated_since: str | None
) -> tuple[datetime, datetime, datetime | None, str, str]:
    start_local, start_wire = parse_rfc3339(start_time, "start_time")
    end_local, end_wire = parse_rfc3339(end_time, "end_time")
    if end_local <= start_local:
        raise PartnerAPIError(400, "INVALID_REQUEST", "end_time must be later than start_time")
    if end_local - start_local > timedelta(days=max(1, int(settings.openapi_max_data_window_days))):
        raise PartnerAPIError(400, "INVALID_REQUEST", "time range exceeds the maximum allowed window")
    updated_local = None
    if updated_since is not None:
        updated_local, _ = parse_rfc3339(updated_since, "updated_since")
    if access.available_from and start_local < access.available_from:
        raise PartnerAPIError(403, "USER_ACCESS_DENIED", "requested range precedes authorised data history")
    if access.available_to and end_local > access.available_to:
        raise PartnerAPIError(403, "USER_ACCESS_DENIED", "requested range exceeds authorised data history")
    return start_local, end_local, updated_local, to_rfc3339(start_wire) or "", to_rfc3339(end_wire) or ""


def _limit(value: Any) -> int:
    if value in (None, ""):
        return 100
    try:
        limit = int(value)
    except (TypeError, ValueError) as exc:
        raise PartnerAPIError(400, "INVALID_REQUEST", "limit must be an integer") from exc
    if not 1 <= limit <= 500:
        raise PartnerAPIError(400, "INVALID_REQUEST", "limit must be between 1 and 500")
    return limit


def _encode_cursor(payload: dict[str, Any]) -> str:
    raw = _json(payload).encode("utf-8")
    body = base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")
    signature = hmac.new(_cursor_secret().encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{body}.{signature}"


def _decode_cursor(cursor: str | None, expected: dict[str, Any]) -> dict[str, Any] | None:
    if not cursor:
        return None
    try:
        body, signature = cursor.split(".", 1)
        expected_signature = hmac.new(_cursor_secret().encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()
        if not secrets.compare_digest(signature, expected_signature):
            raise ValueError("signature")
        payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode("utf-8"))
        if not isinstance(payload, dict) or any(payload.get(key) != value for key, value in expected.items()):
            raise ValueError("binding")
        if not isinstance(payload.get("last_id"), int) or not isinstance(payload.get("last_time"), str):
            raise ValueError("position")
        if _as_datetime(payload.get("snapshot_at")) is None:
            raise ValueError("snapshot")
        return payload
    except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError):
        raise PartnerAPIError(400, "INVALID_CURSOR", "cursor is invalid for this request")


def _columns(db: Session, table_name: str) -> set[str]:
    inspector = inspect(db.get_bind())
    if not inspector.has_table(table_name):
        raise PartnerAPIError(503, "SERVICE_UNAVAILABLE", f"{table_name} storage is unavailable")
    return {str(column["name"]) for column in inspector.get_columns(table_name)}


def _device_ref(internal_user_id: int, value: Any) -> str | None:
    if value is None or not str(value).strip():
        return None
    digest = hmac.new(_security_secret().encode("utf-8"), f"device:{internal_user_id}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()
    return "dev_" + digest[:32]


def _map_health_item(row: dict[str, Any], access: PartnerAccess) -> dict[str, Any]:
    raw_fields = ("heart_rate", "spo2", "hrv", "temperature", "step_count", "stress", "sleep_state", "motion_intensity", "perfusion_index")
    raw_data = {field: _json_scalar(row.get(field)) for field in raw_fields if field in row}
    quality_log: list[dict[str, str]] = []
    if row.get("device_mac") in (None, ""):
        quality_log.append({"code": "DEVICE_REFERENCE_UNAVAILABLE", "message": "source device reference is unavailable"})
    if row.get("hrv") is not None:
        quality_log.append({"code": "HRV_DEFINITION_UNCONFIRMED", "message": "HRV is device-reported and is not labelled as RMSSD"})
    if row.get("temperature") is not None:
        quality_log.append({"code": "TEMPERATURE_SOURCE_UNCONFIRMED", "message": "temperature is not labelled as core body temperature"})
    if any(value is None for value in raw_data.values()):
        quality_log.append({"code": "MISSING_METRIC", "message": "one or more uploaded metrics are missing"})
    sync_at = to_rfc3339(row.get("_sync_at"))
    stable_revision = hashlib.sha256(f"{row.get('id')}|{sync_at or ''}".encode("utf-8")).hexdigest()[:24]
    return {
        "record_id": f"health_raw:{row.get('id')}", "revision": stable_revision,
        "device_ref": _device_ref(access.internal_user_id, row.get("device_mac")),
        "record_time": to_rfc3339(row.get("record_time")), "uploaded_at": to_rfc3339(row.get("create_time")),
        "updated_at": sync_at, "data_origin": _json_scalar(row.get("data_origin")) or "unknown",
        "protocol": _json_scalar(row.get("protocol")), "source_type": _json_scalar(row.get("source_type")),
        "raw_data": raw_data, "quality_log": quality_log,
    }


def collected_data_page(
    db: Session, access: PartnerAccess, *, start_time: str | None, end_time: str | None,
    limit: Any, cursor: str | None, updated_since: str | None,
) -> tuple[dict[str, Any], int]:
    columns = _columns(db, "health_raw")
    required = {"id", "user_id", "record_time"}
    if not required.issubset(columns):
        raise PartnerAPIError(503, "SERVICE_UNAVAILABLE", "health record schema is incomplete")
    start, end, updated, start_wire, end_wire = _require_window(access, start_time, end_time, updated_since)
    page_limit = _limit(limit)
    expected = {"v": 1, "kind": "collected-data", "partner": access.partner_id, "user": access.user_id,
                "start": start_wire, "end": end_wire, "updated": to_rfc3339(updated.replace(tzinfo=SHANGHAI_TZ)) if updated else None}
    position = _decode_cursor(cursor, expected)
    snapshot = _as_datetime(position["snapshot_at"]).replace(tzinfo=None) if position else _db_now()
    selected = ["id", "record_time"]
    for name in ("device_mac", "create_time", "update_time", "data_origin", "protocol", "source_type", "heart_rate", "spo2", "hrv", "temperature", "step_count", "stress", "sleep_state", "motion_intensity", "perfusion_index"):
        if name in columns:
            selected.append(name)
    # Older production schemas contain ``create_time`` but not ``update_time``.
    # Build the expression from columns that are actually present; otherwise the
    # generated SQL would reference a missing column and surface as a 503.
    sync_columns = [name for name in ("update_time", "create_time", "record_time") if name in columns]
    sync_expression = sync_columns[0] if len(sync_columns) == 1 else f"coalesce({','.join(sync_columns)})"
    where = ["user_id=:user_id", "record_time>=:start", "record_time<:end", f"{sync_expression}<=:snapshot"]
    params: dict[str, Any] = {"user_id": access.internal_user_id, "start": start, "end": end, "snapshot": snapshot, "page_limit": page_limit + 1}
    if updated is not None:
        where.append(f"{sync_expression}>=:updated")
        params["updated"] = updated
    if position:
        where.append("(record_time>:last_time or (record_time=:last_time and id>:last_id))")
        params["last_time"] = _as_datetime(position["last_time"]).replace(tzinfo=None)
        params["last_id"] = position["last_id"]
    rows = db.execute(text(f"select {','.join(selected)},{sync_expression} as _sync_at from health_raw where {' and '.join(where)} order by record_time asc,id asc limit :page_limit"), params).mappings().all()
    has_more = len(rows) > page_limit
    visible = [dict(row) for row in rows[:page_limit]]
    next_cursor = None
    if has_more and visible:
        last = visible[-1]
        next_cursor = _encode_cursor({**expected, "snapshot_at": to_rfc3339(snapshot.replace(tzinfo=SHANGHAI_TZ)), "last_time": to_rfc3339(last["record_time"]), "last_id": int(last["id"])})
    return {
        "schema_version": "qkeer_collected_data_v1", "user_id": access.user_id,
        "items": [_map_health_item(row, access) for row in visible], "next_cursor": next_cursor,
        "has_more": has_more, "sync_watermark": {"snapshot_at": to_rfc3339(snapshot.replace(tzinfo=SHANGHAI_TZ))},
    }, len(visible)


def _map_raw_frame(row: dict[str, Any], access: PartnerAccess) -> dict[str, Any]:
    record_start = row.get("record_time_start") or row.get("record_time_end") or row.get("received_at")
    return {
        "frame_id": f"ring_history_raw_frame:{row.get('id')}",
        "device_ref": _device_ref(access.internal_user_id, row.get("device_mac")),
        "protocol": _json_scalar(row.get("protocol")), "source_type": _json_scalar(row.get("source_type")),
        "raw_hex": _json_scalar(row.get("raw_hex")), "byte_length": _json_scalar(row.get("raw_byte_length")),
        "record_time_start": to_rfc3339(row.get("record_time_start")), "record_time_end": to_rfc3339(row.get("record_time_end")),
        "received_at": to_rfc3339(row.get("received_at")), "parse_status": _json_scalar(row.get("parse_status")),
        "parsed_record_count": _json_scalar(row.get("parsed_record_count")),
        "quality_log": [] if record_start else [{"code": "RECORD_TIME_UNAVAILABLE", "message": "frame has no usable record timestamp"}],
    }


def raw_frames_page(
    db: Session, access: PartnerAccess, *, start_time: str | None, end_time: str | None,
    limit: Any, cursor: str | None, updated_since: str | None,
) -> tuple[dict[str, Any], int]:
    columns = _columns(db, "ring_history_raw_frame")
    required = {"id", "user_id", "raw_hex"}
    if not required.issubset(columns):
        raise PartnerAPIError(503, "SERVICE_UNAVAILABLE", "raw frame schema is incomplete")
    start, end, updated, start_wire, end_wire = _require_window(access, start_time, end_time, updated_since)
    page_limit = _limit(limit)
    expected = {"v": 1, "kind": "raw-frames", "partner": access.partner_id, "user": access.user_id,
                "start": start_wire, "end": end_wire, "updated": to_rfc3339(updated.replace(tzinfo=SHANGHAI_TZ)) if updated else None}
    position = _decode_cursor(cursor, expected)
    snapshot = _as_datetime(position["snapshot_at"]).replace(tzinfo=None) if position else _db_now()
    record_expression = "coalesce(record_time_start,record_time_end,received_at,first_seen_at)"
    sync_expression = "coalesce(update_time,last_seen_at,create_time,received_at,first_seen_at)"
    selected = [name for name in ("id", "device_mac", "protocol", "source_type", "raw_hex", "raw_byte_length", "record_time_start", "record_time_end", "received_at", "parse_status", "parsed_record_count", "first_seen_at", "last_seen_at", "create_time", "update_time") if name in columns]
    where = ["user_id=:user_id", f"{record_expression}>=:start", f"{record_expression}<:end", f"{sync_expression}<=:snapshot"]
    params: dict[str, Any] = {"user_id": access.internal_user_id, "start": start, "end": end, "snapshot": snapshot, "page_limit": page_limit + 1}
    if updated is not None:
        where.append(f"{sync_expression}>=:updated")
        params["updated"] = updated
    if position:
        where.append(f"({record_expression}>:last_time or ({record_expression}=:last_time and id>:last_id))")
        params["last_time"] = _as_datetime(position["last_time"]).replace(tzinfo=None)
        params["last_id"] = position["last_id"]
    rows = db.execute(text(f"select {','.join(selected)},{record_expression} as _record_time from ring_history_raw_frame where {' and '.join(where)} order by {record_expression} asc,id asc limit :page_limit"), params).mappings().all()
    has_more = len(rows) > page_limit
    visible = [dict(row) for row in rows[:page_limit]]
    next_cursor = None
    if has_more and visible:
        last = visible[-1]
        next_cursor = _encode_cursor({**expected, "snapshot_at": to_rfc3339(snapshot.replace(tzinfo=SHANGHAI_TZ)), "last_time": to_rfc3339(last["_record_time"]), "last_id": int(last["id"])})
    return {
        "schema_version": "qkeer_raw_frames_v1", "user_id": access.user_id,
        "items": [_map_raw_frame(row, access) for row in visible], "next_cursor": next_cursor,
        "has_more": has_more, "sync_watermark": {"snapshot_at": to_rfc3339(snapshot.replace(tzinfo=SHANGHAI_TZ))},
    }, len(visible)


def _ringfm_allowed_paths() -> list[str]:
    raw = settings.openapi_ringfm_allowed_fields.strip()
    if not raw:
        raise PartnerAPIError(502, "UPSTREAM_CONTRACT_ERROR", "RingFM external field allowlist is not configured")
    try:
        parsed = json.loads(raw) if raw.startswith("[") else [item.strip() for item in raw.split(",")]
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise PartnerAPIError(502, "UPSTREAM_CONTRACT_ERROR", "RingFM external field allowlist is invalid") from exc
    paths = [str(item).strip() for item in parsed if str(item).strip()]
    if not paths or any(not _PATH_RE.fullmatch(path) for path in paths):
        raise PartnerAPIError(502, "UPSTREAM_CONTRACT_ERROR", "RingFM external field allowlist is invalid")
    forbidden = {"user_id", "userid", "token", "secret", "authorization", "signature", "nonce"}
    if any(path.split(".", 1)[0].lower() in forbidden for path in paths):
        raise PartnerAPIError(502, "UPSTREAM_CONTRACT_ERROR", "RingFM allowlist contains prohibited fields")
    return paths


def _get_path(source: dict[str, Any], path: str) -> tuple[bool, Any]:
    value: Any = source
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return False, None
        value = value[part]
    return True, value


def _put_path(target: dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    current = target
    for part in parts[:-1]:
        current = current.setdefault(part, {})
    current[parts[-1]] = value


def _signed_ringfm_headers(method: str, path: str, user_id: int) -> dict[str, str]:
    secret = settings.ringfm_bridge_secret.strip()
    if not secret:
        raise PartnerAPIError(503, "SERVICE_UNAVAILABLE", "RingFM bridge is not configured")
    timestamp = str(int(time.time()))
    nonce = secrets.token_urlsafe(18)
    canonical = "\n".join((method.upper(), urlsplit(path).path, str(user_id), timestamp, nonce))
    signature = hmac.new(secret.encode("utf-8"), canonical.encode("utf-8"), hashlib.sha256).hexdigest()
    return {"Accept": "application/json", "Content-Type": "application/json", "X-QKeer-User-Id": str(user_id),
            "X-QKeer-Timestamp": timestamp, "X-QKeer-Nonce": nonce, "X-QKeer-Signature": signature}


def request_ringfm_payload(path: str, internal_user_id: int) -> dict[str, Any]:
    request = UrlRequest(f"{settings.ringfm_base_url.rstrip('/')}{path}", method="GET", headers=_signed_ringfm_headers("GET", path, internal_user_id))
    try:
        with urlopen(request, timeout=settings.ringfm_timeout_seconds) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except HTTPError as exc:
        logger.warning("partner RingFM upstream HTTP failure status=%s path=%s", exc.code, urlsplit(path).path)
        if int(exc.code) in {408, 504}:
            raise PartnerAPIError(504, "RINGFM_TIMEOUT", "RingFM did not respond within the time limit")
        raise PartnerAPIError(502, "RINGFM_UPSTREAM_ERROR", "RingFM upstream request failed")
    except (URLError, TimeoutError) as exc:
        logger.warning("partner RingFM upstream unavailable type=%s path=%s", type(exc).__name__, urlsplit(path).path)
        raise PartnerAPIError(502, "RINGFM_UPSTREAM_ERROR", "RingFM upstream request failed")
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("partner RingFM upstream response invalid type=%s path=%s", type(exc).__name__, urlsplit(path).path)
        raise PartnerAPIError(502, "UPSTREAM_CONTRACT_ERROR", "RingFM returned an invalid response")
    if not isinstance(payload, dict):
        raise PartnerAPIError(502, "UPSTREAM_CONTRACT_ERROR", "RingFM returned an invalid response")
    return payload


def _claim_ringfm_slot(db: Session, access: PartnerAccess, days: int) -> None:
    initialize_schema(db)
    now = _now()
    period_start = now.replace(second=0, microsecond=0)
    # Row locking makes the check transactional in MySQL; SQLite serializes writes in its transaction.
    lock_clause = "" if db.get_bind().dialect.name == "sqlite" else " for update"
    row = db.execute(text(f"""select * from openapi_ringfm_rate_window where partner_id=:partner and internal_user_id=:user and days=:days{lock_clause}"""), {"partner": access.partner_id, "user": access.internal_user_id, "days": days}).mappings().first()
    maximum = max(1, int(settings.openapi_ringfm_rate_per_minute))
    max_concurrent = max(1, int(settings.openapi_ringfm_max_concurrent))
    if not row or _as_datetime(row["window_started_at"]) != period_start:
        if row:
            db.execute(text("""update openapi_ringfm_rate_window set window_started_at=:now,request_count=1,in_flight=1,update_time=:now
              where partner_id=:partner and internal_user_id=:user and days=:days"""), {"partner": access.partner_id, "user": access.internal_user_id, "days": days, "now": period_start})
        else:
            try:
                db.execute(text("""insert into openapi_ringfm_rate_window(partner_id,internal_user_id,days,window_started_at,request_count,in_flight,update_time)
                  values(:partner,:user,:days,:now,1,1,:now)"""), {"partner": access.partner_id, "user": access.internal_user_id, "days": days, "now": period_start})
                db.commit()
            except IntegrityError:
                # Another worker created the first window row while this request
                # was checking it.  Re-read it under the normal row lock.
                db.rollback()
                return _claim_ringfm_slot(db, access, days)
            return
        db.commit()
        return
    if int(row["request_count"]) >= maximum or int(row["in_flight"]) >= max_concurrent:
        db.rollback()
        raise PartnerAPIError(429, "RATE_LIMITED", "RingFM request limit reached", retry_after=max(1, 60 - now.second))
    db.execute(text("""update openapi_ringfm_rate_window set request_count=request_count+1,in_flight=in_flight+1,update_time=:now
      where partner_id=:partner and internal_user_id=:user and days=:days"""), {"partner": access.partner_id, "user": access.internal_user_id, "days": days, "now": now})
    db.commit()


def _release_ringfm_slot(db: Session, access: PartnerAccess, days: int) -> None:
    try:
        db.execute(text("""update openapi_ringfm_rate_window set in_flight=case when in_flight>0 then in_flight-1 else 0 end,update_time=:now
          where partner_id=:partner and internal_user_id=:user and days=:days"""), {"partner": access.partner_id, "user": access.internal_user_id, "days": days, "now": _now()})
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("partner RingFM slot release failed")


def ringfm_result(db: Session, access: PartnerAccess, *, days: Any, disease_id: str | None = None) -> dict[str, Any]:
    try:
        observation_days = int(days) if days not in (None, "") else 30
    except (TypeError, ValueError) as exc:
        raise PartnerAPIError(400, "INVALID_REQUEST", "days must be one of 7, 15, 30 or 90") from exc
    if observation_days not in SUPPORTED_DAYS:
        raise PartnerAPIError(400, "INVALID_REQUEST", "days must be one of 7, 15, 30 or 90")
    allowed_paths = _ringfm_allowed_paths()
    _claim_ringfm_slot(db, access, observation_days)
    requested_at = _now()
    try:
        path = f"/v1/me/ringfm/dashboard?{urlencode({'days': observation_days})}"
        if disease_id is not None:
            signal_id = str(disease_id).strip()
            if not signal_id:
                raise PartnerAPIError(400, "INVALID_REQUEST", "signal_id is required")
            path = f"/v1/me/ringfm/diseases/{quote(signal_id, safe='')}?{urlencode({'days': observation_days})}"
        payload = request_ringfm_payload(path, access.internal_user_id)
        received_at = _now()
    finally:
        _release_ringfm_slot(db, access, observation_days)
    reauthorize(db, access, "ringfm:read")
    public_payload: dict[str, Any] = {}
    metadata_log: list[dict[str, str]] = []
    for path in allowed_paths:
        exists, value = _get_path(payload, path)
        if exists:
            _put_path(public_payload, path, value)
        else:
            metadata_log.append({"code": "ALLOWLIST_FIELD_MISSING", "message": f"RingFM field {path} was not present"})
    def metadata_value(*names: str):
        for name in names:
            if name in payload:
                return payload[name]
            data = payload.get("data")
            if isinstance(data, dict) and name in data:
                return data[name]
        return None
    data_cutoff = metadata_value("data_cutoff", "dataCutoff")
    algorithm_version = metadata_value("algorithm_version", "algorithmVersion")
    source_result_id = metadata_value("source_result_id", "sourceResultId", "result_id", "resultId")
    for label, value in (("DATA_CUTOFF_UNAVAILABLE", data_cutoff), ("ALGORITHM_VERSION_UNAVAILABLE", algorithm_version), ("SOURCE_RESULT_ID_UNAVAILABLE", source_result_id)):
        if value is None:
            metadata_log.append({"code": label, "message": "RingFM did not provide this metadata"})
    return {
        "user_id": access.user_id, "observation_window_days": observation_days,
        "requested_at": to_rfc3339(requested_at.replace(tzinfo=timezone.utc)),
        "received_at": to_rfc3339(received_at.replace(tzinfo=timezone.utc)),
        "data_cutoff": _json_scalar(data_cutoff), "algorithm_version": _json_scalar(algorithm_version),
        "source_result_id": _json_scalar(source_result_id), "result_persisted": False,
        "ringfm_payload": public_payload, "metadata_quality_log": metadata_log,
    }


def audit_event(
    db: Session, *, request_id: str, endpoint: str, access: PartnerAccess | None,
    status_code: int, result_code: str, record_count: int | None, duration_ms: int,
    range_start: datetime | None = None, range_end: datetime | None = None,
) -> None:
    """Best-effort audit; never serializes bearer tokens or medical payloads."""
    try:
        initialize_schema(db)
        db.execute(text("""insert into openapi_partner_audit(request_id,partner_id,internal_user_id,endpoint,range_start,range_end,
          scopes_json,purpose,consent_revision,status_code,result_code,record_count,duration_ms,create_time)
          values(:request_id,:partner,:user,:endpoint,:start,:end,:scopes,:purpose,:revision,:status,:code,:count,:duration,:now)"""), {
            "request_id": request_id, "partner": access.partner_id if access else None,
            "user": access.internal_user_id if access else None, "endpoint": endpoint, "start": range_start, "end": range_end,
            "scopes": _json(sorted(access.scopes)) if access else None, "purpose": access.purpose if access else None,
            "revision": access.consent_revision if access else None, "status": status_code, "code": result_code,
            "count": record_count, "duration": duration_ms, "now": _now(),
        })
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("partner OpenAPI audit write failed")
