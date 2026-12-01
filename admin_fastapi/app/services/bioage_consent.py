"""Local audit trail for explicit PPG biological-age consent."""

from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import BigInteger, Column, DateTime, MetaData, String, Table, Text, func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

CONSENT_VERSION = "ppg-bioage-2.0"
BASE_PURPOSES = ["age_calculation", "age_result_return", "data_storage"]
PURPOSES = BASE_PURPOSES + ["biological_age_calculation", "health_guidance", "pdf_result_return", "ppg_age_research"]

metadata = MetaData()
bioage_consent = Table(
    "h5_bioage_consent", metadata,
    Column("user_id", BigInteger, primary_key=True),
    Column("status", String(20), nullable=False, server_default="active"),
    Column("version", String(40), nullable=False),
    Column("purposes_json", Text, nullable=False),
    Column("accepted_at", DateTime, nullable=False),
    Column("created_at", DateTime, nullable=False, server_default=func.current_timestamp()),
    Column("updated_at", DateTime, nullable=False, server_default=func.current_timestamp()),
)

_schema_lock = threading.Lock()
_schema_initialized = False

def _ensure_schema(db: Session) -> None:
    global _schema_initialized
    if _schema_initialized:
        return
    with _schema_lock:
        if not _schema_initialized:
            metadata.create_all(bind=db.get_bind(), checkfirst=True)
            _schema_initialized = True

def _is_table_definition_race(exc: OperationalError) -> bool:
    original = getattr(exc, "orig", None)
    code = original.args[0] if original is not None and getattr(original, "args", None) else None
    return code == 1412 or "Table definition has changed" in str(exc)

def _consent_row(db: Session, user_id: int):
    for attempt in range(2):
        try:
            return db.execute(select(bioage_consent).where(bioage_consent.c.user_id == int(user_id))).mappings().first()
        except OperationalError as exc:
            db.rollback()
            if attempt or not _is_table_definition_race(exc):
                raise
            time.sleep(0.05)
    return None

def get_consent(db: Session, user_id: int) -> dict[str, Any] | None:
    _ensure_schema(db)
    row = _consent_row(db, user_id)
    if not row:
        return None
    return {"granted": row["status"] == "active", "status": row["status"], "version": row["version"],
            "purposes": json.loads(row["purposes_json"] or "[]"),
            "acceptedAt": row["accepted_at"].isoformat() if row["accepted_at"] else None}

def grant_consent(db: Session, user_id: int) -> dict[str, Any]:
    _ensure_schema(db)
    current = get_consent(db, user_id)
    if is_current(current):
        return current
    accepted_at = datetime.now(timezone(timedelta(hours=8))).replace(tzinfo=None)
    existing_row = _consent_row(db, user_id)
    existing = existing_row["user_id"] if existing_row else None
    values = {"status": "active", "version": CONSENT_VERSION,
              "purposes_json": json.dumps(PURPOSES, ensure_ascii=False),
              "accepted_at": accepted_at, "updated_at": accepted_at}
    if existing is None:
        db.execute(bioage_consent.insert().values(user_id=int(user_id), created_at=accepted_at, **values))
    else:
        db.execute(bioage_consent.update().where(bioage_consent.c.user_id == int(user_id)).values(**values))
    db.commit()
    return get_consent(db, user_id) or {"granted": True, "version": CONSENT_VERSION, "purposes": PURPOSES}


def is_current(consent: dict[str, Any] | None) -> bool:
    return bool(consent and consent.get("granted") and consent.get("version") == CONSENT_VERSION
                and set(PURPOSES).issubset(consent.get("purposes") or []))
