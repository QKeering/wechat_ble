"""Persistent, image-free reference records for ring-size recognition."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.services.crud import camelize_dict


TABLE_NAME = "ring_size_recognition_record"
MIN_RING_SIZE = 6
MAX_RING_SIZE = 13


def _json_dumps(value: Any) -> str:
    return json.dumps(value if value is not None else {}, ensure_ascii=False, default=str)


def _json_loads(value: Any) -> Any:
    if value in (None, ""):
        return None
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(value: Any, limit: int) -> str | None:
    value = str(value or "").strip()
    return value[:limit] if value else None


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def initialize_schema(db: Session) -> None:
    """Create the reference table on both the local SQLite and production MySQL databases."""
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        db.execute(
            text(
                f"""
                create table if not exists {TABLE_NAME} (
                  id integer primary key autoincrement,
                  user_id bigint not null,
                  target_finger varchar(32) null,
                  target_finger_label varchar(32) null,
                  status varchar(32) not null,
                  ring_size integer null,
                  inner_diameter_mm real null,
                  inner_circumference_mm real null,
                  measured_finger_diameter_mm real null,
                  measured_finger_width_mm real null,
                  wearing_position_diameter_mm real null,
                  knuckle_diameter_mm real null,
                  fitting_conversion_ratio real null,
                  reference_kind varchar(32) null,
                  provider varchar(64) null,
                  model varchar(128) null,
                  calculation_version varchar(64) null,
                  recognition_release varchar(64) null,
                  failure_code varchar(64) null,
                  failure_details text null,
                  result_data text not null,
                  image_file_size integer null,
                  elapsed_ms integer null,
                  corrected_ring_size integer null,
                  correction_note text null,
                  corrected_at datetime null,
                  create_time datetime not null
                )
                """
            )
        )
        for name, column in {
            "idx_ring_size_record_user": "user_id",
            "idx_ring_size_record_status": "status",
            "idx_ring_size_record_release": "recognition_release",
            "idx_ring_size_record_time": "create_time",
        }.items():
            db.execute(text(f"create index if not exists {name} on {TABLE_NAME} ({column})"))
    else:
        db.execute(
            text(
                f"""
                create table if not exists {TABLE_NAME} (
                  id bigint primary key auto_increment,
                  user_id bigint not null,
                  target_finger varchar(32) null,
                  target_finger_label varchar(32) null,
                  status varchar(32) not null,
                  ring_size int null,
                  inner_diameter_mm decimal(7,2) null,
                  inner_circumference_mm decimal(7,2) null,
                  measured_finger_diameter_mm decimal(7,2) null,
                  measured_finger_width_mm decimal(7,2) null,
                  wearing_position_diameter_mm decimal(7,2) null,
                  knuckle_diameter_mm decimal(7,2) null,
                  fitting_conversion_ratio decimal(6,4) null,
                  reference_kind varchar(32) null,
                  provider varchar(64) null,
                  model varchar(128) null,
                  calculation_version varchar(64) null,
                  recognition_release varchar(64) null,
                  failure_code varchar(64) null,
                  failure_details longtext null,
                  result_data longtext not null,
                  image_file_size int null,
                  elapsed_ms int null,
                  corrected_ring_size int null,
                  correction_note varchar(500) null,
                  corrected_at datetime null,
                  create_time datetime not null,
                  key idx_ring_size_record_user (user_id),
                  key idx_ring_size_record_status (status),
                  key idx_ring_size_record_release (recognition_release),
                  key idx_ring_size_record_time (create_time)
                ) engine=InnoDB default charset=utf8mb4
                """
            )
        )
    _ensure_correction_columns(db, dialect)
    db.commit()


def _ensure_correction_columns(db: Session, dialect: str) -> None:
    """Add correction fields for records created before user corrections were supported."""
    columns = {
        "corrected_ring_size": "integer null" if dialect == "sqlite" else "int null",
        "correction_note": "text null" if dialect == "sqlite" else "varchar(500) null",
        "corrected_at": "datetime null",
    }
    if dialect == "sqlite":
        existing = {
            str(row[1])
            for row in db.execute(text(f"pragma table_info({TABLE_NAME})")).all()
        }
        for name, definition in columns.items():
            if name not in existing:
                db.execute(text(f"alter table {TABLE_NAME} add column {name} {definition}"))
        return

    for name, definition in columns.items():
        try:
            db.execute(text(f"alter table {TABLE_NAME} add column {name} {definition}"))
            db.commit()
        except SQLAlchemyError:
            # Existing deployments can already have the column after a prior restart.
            db.rollback()


def store_record(
    db: Session,
    *,
    user_id: Any,
    result: dict[str, Any],
    image_file_size: int,
    elapsed_ms: int,
) -> int:
    """Store a measurement result, deliberately excluding the source image and file name."""
    try:
        normalized_user_id = int(user_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("识别记录缺少有效用户ID") from exc

    status = _text(result.get("status"), 32) or "error"
    values = {
        "user_id": normalized_user_id,
        "target_finger": _text(result.get("targetFinger"), 32),
        "target_finger_label": _text(result.get("targetFingerLabel"), 32),
        "status": status,
        "ring_size": int(result["ringSize"]) if result.get("ringSize") is not None else None,
        "inner_diameter_mm": _number(result.get("innerDiameterMm")),
        "inner_circumference_mm": _number(result.get("innerCircumferenceMm")),
        "measured_finger_diameter_mm": _number(result.get("measuredFingerDiameterMm")),
        "measured_finger_width_mm": _number(result.get("measuredFingerWidthMm")),
        "wearing_position_diameter_mm": _number(result.get("wearingPositionDiameterMm")),
        "knuckle_diameter_mm": _number(result.get("knuckleDiameterMm")),
        "fitting_conversion_ratio": _number(result.get("fittingConversionRatio")),
        "reference_kind": _text(result.get("referenceKind"), 32),
        "provider": _text(result.get("provider"), 64),
        "model": _text(result.get("model"), 128),
        "calculation_version": _text(result.get("calculationVersion"), 64),
        "recognition_release": _text(result.get("recognitionRelease"), 64),
        "failure_code": _text(result.get("failureCode"), 64),
        "failure_details": _json_dumps(result.get("failureDetails")) if result.get("failureDetails") is not None else None,
        "result_data": _json_dumps(result),
        "image_file_size": max(0, int(image_file_size)),
        "elapsed_ms": max(0, int(elapsed_ms)),
        "create_time": _now(),
    }
    statement = text(
        f"""
        insert into {TABLE_NAME} (
          user_id, target_finger, target_finger_label, status, ring_size,
          inner_diameter_mm, inner_circumference_mm, measured_finger_diameter_mm,
          measured_finger_width_mm, wearing_position_diameter_mm, knuckle_diameter_mm,
          fitting_conversion_ratio, reference_kind, provider, model, calculation_version,
          recognition_release, failure_code, failure_details, result_data,
          image_file_size, elapsed_ms, create_time
        ) values (
          :user_id, :target_finger, :target_finger_label, :status, :ring_size,
          :inner_diameter_mm, :inner_circumference_mm, :measured_finger_diameter_mm,
          :measured_finger_width_mm, :wearing_position_diameter_mm, :knuckle_diameter_mm,
          :fitting_conversion_ratio, :reference_kind, :provider, :model, :calculation_version,
          :recognition_release, :failure_code, :failure_details, :result_data,
          :image_file_size, :elapsed_ms, :create_time
        )
        """
    )
    insert_result = db.execute(statement, values)
    db.commit()
    return int(insert_result.lastrowid or 0)


def _filters(query: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    for request_key, column in {
        "userId": "user_id",
        "targetFinger": "target_finger",
        "status": "status",
        "ringSize": "ring_size",
        "recognitionRelease": "recognition_release",
        "failureCode": "failure_code",
    }.items():
        value = query.get(request_key)
        if value not in (None, ""):
            clauses.append(f"{column}=:{request_key}")
            params[request_key] = value
    keyword = str(query.get("keyword") or "").strip()
    if keyword:
        clauses.append("(target_finger_label like :keyword or provider like :keyword or model like :keyword or failure_code like :keyword)")
        params["keyword"] = f"%{keyword}%"
    begin_time = query.get("beginTime") or query.get("params[beginTime]")
    end_time = query.get("endTime") or query.get("params[endTime]")
    if begin_time:
        clauses.append("create_time >= :beginTime")
        params["beginTime"] = begin_time
    if end_time:
        clauses.append("create_time <= :endTime")
        params["endTime"] = f"{end_time} 23:59:59" if len(str(end_time)) == 10 else end_time
    has_correction = query.get("hasCorrection")
    if has_correction not in (None, ""):
        if str(has_correction).lower() in {"1", "true", "yes"}:
            clauses.append("corrected_ring_size is not null")
        elif str(has_correction).lower() in {"0", "false", "no"}:
            clauses.append("corrected_ring_size is null")
    return " and ".join(clauses), params


def _row_to_record(row: Any, *, detail: bool = False) -> dict[str, Any]:
    data = camelize_dict(dict(row._mapping if hasattr(row, "_mapping") else row))
    if detail:
        data["failureDetails"] = _json_loads(data.get("failureDetails"))
        data["resultData"] = _json_loads(data.get("resultData"))
    else:
        data.pop("failureDetails", None)
        data.pop("resultData", None)
    return data


def list_records(db: Session, query: dict[str, Any], page_num: int, page_size: int) -> tuple[list[dict[str, Any]], int]:
    where_sql, params = _filters(query)
    limit = max(1, min(int(page_size), 100000))
    total = db.execute(text(f"select count(*) from {TABLE_NAME} where {where_sql}"), params).scalar() or 0
    rows = db.execute(
        text(
            f"""
            select * from {TABLE_NAME}
            where {where_sql}
            order by create_time desc, id desc
            limit :limit offset :offset
            """
        ),
        {**params, "limit": limit, "offset": max(0, int(page_num) - 1) * limit},
    ).all()
    return [_row_to_record(row) for row in rows], int(total)


def get_record(db: Session, record_id: int) -> dict[str, Any] | None:
    row = db.execute(text(f"select * from {TABLE_NAME} where id=:id limit 1"), {"id": int(record_id)}).first()
    return _row_to_record(row, detail=True) if row else None


def submit_correction(
    db: Session,
    *,
    record_id: int,
    user_id: Any,
    corrected_ring_size: Any,
    correction_note: Any = None,
) -> dict[str, Any]:
    """Save the owner's trial-fit outcome while preserving the original recommendation."""
    try:
        normalized_user_id = int(user_id)
        normalized_record_id = int(record_id)
        normalized_size = int(corrected_ring_size)
    except (TypeError, ValueError) as exc:
        raise ValueError("请提交有效的实际戒号") from exc
    if normalized_size < MIN_RING_SIZE or normalized_size > MAX_RING_SIZE:
        raise ValueError(f"实际戒号需在 {MIN_RING_SIZE}-{MAX_RING_SIZE} 号之间")

    row = db.execute(
        text(f"select user_id, status, ring_size from {TABLE_NAME} where id=:id limit 1"),
        {"id": normalized_record_id},
    ).first()
    if not row or int(row._mapping["user_id"]) != normalized_user_id:
        raise ValueError("识别记录不存在或无权提交修正")
    if row._mapping["status"] != "ok" or row._mapping["ring_size"] is None:
        raise ValueError("只能为识别成功的结果提交试戴修正")
    if normalized_size == int(row._mapping["ring_size"]):
        raise ValueError("实际戒号与自动推荐一致，无需提交修正")

    db.execute(
        text(
            f"""
            update {TABLE_NAME}
            set corrected_ring_size=:corrected_ring_size,
                correction_note=:correction_note,
                corrected_at=:corrected_at
            where id=:id
            """
        ),
        {
            "id": normalized_record_id,
            "corrected_ring_size": normalized_size,
            "correction_note": _text(correction_note, 500),
            "corrected_at": _now(),
        },
    )
    db.commit()
    return get_record(db, normalized_record_id) or {}


def export_records_csv(db: Session, query: dict[str, Any]) -> io.BytesIO:
    rows, _ = list_records(db, query, 1, 100000)
    output = io.StringIO()
    writer = csv.writer(output)
    headers = [
        "id", "userId", "targetFinger", "targetFingerLabel", "status", "ringSize",
        "correctedRingSize", "correctionNote", "correctedAt",
        "innerDiameterMm", "measuredFingerWidthMm", "referenceKind", "provider", "model",
        "calculationVersion", "recognitionRelease", "createTime",
    ]
    writer.writerow(headers)
    for row in rows:
        writer.writerow([row.get(header) for header in headers])
    data = io.BytesIO(output.getvalue().encode("utf-8-sig"))
    data.seek(0)
    return data
