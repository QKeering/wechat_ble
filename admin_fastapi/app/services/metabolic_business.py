"""Consent-scoped metabolic business operations; no client-supplied research identity."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, timezone
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import BigInteger, Column, Integer, MetaData, String, Table, Text, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services import metabolic_client as client, metabolic_gateway as gateway

VERSION = "metabolic-1.0"
PURPOSES = ["metabolic_inference", "metabolic_result_return", "data_storage"]
TEXT = "在你主动同意后，将确认的档案和授权起点后的可核验健康资料用于代谢研究观察、结果返回和数据存储。真实模型尚未开放时仅整理实测与模型状态，不用于诊断。不同意不影响其他功能；可撤回授权，相关代谢资料与报告将失效。不会默认用于模型训练。"
metadata = MetaData()
consents = Table("app_metabolic_consent", metadata,
    Column("scope", String(80), primary_key=True), Column("user_id", BigInteger, nullable=False, index=True),
    Column("data_kind", String(16), nullable=False), Column("epoch", String(40), nullable=False),
    Column("state", String(24), nullable=False), Column("payload_json", Text, nullable=False),
    Column("fingerprint", String(64), nullable=False), Column("accepted_at", String(40), nullable=False),
    Column("revoked_at", String(40)), Column("touch", Integer, nullable=False, default=0))
jobs = Table("app_metabolic_request", metadata,
    Column("request_id", String(64), primary_key=True), Column("scope", String(80), nullable=False, index=True),
    Column("epoch", String(40), nullable=False), Column("operation", String(20), nullable=False),
    Column("body_json", Text, nullable=False), Column("body_hash", String(64), nullable=False),
    Column("state", String(24), nullable=False), Column("attempts", Integer, nullable=False, default=0),
    Column("result_json", Text), Column("error_code", String(160)), Column("upstream_request_id", String(160)))


def initialize_schema(db: Session) -> None:
    metadata.create_all(db.get_bind(), checkfirst=True)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def frozen(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def fail(message: str, status=409, code="metabolic_action_required"):
    raise gateway.MetabolicError(message, status=status, detail=code)


def _ids(value: str) -> set[str]:
    return {item.strip() for item in value.split(",") if item.strip()}


def feature(user_id: int) -> tuple[str, str]:
    allowed = _ids(settings.metabolic_enabled_user_ids)
    if str(user_id) not in allowed and "*" not in allowed:
        fail("此功能暂未开放", 403, "metabolic_feature_disabled")
    kind = "synthetic" if str(user_id) in _ids(settings.metabolic_synthetic_user_ids) else "real"
    return f"{int(user_id)}:{kind}", kind


def _row(db: Session, scope: str, *, lock=False):
    statement = select(consents).where(consents.c.scope == scope)
    if lock:
        statement = statement.with_for_update()
    row = db.execute(statement).mappings().first()
    if row and lock:
        # SQLite ignores FOR UPDATE. This write also takes its transaction lock.
        db.execute(consents.update().where(consents.c.scope == scope).values(touch=consents.c.touch + 1))
    return row


def _active(db: Session, user_id: int):
    initialize_schema(db)
    scope, kind = feature(user_id)
    row = _row(db, scope, lock=True)
    if not row or row["state"] != "granted" or json.loads(row["payload_json"])["consent"]["version"] != VERSION:
        fail("代谢授权尚未生效或已撤回", 403, "metabolic_consent_required")
    return row, kind


def consent_status(row) -> dict:
    if not row:
        return {"state": "required", "textVersion": VERSION, "text": TEXT, "purposes": PURPOSES}
    payload = json.loads(row["payload_json"])
    return {"state": row["state"], "textVersion": VERSION, "text": TEXT, "purposes": PURPOSES,
            "acceptedAt": row["accepted_at"], "historyFrom": payload["consent"]["history_from"],
            "revokedAt": row["revoked_at"], "profile": payload["profile"] if row["state"] == "granted" else None}


def capabilities(db: Session, user_id: int) -> dict:
    try:
        scope, kind = feature(user_id)
    except gateway.MetabolicError:
        return {"schemaVersion": "app-metabolic-1.0", "featureAccess": False, "consentState": "required", "allowedActions": []}
    initialize_schema(db)
    raw = client.capabilities()
    row = _row(db, scope)
    state = row["state"] if row else "required"
    return {"schemaVersion": raw.get("schema_version"), "featureAccess": True, "dataKind": kind,
            "consentState": state, "consent": consent_status(row),
            "realModelRelease": raw.get("real_model_release"), "consumerRelease": raw.get("consumer_release") is True,
            "clinicalValidation": raw.get("clinical_validation") is True,
            "allowedActions": (["view_synthetic"] if kind == "synthetic" else []) +
                ((["read", "history", "prepare", "assess", "revoke"] + (["pdf"] if kind == "synthetic" or settings.metabolic_real_pdf_enabled else [])) if state == "granted" else ["consent"] if state in {"required", "revoked", "pending"} else ["revoke"])}


def validate_consent(body: dict) -> tuple[dict, str]:
    if body.get("agreed") is not True or body.get("profileConfirmed") is not True or body.get("textVersion") != VERSION:
        fail("请本人确认资料并同意当前用途文本", 422, "metabolic_explicit_consent_required")
    profile = body["profile"]
    try:
        dob = date.fromisoformat(profile["dob"])
        today = datetime.now(timezone.utc).date()
        age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        if not 18 <= age <= 110:
            raise ValueError("age")
        ZoneInfo(profile["timezone"])
        history = datetime.fromisoformat(body["historyFrom"].replace("Z", "+00:00"))
        if history.tzinfo is None or history > datetime.now(timezone.utc):
            raise ValueError("history")
    except (KeyError, ValueError, ZoneInfoNotFoundError) as exc:
        fail("请核对出生日期、时区与授权历史起点", 422, "metabolic_invalid_profile")
    mapped = {"dob": profile["dob"], "timezone": profile["timezone"], "sex": profile["sex"]}
    for source, target in (("heightCm", "height_cm"), ("weightKg", "weight_kg"), ("menopauseStage", "menopause_stage")):
        if profile.get(source) is not None:
            mapped[target] = profile[source]
    return mapped, history.astimezone(timezone.utc).isoformat()


def _job(db: Session, row, operation: str, key: str, body: dict):
    identity = frozen([row["scope"], row["epoch"], operation, key])
    request_id = "metreq-" + hashlib.sha256(identity.encode()).hexdigest()[:48]
    text = frozen(body)
    digest = hashlib.sha256(text.encode()).hexdigest()
    existing = db.execute(select(jobs).where(jobs.c.request_id == request_id)).mappings().first()
    if existing and existing["body_hash"] != digest:
        fail("同一操作键的内容不一致", 409, "metabolic_idempotency_conflict")
    if not existing:
        try:
            db.execute(jobs.insert().values(request_id=request_id, scope=row["scope"], epoch=row["epoch"],
                operation=operation, body_json=text, body_hash=digest, state="pending", attempts=0))
            db.commit()  # Freeze exact payload before any network side effect.
        except IntegrityError:
            db.rollback()
        existing = db.execute(select(jobs).where(jobs.c.request_id == request_id)).mappings().one()
        if existing["body_hash"] != digest:
            fail("同一操作键的内容不一致", 409, "metabolic_idempotency_conflict")
    return request_id


def request_status(db: Session, user_id: int, request_id: str) -> dict:
    initialize_schema(db)
    scope, _ = feature(user_id)
    row = _row(db, scope)
    job = db.execute(select(jobs).where(jobs.c.request_id == request_id, jobs.c.scope == scope)).mappings().first()
    if not job or not row or job["epoch"] != row["epoch"]:
        fail("未找到本次操作", 404, "metabolic_request_not_found")
    blocked = row["state"] in {"revoking", "revoked"} and job["operation"] != "revoke"
    return {"requestId": request_id, "state": "cancelled" if blocked else job["state"],
            "operation": job["operation"], "result": None if blocked or not job["result_json"] else json.loads(job["result_json"]),
            "retryable": not blocked and job["state"] in {"pending", "unknown"} and job["attempts"] < 5,
            "errorCode": job["error_code"], "upstreamRequestId": job["upstream_request_id"]}


def _run(db: Session, user_id: int, request_id: str, invoke: Callable[[dict, str], dict]) -> dict:
    scope, kind = feature(user_id)
    row = _row(db, scope, lock=True)
    job = db.execute(select(jobs).where(jobs.c.request_id == request_id, jobs.c.scope == scope).with_for_update()).mappings().one()
    allowed_state = {"consent": {"pending", "granted"}, "revoke": {"revoking", "revoked"}}.get(job["operation"], {"granted"})
    if not row or row["epoch"] != job["epoch"] or row["state"] not in allowed_state:
        db.rollback()
        fail("授权已变化，本次操作不再可用", 403, "metabolic_consent_changed")
    if job["state"] == "succeeded":
        db.commit()
        return request_status(db, user_id, request_id)
    if job["state"] == "action_required" or job["attempts"] >= 5:
        db.commit()
        return request_status(db, user_id, request_id)
    db.execute(jobs.update().where(jobs.c.request_id == request_id).values(attempts=job["attempts"] + 1))
    try:
        result = invoke(json.loads(job["body_json"]), kind)
        if job["operation"] == "consent":
            if result.get("state") != "accepted":
                fail("授权结果暂未确认", 502, "metabolic_invalid_consent_response")
            db.execute(consents.update().where(consents.c.scope == scope).values(state="granted"))
        if job["operation"] == "revoke":
            if result.get("state") != "revoked":
                fail("撤回结果暂未确认", 502, "metabolic_invalid_revoke_response")
            reference_snapshots = metadata.tables.get("app_metabolic_reference_snapshot")
            if reference_snapshots is not None:
                db.execute(reference_snapshots.delete().where(reference_snapshots.c.scope == scope))
            evidence = json.loads(row["payload_json"])
            evidence["profile"] = {}  # Retain consent time/version/purposes, not its personal profile cache.
            db.execute(consents.update().where(consents.c.scope == scope).values(state="revoked", revoked_at=now(), payload_json=frozen(evidence)))
            db.execute(jobs.update().where(jobs.c.scope == scope, jobs.c.operation != "revoke").values(result_json=None, body_json="{}", state="cancelled"))
        db.execute(jobs.update().where(jobs.c.request_id == request_id).values(state="succeeded", result_json=frozen(result), error_code=None, upstream_request_id=None))
    except gateway.MetabolicError as exc:
        state = "unknown" if exc.status in {429, 502, 503, 504} else "action_required"
        db.execute(jobs.update().where(jobs.c.request_id == request_id).values(state=state, error_code=exc.detail, upstream_request_id=exc.request_id))
        if exc.status == 403 and job["operation"] in {"assessment", "upload"}:
            db.execute(consents.update().where(consents.c.scope == scope).values(state="revoking"))
    db.commit()
    return request_status(db, user_id, request_id)


def grant(db: Session, user_id: int, body: dict) -> dict:
    initialize_schema(db)
    scope, kind = feature(user_id)
    profile, history = validate_consent(body)
    fingerprint = hashlib.sha256(frozen([profile, history, VERSION]).encode()).hexdigest()
    row = _row(db, scope, lock=True)
    if row and row["state"] != "revoked":
        if row["fingerprint"] != fingerprint or row["state"] == "revoking":
            db.rollback()
            fail("资料变更或撤回尚需核查，请勿重复授权", 409, "metabolic_profile_conflict")
        if row["state"] == "granted":
            db.commit()
            return {"state": "succeeded", "consent": consent_status(row)}
    else:
        accepted = now()
        if row and row["revoked_at"] and accepted <= row["revoked_at"]:
            fail("服务端时间早于撤回记录，请联系支持", 422, "metabolic_invalid_consent_time")
        epoch = uuid4().hex
        payload = {"profile": profile, "consent": {"version": VERSION, "reference": "qkeer-metabolic-" + epoch,
            "accepted_at": accepted, "history_from": history, "purposes": PURPOSES}}
        values = dict(scope=scope, user_id=user_id, data_kind=kind, epoch=epoch, state="pending",
            payload_json=frozen(payload), fingerprint=fingerprint, accepted_at=accepted, revoked_at=None, touch=0)
        if row:
            db.execute(consents.update().where(consents.c.scope == scope).values(**values))
        else:
            try:
                db.execute(consents.insert().values(**values))
            except IntegrityError:
                db.rollback()
                fail("授权提交中，请刷新后重试", 409, "metabolic_consent_in_progress")
        db.commit()
        row = _row(db, scope)
    payload = json.loads(row["payload_json"])
    request_id = _job(db, row, "consent", "grant", payload)
    def invoke(original, kind):
        result = gateway.json_request(client.user_path(user_id) + "/consent?data_kind=" + kind, method="PUT", payload=original)
        return {"state": result.get("state"), "replayed": result.get("replayed") is True}
    return _run(db, user_id, request_id, invoke)


def revoke(db: Session, user_id: int) -> dict:
    initialize_schema(db)
    scope, _ = feature(user_id)
    row = _row(db, scope, lock=True)
    if not row:
        db.commit()
        return {"state": "succeeded", "result": {"state": "revoked"}}
    if row["state"] not in {"granted", "revoking", "revoked", "pending"}:
        fail("授权状态待核查")
    if row["state"] != "revoked":
        db.execute(consents.update().where(consents.c.scope == scope).values(state="revoking"))
        db.commit()  # Barrier: block reads/uploads/calculation even when revoke times out.
    request_id = _job(db, row, "revoke", "revoke", {})
    def invoke(_, kind):
        result = gateway.json_request(client.user_path(user_id) + "/consent/revoke?data_kind=" + kind, method="POST")
        return {"state": result.get("state")}
    return _run(db, user_id, request_id, invoke)


def resume_consent(db: Session, user_id: int) -> dict:
    initialize_schema(db)
    scope, _ = feature(user_id)
    row = _row(db, scope)
    if not row or row["state"] != "pending":
        fail("没有待确认的授权提交", 409, "metabolic_no_pending_consent")
    job = db.execute(select(jobs).where(jobs.c.scope == scope, jobs.c.epoch == row["epoch"], jobs.c.operation == "consent")).mappings().first()
    if not job:
        # A crash between saving evidence and saving its operation is recoverable.
        request_id = _job(db, row, "consent", "grant", json.loads(row["payload_json"]))
    else:
        request_id = job["request_id"]
    def invoke(original, kind):
        result = gateway.json_request(client.user_path(user_id) + "/consent?data_kind=" + kind, method="PUT", payload=original)
        return {"state": result.get("state"), "replayed": result.get("replayed") is True}
    return _run(db, user_id, request_id, invoke)


def preparation(db: Session, user_id: int) -> dict:
    row, kind = _active(db, user_id)
    try:
        raw = gateway.json_request(client.user_path(user_id) + "/observations?data_kind=" + kind + "&offset=0&limit=1")
    except gateway.MetabolicError as exc:
        if exc.status == 403:
            db.execute(consents.update().where(consents.c.scope == row["scope"]).values(state="revoking"))
            db.commit()
        raise
    items = raw.get("items")
    if not isinstance(items, list):
        fail("数据收录状态暂未确认", 502, "metabolic_invalid_preparation")
    # Existence of input is not proof of complete windows or quality.
    result = {"consentState": "granted", "preparationState": "quality_pending" if items else "awaiting_verified_sources",
        "hasAcceptedInput": bool(items), "canAssess": bool(items), "sourceSyncState": "not_connected",
        "missingRequirements": ["verified_window_and_quality"], "consent": consent_status(row),
        "message": "已收录输入，窗口完整性及质量由评估逐项判断" if items else "尚无已核验收录资料，请等待数据来源接入；全面测量不能代替完整窗口"}
    db.commit()
    return result


def assess(db: Session, user_id: int, operation_key: str) -> dict:
    row, kind = _active(db, user_id)
    body = {"app_user_id": gateway.user_key(user_id), "data_kind": kind,
            "idempotency_key": "met-" + hashlib.sha256(frozen([row["epoch"], operation_key]).encode()).hexdigest()}
    request_id = _job(db, row, "assessment", operation_key, body)
    def invoke(original, expected_kind):
        raw = gateway.json_request("/assessments", method="POST", payload=original)
        if raw.get("data_kind") != expected_kind or not raw.get("assessment_id"):
            fail("评估快照不一致", 502, "metabolic_snapshot_mismatch")
        return client.normalize_assessment(raw, user_id=user_id)
    return _run(db, user_id, request_id, invoke)


def assess_formula(db: Session, user_id: int, operation_key: str, ppg: dict) -> dict:
    row, kind = _active(db, user_id)
    body = {"app_user_id": gateway.user_key(user_id), "data_kind": kind,
            "idempotency_key": "met-formula-" + hashlib.sha256(frozen([row["epoch"], operation_key]).encode()).hexdigest(),
            "calculation_mode": "ppg_formula_simulation", "ppg": ppg}
    request_id = _job(db, row, "assessment", operation_key, body)
    def invoke(original, expected_kind):
        raw = gateway.json_request("/assessments", method="POST", payload=original)
        if (raw.get("data_kind") != expected_kind or not raw.get("assessment_id") or
            raw.get("status") != "simulated" or raw.get("result_kind") != "formula_simulation" or
            raw.get("is_simulated") is not True or raw.get("calculation_mode") != "ppg_formula_simulation" or
            not raw.get("display_notice")):
            fail("公式模拟来源暂未确认", 502, "metabolic_formula_source_invalid")
        report = client.normalize_assessment(raw, user_id=user_id)
        if report.get("isSimulated") is not True or not report.get("displayNotice"):
            fail("公式模拟来源暂未确认", 502, "metabolic_formula_source_invalid")
        return report
    return _run(db, user_id, request_id, invoke)


def pdf(db: Session, user_id: int, assessment_id: str) -> bytes:
    def download(kind):
        if kind != "synthetic" and not settings.metabolic_real_pdf_enabled:
            fail("真实报告PDF尚未开放", 403, "metabolic_pdf_not_released")
        return client.pdf(user_id, kind, assessment_id)
    # A local release guard is not an upstream consent failure.
    _, kind = feature(user_id)
    if kind != "synthetic" and not settings.metabolic_real_pdf_enabled:
        fail("真实报告PDF尚未开放", 403, "metabolic_pdf_not_released")
    return read(db, user_id, download)


def read(db: Session, user_id: int, action: Callable[[str], Any]):
    _, kind = _active(db, user_id)
    try:
        result = action(kind)
        db.commit()
        return result
    except gateway.MetabolicError as exc:
        # Upstream withdrawal/expiry must invalidate local access, not look empty.
        if exc.status == 403:
            scope, _ = feature(user_id)
            db.execute(consents.update().where(consents.c.scope == scope).values(state="revoking"))
            db.commit()
        else:
            db.rollback()
        raise


def submit_verified_batch(db: Session, user_id: int, source_key: str, records: list[dict]) -> dict:
    """Internal ingestion hook only; never exposed as a client upload endpoint.

    Caller must supply audited source records with real windows/quality. No
    current daily-summary adapter can fabricate these. Keep raw_ppg disabled.
    """
    row, kind = _active(db, user_id)
    if not source_key or not 1 <= len(records) <= 2000 or any(item.get("kind") not in {"ring", "lab", "cgm", "context", "meal"} for item in records):
        fail("资料来源或记录类型无效", 422, "metabolic_invalid_batch")
    body = {"idempotency_key": "met-batch-" + hashlib.sha256(frozen([row["epoch"], source_key]).encode()).hexdigest(), "records": records}
    request_id = _job(db, row, "upload", source_key, body)
    def invoke(original, kind):
        result = gateway.json_request(client.user_path(user_id) + "/observations:batch?data_kind=" + kind, method="POST", payload=original)
        items = result.get("items")
        if not isinstance(items, list) or len(items) != len(original["records"]) or any(not isinstance(item, dict) or type(item.get("position")) is not int or item.get("status") not in {"accepted", "duplicate", "rejected"} for item in items) or sorted(item["position"] for item in items) != list(range(len(original["records"]))):
            fail("逐条收录结果暂未确认", 502, "metabolic_invalid_receipt")
        rejected = [item for item in items if item.get("status") not in {"accepted", "duplicate"}]
        return {"state": "partial" if rejected else "accepted", "acceptedCount": sum(item["status"] == "accepted" for item in items),
                "duplicateCount": sum(item["status"] == "duplicate" for item in items), "rejectedCount": len(rejected),
                "items": [{"position": item["position"], "status": item["status"], "error": item.get("error") if isinstance(item.get("error"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", item["error"]) else None} for item in items]}
    return _run(db, user_id, request_id, invoke)
