"""Durable, consent-scoped empty-input initialization before PPG uploads."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import BigInteger, Column, Integer, MetaData, String, Table, Text, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services import bioage_client, bioage_consent

metadata = MetaData()
logger = logging.getLogger("qkeer.bioage")
jobs = Table(
    "h5_bioage_onboarding", metadata,
    Column("job_key", String(64), primary_key=True),
    Column("user_id", BigInteger, nullable=False, index=True),
    Column("state", String(32), nullable=False),
    Column("request_json", Text, nullable=False),
    Column("request_hash", String(64), nullable=False),
    Column("result_json", Text),
    Column("attempts", Integer, nullable=False, default=0),
    Column("error_code", String(160)),
    Column("http_status", Integer),
)


def profile_for(user: dict) -> dict[str, Any]:
    try:
        dob = date.fromisoformat(str(user.get("birthday") or "")[:10])
        if dob > date.today():
            raise ValueError("future birthday")
        zone = str(user.get("timezone") or "Asia/Shanghai")
        if zone != "Asia/Shanghai":
            ZoneInfo(zone)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise bioage_client.BioageError("请完善真实出生日期和有效时区。", status=422, detail="profile_incomplete") from exc
    sex = {1: "male", 2: "female", "1": "male", "2": "female",
           "male": "male", "female": "female", "other": "other"}.get(user.get("sex"), "unknown")
    return {"dob": dob.isoformat(), "timezone": zone, "sex": sex, "menopause_stage": "unknown"}


def initialize(db: Session, user: dict) -> dict[str, Any]:
    user_id = int(user["id"])
    consent = bioage_consent.get_consent(db, user_id)
    if not bioage_consent.is_current(consent):
        raise bioage_client.BioageError("请确认基础年龄及 PPG 生物年龄用途授权。", status=403, detail="ppg_consent_required")
    profile = profile_for(user)
    accepted = datetime.fromisoformat(str(consent["acceptedAt"]).replace("Z", "+00:00"))
    # Legacy local audit rows were written using the application's China time.
    if accepted.tzinfo is None:
        accepted = accepted.replace(tzinfo=timezone(timedelta(hours=8)))
    if accepted > datetime.now(timezone.utc):
        raise bioage_client.BioageError("授权时间无效，请核对服务端时钟。", status=422, detail="invalid_consent_time")
    owner = bioage_client.app_user_key(user_id)
    data_kind = bioage_client.data_kind_for_user(user_id)
    identity = ["business-user-id-v1", settings.bioage_base_url.rstrip("/"), settings.bioage_basic_username, owner, data_kind, consent["version"], accepted.isoformat()]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    metadata.create_all(db.get_bind(), checkfirst=True)
    existing = db.execute(select(jobs).where(jobs.c.job_key == key)).mappings().first()
    if not existing:
        base = {"reference": f"qkeer-consent-{key[:40]}", "version": consent["version"],
                "accepted_at": accepted.isoformat(), "history_from": accepted.isoformat()}
        payload = {
            "schema_version": "app-bioage-1.0", "app_user_id": owner, "data_kind": data_kind,
            "idempotency_key": f"init-bio-{key}", "profile": profile,
            "consent": dict(base, purposes=bioage_consent.BASE_PURPOSES),
            "bio_consent": dict(base, purposes=[p for p in bioage_consent.PURPOSES if p not in bioage_consent.BASE_PURPOSES]),
            "observations": [],
        }
        frozen = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        try:
            db.execute(jobs.insert().values(job_key=key, user_id=user_id, state="pending", request_json=frozen,
                       request_hash=hashlib.sha256(frozen.encode()).hexdigest(), attempts=0))
            db.commit()
        except IntegrityError:
            db.rollback()  # Another worker froze this exact consent first.
    # MySQL row lock serializes workers across processes. Network requests use
    # the persisted body even after a crash/timeout; upstream idempotency is final.
    row = db.execute(select(jobs).where(jobs.c.job_key == key).with_for_update()).mappings().one()
    if row["state"] == "ready":
        result = json.loads(row["result_json"])
        db.commit()
        return result
    if row["state"] == "action_required" or row["attempts"] >= 5:
        db.commit()
        raise bioage_client.BioageError("建档需要核对资料、授权或服务配置，请联系支持处理。",
                                      status=409, detail="onboarding_action_required")
    payload = json.loads(row["request_json"])
    logger.warning("BioAge initialize method=POST path=/api/app-bioage-v1/assessments job=%s data_kind=%s attempt=%s",
                   key[:16], data_kind, row["attempts"] + 1)
    try:
        raw = bioage_client._json("/api/app-bioage-v1/assessments", method="POST", payload=payload)
        bioage_client.assert_owner(raw, user_id)
        if (raw.get("state") != "completed" or raw.get("data_kind") != data_kind
                or not raw.get("assessment_id") or not raw.get("profile_version")):
            raise bioage_client.BioageError("建档响应未通过校验。", status=502, detail="invalid_onboarding_response")
        result = {"state": "ready", "assessmentId": raw["assessment_id"],
                  "profileVersion": raw["profile_version"], "computedAt": raw.get("computed_at"),
                  "initializedAt": datetime.now(timezone.utc).isoformat()}
        db.execute(jobs.update().where(jobs.c.job_key == key).values(state="ready", attempts=row["attempts"] + 1,
                   result_json=json.dumps(result), error_code=None, http_status=200))
        db.commit()
        logger.warning("BioAge initialize completed job=%s status=200", key[:16])
        return result
    except bioage_client.BioageError as exc:
        retryable = exc.status in {429, 502, 503, 504} and exc.detail not in {"bioage_upstream_auth_failed", "invalid_onboarding_response"}
        state = "retryable_error" if retryable else "action_required"
        db.execute(jobs.update().where(jobs.c.job_key == key).values(state=state, attempts=row["attempts"] + 1,
                   error_code=exc.detail[:160], http_status=exc.status))
        db.commit()
        logger.warning("BioAge initialize failed job=%s status=%s error=%s request_id=%s",
                       key[:16], exc.status, exc.detail, exc.request_id)
        raise
