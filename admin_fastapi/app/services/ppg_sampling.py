"""L19 demo transport adapter. Source samples remain independent of 50 Hz model input."""
import json
from datetime import datetime, timezone
from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, Text, select, func
from sqlalchemy.dialects.mysql import LONGTEXT

metadata = MetaData()
captures = Table("h5_ppg_source_capture", metadata,
    Column("capture_id", String(64), primary_key=True),
    Column("user_id", Integer, nullable=False, index=True),
    Column("source_hz", Integer, nullable=False),
    Column("target_hz", Integer, nullable=False),
    Column("source_json", Text().with_variant(LONGTEXT(), "mysql"), nullable=False),
    Column("created_at", DateTime, nullable=False))


def initialize_schema(db):
    metadata.create_all(db.get_bind())


def to_50(samples, source_hz):
    if source_hz == 50:
        return list(samples)
    if source_hz != 25:
        raise ValueError("Only verified 25 or 50 Hz input is supported")
    # Equal N/fs window duration. Last half-sample is held at the final value.
    result = []
    for i, value in enumerate(samples):
        result.extend((value, (value + samples[i + 1]) / 2 if i + 1 < len(samples) else value))
    return result


def save_source(db, capture_id, user_id, source_hz, payload):
    db.execute(captures.insert().values(capture_id=capture_id, user_id=user_id,
        source_hz=source_hz, target_hz=50 if source_hz in (25, 50) else source_hz,
        source_json=json.dumps(payload, ensure_ascii=False, allow_nan=False),
        created_at=datetime.now(timezone.utc).replace(tzinfo=None)))
    db.commit()


def mark_result(db, capture_id, result):
    source = db.execute(select(captures.c.source_json).where(captures.c.capture_id == capture_id)).scalar_one_or_none()
    if source is None:
        return
    payload = json.loads(source)
    payload["assessment"] = result
    db.execute(captures.update().where(captures.c.capture_id == capture_id).values(source_json=json.dumps(payload, ensure_ascii=False, allow_nan=False)))
    db.commit()


def describe(row, detail=False):
    payload = json.loads(row["source_json"])
    points = len(payload.get("infrared_samples") or [])
    hz = row["source_hz"]
    result = {"captureId": row["capture_id"], "userId": row["user_id"],
        "sourceHz": hz, "targetHz": row["target_hz"], "sampleCount": points,
        "durationSeconds": round(points / hz, 3) if hz else None,
        "capturedAt": payload.get("captured_at"), "createdAt": str(row["created_at"]),
        "deviceModel": payload.get("device_model"), "firmwareVersion": payload.get("firmware_version"),
        "assessment": payload.get("assessment") or {"status": "stored"},
        "diagnostics": payload.get("capture_diagnostics") or {}}
    if detail:
        result["source"] = payload
    return result


def admin_list(db, user_id=None, page=1, size=10):
    conditions = [captures.c.user_id == user_id] if user_id is not None else []
    total = db.execute(select(func.count()).select_from(captures).where(*conditions)).scalar_one()
    rows = db.execute(select(captures).where(*conditions).order_by(captures.c.created_at.desc(), captures.c.capture_id.desc()).limit(size).offset((page-1)*size)).mappings().all()
    return [describe(row) for row in rows], total


def admin_detail(db, capture_id, user_id):
    row = db.execute(select(captures).where(captures.c.capture_id == capture_id, captures.c.user_id == user_id)).mappings().first()
    return describe(row, detail=True) if row else None
