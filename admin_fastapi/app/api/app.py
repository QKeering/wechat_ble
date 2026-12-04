import csv
import io
import asyncio
import hashlib
import hmac
import json
import logging
import math
import random
import re
import threading
import traceback
import urllib.error
import urllib.request
from datetime import date, datetime, time, timedelta, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from time import perf_counter
from typing import Any, Callable
from urllib.parse import urlencode
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Form, Header, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from redis import Redis
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.responses import error, not_migrated, success, table
from app.api.rw_debug import RW_DEBUG_TABLE, initialize_rw_debug_schema, json_text, now_app_time
from app.db.redis import get_redis
from app.db.session import SessionLocal, get_db
from app.services import ai_growth, ai_lab, app_auth, family, health, ring_size_recognition, ring_size_records
from app.services.crud import camelize_dict, clean_payload, get_row, get_table, list_rows

router = APIRouter(prefix="/app", tags=["app"])

APP_TIMEZONE = timezone(timedelta(hours=8))
CALORIE_UNIT = "千卡"
DATA_SYNC_SLOW_PHASE_MS = 3000
DATA_SYNC_SLOW_REQUEST_MS = 8000

ALGORITHM_LOG_DIR = Path(__file__).resolve().parents[2] / "logs"
ALGORITHM_LOG_DIR.mkdir(parents=True, exist_ok=True)
ALGORITHM_LOG_PATH = ALGORITHM_LOG_DIR / "algorithm_calls.log"
algorithm_logger = logging.getLogger("qkeer.algorithm")
if not algorithm_logger.handlers:
    algorithm_handler = RotatingFileHandler(ALGORITHM_LOG_PATH, maxBytes=10 * 1024 * 1024, backupCount=5, encoding="utf-8")
    algorithm_handler.setFormatter(logging.Formatter("%(message)s"))
    algorithm_logger.addHandler(algorithm_handler)
    algorithm_logger.setLevel(logging.INFO)
    algorithm_logger.propagate = False


def write_algorithm_log(event: str, **data) -> None:
    record = {"time": datetime.now().isoformat(timespec="seconds"), "event": event, **data}
    try:
        algorithm_logger.info(json.dumps(record, ensure_ascii=False, default=str))
    except Exception:
        pass


_BACKEND_DIAGNOSTIC_SCHEMA_READY = False


def write_backend_diagnostic_log(
    event: str,
    *,
    source: str = "BACKEND DATA SYNC",
    user_id: int | None = None,
    device_id: str | None = None,
    session_id: str | None = None,
    build_tag: str | None = "backend-data-sync",
    details: dict | None = None,
) -> None:
    """Write server-side sync phases into the same RW diagnostic table.

    Use a separate session so a slow or rolled-back /app/data/sync transaction
    does not hide the phase that caused the stall.
    """
    global _BACKEND_DIAGNOSTIC_SCHEMA_READY
    log_db = SessionLocal()
    try:
        if not _BACKEND_DIAGNOSTIC_SCHEMA_READY:
            initialize_rw_debug_schema(log_db)
            _BACKEND_DIAGNOSTIC_SCHEMA_READY = True
        log_db.execute(
            text(
                f"""
                insert into {RW_DEBUG_TABLE}
                  (created_at, client_log_id, client_time, source, event, build_tag, device_id,
                   user_id, session_id, details_json, payload_json)
                values
                  (:created_at, :client_log_id, :client_time, :source, :event, :build_tag, :device_id,
                   :user_id, :session_id, :details_json, :payload_json)
                """
            ),
            {
                "created_at": now_app_time(),
                "client_log_id": None,
                "client_time": datetime.now(APP_TIMEZONE).strftime("%H:%M:%S.%f")[:-3],
                "source": (source or "BACKEND")[:64],
                "event": (event or "log")[:128],
                "build_tag": (build_tag or "")[:128] or None,
                "device_id": (device_id or "")[:128] or None,
                "user_id": user_id,
                "session_id": (session_id or "")[:128] or None,
                "details_json": json_text(details or {}),
                "payload_json": json_text({
                    "source": source,
                    "event": event,
                    "details": details or {},
                    "sessionId": session_id,
                    "buildTag": build_tag,
                    "deviceId": device_id,
                    "userId": user_id,
                }),
            },
        )
        log_db.commit()
    except Exception as exc:
        log_db.rollback()
        write_algorithm_log("backend_diagnostic_log_failed", event=event, error=str(exc))
    finally:
        log_db.close()


SMS_LOG_PATH = ALGORITHM_LOG_DIR / "sms.log"
sms_logger = logging.getLogger("qkeer.sms")
if not sms_logger.handlers:
    sms_handler = RotatingFileHandler(SMS_LOG_PATH, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
    sms_handler.setFormatter(logging.Formatter("%(message)s"))
    sms_logger.addHandler(sms_handler)
    sms_logger.setLevel(logging.INFO)
    sms_logger.propagate = False


def write_sms_log(event: str, **data) -> None:
    record = {"time": datetime.now().isoformat(timespec="seconds"), "event": event, **data}
    try:
        sms_logger.info(json.dumps(record, ensure_ascii=False, default=str))
    except Exception:
        pass


def recalculate_sync_summaries(user_id: int, dates: list[str]) -> list[dict]:
    db = SessionLocal()
    started_at = perf_counter()
    summary_dates = []
    try:
        for item_date in sorted(set(dates)):
            if not item_date:
                continue
            item_started_at = perf_counter()
            try:
                summary = health.calculate_daily_summary(db, user_id, item_date)
                summary_dates.append({
                    "date": item_date,
                    "elapsedMs": round((perf_counter() - item_started_at) * 1000),
                    "hasSummary": bool(summary),
                })
            except Exception as exc:
                db.rollback()
                summary_dates.append({
                    "date": item_date,
                    "elapsedMs": round((perf_counter() - item_started_at) * 1000),
                    "error": str(exc),
                })
        write_algorithm_log(
            "data_sync_summary",
            user_id=user_id,
            elapsed_ms=round((perf_counter() - started_at) * 1000),
            summary_dates=summary_dates,
        )
        return summary_dates
    finally:
        db.close()


async def recalculate_sync_summaries_background(user_id: int, dates: list[str]) -> None:
    """Run summary recalculation outside the FastAPI event loop."""
    await asyncio.to_thread(recalculate_sync_summaries, user_id, dates)


def request_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def app_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
    token: str | None = Header(default=None, alias="token"),
    db: Session = Depends(get_db),
    redis: Redis | None = Depends(get_redis),
) -> dict:
    return app_auth.current_user(db, redis, authorization or token)


def compare_version(v1: str | None, v2: str | None) -> int:
    if not v1 or not v2:
        return 0

    def split(value: str) -> list[str]:
        value = re.sub(r"^[vV]", "", value)
        parts: list[str] = []
        for dot_part in value.split("."):
            parts.extend(re.findall(r"\d+|[A-Za-z]+", dot_part))
        return parts

    p1, p2 = split(v1), split(v2)
    for index in range(max(len(p1), len(p2))):
        a = p1[index] if index < len(p1) else ""
        b = p2[index] if index < len(p2) else ""
        if a == b:
            continue
        if a.isdigit() and b.isdigit():
            return (int(a) > int(b)) - (int(a) < int(b))
        if a.isdigit():
            return 1
        if b.isdigit():
            return -1
        return (a.lower() > b.lower()) - (a.lower() < b.lower())
    return 0


def daily_summary(
    db: Session,
    user_id: int,
    date_value: str | None = None,
    *,
    calculate_if_missing: bool = False,
) -> dict | None:
    try:
        return health.daily_summary(db, user_id, date_value, calculate_if_missing=calculate_if_missing)
    except TypeError as exc:
        if "calculate_if_missing" not in str(exc):
            raise
        # 兼容线上 app.py 已更新但 services/health.py 尚未同步部署的过渡状态。
        # 旧版 health.daily_summary 没有 calculate_if_missing 参数，先退回旧签名，
        # 避免首页 6 个概览接口因为部署不一致全部 500。
        write_algorithm_log(
            "daily_summary_compat_retry",
            user_id=user_id,
            date_value=date_value,
            calculate_if_missing=calculate_if_missing,
            error=str(exc),
        )
        return health.daily_summary(db, user_id, date_value)


RAW_SERIES_FIELD_RANGES = {
    "step_count": (1, 2_000_000),
    "heart_rate": (30, 220),
    "hrv": (1, 300),
    "spo2": (70, 100),
    "stress": (0, 100),
    "temperature": (25.0, 45.0),
    "blood_sugar": (1.0, 33.3),
    "systolic": (50, 260),
    "diastolic": (30, 180),
    "motion_intensity": (0, 255),
}

RAW_SERIES_ISOLATED_SPIKE_THRESHOLDS = {
    "heart_rate": 45.0,
    "hrv": 120.0,
    "spo2": 6.0,
    "temperature": 3.0,
    "systolic": 55.0,
    "diastolic": 45.0,
}

SYNC_RECORD_MIN_DATE = date(2020, 1, 1)
SYNC_RECORD_FUTURE_TOLERANCE = timedelta(minutes=10)
SYNC_INLINE_SUMMARY_DATE_LIMIT = 3


def current_app_datetime() -> datetime:
    return datetime.now(APP_TIMEZONE).replace(tzinfo=None)


def max_visible_record_time() -> datetime:
    return current_app_datetime() + SYNC_RECORD_FUTURE_TOLERANCE


def sanitize_raw_metric_series(rows, field: str) -> list[dict]:
    """Clean display series without changing persisted health_raw records."""
    grouped: dict[tuple[object, object], list[dict]] = {}
    for raw_row in rows or []:
        row = dict(raw_row._mapping) if hasattr(raw_row, "_mapping") else dict(raw_row)
        key = (row.get("record_time"), row.get("device_mac"))
        grouped.setdefault(key, []).append(row)

    deduplicated: list[dict] = []
    for items in grouped.values():
        values = sorted(float(item.get("value")) for item in items if item.get("value") is not None)
        if not values:
            continue
        middle = len(values) // 2
        median = values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2
        row = dict(items[-1])
        row["value"] = median
        deduplicated.append(row)
    deduplicated.sort(key=lambda item: item.get("record_time") or datetime.min)

    threshold = RAW_SERIES_ISOLATED_SPIKE_THRESHOLDS.get(field)
    if threshold is None or len(deduplicated) < 3:
        return deduplicated

    cleaned: list[dict] = []
    for index, row in enumerate(deduplicated):
        if index == 0 or index == len(deduplicated) - 1:
            cleaned.append(row)
            continue
        previous = deduplicated[index - 1]
        following = deduplicated[index + 1]
        current_time = row.get("record_time")
        previous_time = previous.get("record_time")
        following_time = following.get("record_time")
        if not all(isinstance(value, datetime) for value in (previous_time, current_time, following_time)):
            cleaned.append(row)
            continue
        nearby = (
            current_time - previous_time <= timedelta(hours=3)
            and following_time - current_time <= timedelta(hours=3)
        )
        previous_value = float(previous.get("value"))
        current_value = float(row.get("value"))
        following_value = float(following.get("value"))
        isolated_spike = (
            nearby
            and abs(previous_value - following_value) <= threshold / 2
            and abs(current_value - previous_value) > threshold
            and abs(current_value - following_value) > threshold
        )
        if not isolated_spike:
            cleaned.append(row)
    return cleaned


def normalize_sync_record_time_for_storage(record_time: datetime) -> datetime | None:
    if record_time.date() < SYNC_RECORD_MIN_DATE:
        return None
    if record_time > max_visible_record_time():
        return None
    return record_time


def raw_series(db: Session, user_id: int, date_value: str | None, field: str) -> list[dict]:
    if field not in RAW_SERIES_FIELD_RANGES:
        raise ValueError(f"unsupported health_raw field: {field}")
    clauses = ["user_id=:user_id", f"{field} is not null", "record_time <= :max_record_time"]
    params = {"user_id": user_id, "max_record_time": max_visible_record_time()}
    min_value, max_value = RAW_SERIES_FIELD_RANGES[field]
    clauses.append(f"{field} >= :min_value and {field} <= :max_value")
    params["min_value"] = min_value
    params["max_value"] = max_value
    if date_value:
        clauses.append("date(record_time)=:date_value")
        params["date_value"] = date_value
    rows = db.execute(
        text(f"select record_time, device_mac, {field} as value from health_raw where {' and '.join(clauses)} order by record_time"),
        params,
    ).all()
    return [camelize_dict(row) for row in sanitize_raw_metric_series(rows, field)]


def raw_series_between(
    db: Session,
    user_id: int,
    start_time: datetime | None,
    end_time: datetime | None,
    field: str,
) -> list[dict]:
    if field not in RAW_SERIES_FIELD_RANGES:
        raise ValueError(f"unsupported health_raw field: {field}")
    if not start_time or not end_time:
        return []
    clauses = [
        "user_id=:user_id",
        f"{field} is not null",
        f"{field} >= :min_value and {field} <= :max_value",
        "record_time >= :start_time",
        "record_time <= :end_time",
        "record_time <= :max_record_time",
    ]
    min_value, max_value = RAW_SERIES_FIELD_RANGES[field]
    rows = db.execute(
        text(f"select record_time, device_mac, {field} as value from health_raw where {' and '.join(clauses)} order by record_time"),
        {
            "user_id": user_id,
            "start_time": start_time,
            "end_time": end_time,
            "min_value": min_value,
            "max_value": max_value,
            "max_record_time": max_visible_record_time(),
        },
    ).all()
    return [camelize_dict(row) for row in sanitize_raw_metric_series(rows, field)]


def date_from_request(request: Request) -> str | None:
    return request.query_params.get("date") or request.query_params.get("recordDate")


def request_date_or_today(request: Request) -> date:
    value = date_from_request(request)
    if value:
        try:
            return datetime.strptime(value[:10], "%Y-%m-%d").date()
        except ValueError:
            pass
    return date.today()


def sleep_type_key(value) -> str:
    return health.sleep_type_key(value)


def sleep_minutes_by_type(rows) -> dict[str, int]:
    values = {"INVALID": 0, "AWAKE": 0, "REM": 0, "LIGHT": 0, "DEEP": 0, "NAP": 0}
    for item in sleep_record_session_intervals(rows):
        key = str(item.get("stage_key") or "INVALID")
        minutes = int(item.get("minutes") or 0)
        values[key] += max(minutes, 0)
    return values


def sleep_stage_total(values: dict[str, int]) -> int:
    return int(values.get("REM", 0) or 0) + int(values.get("LIGHT", 0) or 0) + int(values.get("DEEP", 0) or 0) + int(values.get("NAP", 0) or 0)


def normalized_raw_sleep_state_rows(rows) -> list[dict]:
    keyed_rows: dict[datetime, dict] = {}
    for row in rows:
        item = dict(row)
        record_time = item.get("record_time")
        if isinstance(record_time, str):
            try:
                record_time = datetime.fromisoformat(record_time.replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                record_time = None
        if record_time is None:
            continue
        if sleep_type_key(item.get("sleep_state")) == "INVALID":
            continue
        item["record_time"] = record_time
        keyed_rows[record_time] = item
    return [keyed_rows[key] for key in sorted(keyed_rows.keys())]


def primary_l19_sleep_session_intervals(intervals: list[dict]) -> list[dict]:
    active_stage_keys = set(getattr(health, "SLEEP_ACTIVE_STAGE_KEYS", {"REM", "LIGHT", "DEEP", "NAP"}))
    awake_break_minutes = int(
        getattr(
            health,
            "L19_SLEEP_MAX_AWAKE_BREAK_MINUTES",
            getattr(health, "L19_SLEEP_MAX_POINT_GAP_MINUTES", 90),
        )
        or 90
    )
    ordered = sorted(intervals or [], key=lambda item: item.get("start") or datetime.min)
    sessions: list[list[dict]] = []
    current: list[dict] = []
    pending_awake: list[dict] = []
    pending_awake_minutes = 0
    has_active = False
    previous_end: datetime | None = None

    def active_minutes(items: list[dict]) -> int:
        return sum(int(item.get("minutes") or 0) for item in items if item.get("stage_key") in active_stage_keys)

    def flush_current() -> None:
        nonlocal current, pending_awake, pending_awake_minutes, has_active
        if has_active and active_minutes(current) > 0:
            sessions.append(current)
        current = []
        pending_awake = []
        pending_awake_minutes = 0
        has_active = False

    for item in ordered:
        start_time = item.get("start")
        end_time = item.get("end")
        if not isinstance(start_time, datetime) or not isinstance(end_time, datetime) or end_time <= start_time:
            continue
        minutes = max(1, round((end_time - start_time).total_seconds() / 60))
        normalized = {**item, "minutes": minutes}
        stage_key = str(normalized.get("stage_key") or "")
        if previous_end is not None and round((start_time - previous_end).total_seconds() / 60) >= awake_break_minutes:
            flush_current()
        if stage_key in active_stage_keys:
            if pending_awake:
                if pending_awake_minutes >= awake_break_minutes:
                    flush_current()
                else:
                    current.extend(pending_awake)
                pending_awake = []
                pending_awake_minutes = 0
            current.append(normalized)
            has_active = True
        elif stage_key == "AWAKE":
            if has_active:
                pending_awake.append(normalized)
                pending_awake_minutes += minutes
        previous_end = end_time

    pending_awake = []
    pending_awake_minutes = 0
    flush_current()
    if not sessions:
        return []
    return max(sessions, key=lambda items: (active_minutes(items), sum(int(item.get("minutes") or 0) for item in items)))


def raw_sleep_state_intervals_from_rows(rows) -> list[dict]:
    """Convert raw sleep state points into sleep intervals.

    Keep this compatibility wrapper in app.py because deployments may update
    app.py before app.services.health. If the service helper exists, use it;
    otherwise use the same local fallback so sleepOverview/sleepDetail do not
    fail with a 500.
    """
    service_func = getattr(health, "raw_sleep_state_intervals_from_rows", None)
    if callable(service_func):
        return service_func(rows)

    ordered_rows = normalized_raw_sleep_state_rows(rows or [])
    intervals: list[dict] = []
    default_minutes = int(getattr(health, "L19_SLEEP_DEFAULT_SAMPLE_MINUTES", 5) or 5)
    max_gap_minutes = int(getattr(health, "L19_SLEEP_MAX_POINT_GAP_MINUTES", 90) or 90)
    active_stage_keys = set(getattr(health, "SLEEP_ACTIVE_STAGE_KEYS", {"REM", "LIGHT", "DEEP", "NAP"}))

    for index, row in enumerate(ordered_rows):
        record_time = row.get("record_time")
        if not isinstance(record_time, datetime):
            continue
        minutes = default_minutes
        if index + 1 < len(ordered_rows):
            next_time = ordered_rows[index + 1].get("record_time")
            if isinstance(next_time, datetime):
                seconds = int((next_time - record_time).total_seconds())
                if 0 < seconds <= max_gap_minutes * 60:
                    minutes = max(1, round(seconds / 60))
        intervals.append({
            "start": record_time,
            "end": record_time + timedelta(minutes=minutes),
            "stage_key": sleep_type_key(row.get("sleep_state")),
            "minutes": minutes,
        })

    primary_intervals = primary_l19_sleep_session_intervals(intervals)
    active_intervals = [item for item in primary_intervals if item.get("stage_key") in active_stage_keys]
    if not active_intervals:
        return []

    sleep_start = min(item["start"] for item in active_intervals)
    sleep_end = max(item["end"] for item in active_intervals)
    clipped: list[dict] = []
    for item in primary_intervals:
        stage_key = item.get("stage_key")
        if stage_key == "AWAKE":
            start_time = max(item["start"], sleep_start)
            end_time = min(item["end"], sleep_end)
            minutes = max(0, round((end_time - start_time).total_seconds() / 60))
            if minutes <= 0:
                continue
            item = {**item, "start": start_time, "end": end_time, "minutes": minutes}
        clipped.append(item)
    return clipped


def sleep_minutes_from_raw(db: Session, user_id: int, date_value: str | None) -> dict[str, int]:
    values = {"INVALID": 0, "AWAKE": 0, "REM": 0, "LIGHT": 0, "DEEP": 0, "NAP": 0}
    sleep_window_start, sleep_window_end = health.l19_sleep_window_for_date(date_value) if date_value else (None, None)
    rows = db.execute(
        text(
            """
            select record_time, sleep_state
            from health_raw
            where user_id=:user_id
              and (:sleep_window_start is null or record_time >= :sleep_window_start)
              and (:sleep_window_end is null or record_time <= :sleep_window_end)
              and sleep_state is not null
              and record_time <= :max_record_time
            order by record_time
            """
        ),
        {
            "user_id": user_id,
            "sleep_window_start": sleep_window_start,
            "sleep_window_end": sleep_window_end,
            "max_record_time": max_visible_record_time(),
        },
    ).mappings().all()
    if not rows:
        return values
    for item in raw_sleep_state_intervals_from_rows(rows):
        key = str(item.get("stage_key") or "")
        minutes = int(item.get("minutes") or 0)
        if key in values and minutes > 0:
            values[key] += minutes
    return values


def should_prefer_raw_sleep_values(record_values: dict[str, int], raw_values: dict[str, int]) -> bool:
    record_total = sleep_stage_total(record_values)
    raw_total = sleep_stage_total(raw_values)
    # Keep overview/detail and daily-summary source selection identical.  In
    # particular, a non-zero but truncated client-built segment set must not
    # suppress a materially more complete raw L19 sleep session.
    return health.should_prefer_raw_sleep_total(record_total, raw_total)


def resolved_sleep_values(db: Session, user_id: int, date_value: str | None, records=None) -> tuple[dict[str, int], bool]:
    records = records if records is not None else sleep_records(db, user_id, date_value)
    record_values = sleep_minutes_by_type(records)
    raw_values = sleep_minutes_from_raw(db, user_id, date_value)
    if should_prefer_raw_sleep_values(record_values, raw_values):
        return raw_values, True
    return record_values, False


def effective_sleep_values(db: Session, user_id: int, date_value: str | None, records=None) -> dict[str, int]:
    values, _ = resolved_sleep_values(db, user_id, date_value, records)
    return values


def sleep_awake_segment_count(intervals: list[dict]) -> int:
    """Count contiguous awake periods from the selected sleep source."""
    awake_intervals = sorted(
        (
            item
            for item in intervals or []
            if str(item.get("stage_key") or "") == "AWAKE"
            and isinstance(item.get("start"), datetime)
            and isinstance(item.get("end"), datetime)
            and item.get("end") > item.get("start")
        ),
        key=lambda item: item["start"],
    )
    count = 0
    merged_end: datetime | None = None
    for item in awake_intervals:
        start_time = item["start"]
        end_time = item["end"]
        if merged_end is None or start_time > merged_end + timedelta(minutes=1):
            count += 1
            merged_end = end_time
        elif end_time > merged_end:
            merged_end = end_time
    return count


def resolved_sleep_awake_count(
    db: Session,
    user_id: int,
    date_value: str | None,
    records,
    prefer_raw_sleep: bool,
) -> int:
    if prefer_raw_sleep:
        intervals = raw_sleep_state_intervals_from_rows(raw_sleep_state_rows(db, user_id, date_value))
    else:
        intervals = sleep_record_session_intervals(records)
    return sleep_awake_segment_count(intervals)


DEFAULT_CALORIE_GOAL_KCAL = 2000
MIN_CALORIE_GOAL_KCAL = 1200
MAX_CALORIE_GOAL_KCAL = 3500


def normalize_calorie_goal(value, fallback: int = DEFAULT_CALORIE_GOAL_KCAL) -> int:
    try:
        calorie = int(value or 0)
    except (TypeError, ValueError):
        calorie = 0
    return calorie if MIN_CALORIE_GOAL_KCAL <= calorie <= MAX_CALORIE_GOAL_KCAL else fallback


def user_goal_targets(db: Session, user_id: int) -> dict[str, int]:
    row = db.execute(
        text("select step, calorie, motion_time from user_goal where user_id=:user_id limit 1"),
        {"user_id": user_id},
    ).first()
    data = dict(row._mapping) if row else {}

    def positive_int(key: str, fallback: int) -> int:
        try:
            value = int(data.get(key) or 0)
        except (TypeError, ValueError):
            value = 0
        return value if value > 0 else fallback

    return {
        "targetStep": positive_int("step", 8000),
        "targetCalorie": normalize_calorie_goal(data.get("calorie")),
        "targetMotionTime": positive_int("motion_time", 30),
    }


def raw_sleep_state_rows(db: Session, user_id: int, date_value: str | None) -> list[dict]:
    sleep_window_start, sleep_window_end = health.l19_sleep_window_for_date(date_value) if date_value else (None, None)
    rows = db.execute(
        text(
            """
            select record_time, sleep_state
            from health_raw
            where user_id=:user_id
              and (:sleep_window_start is null or record_time >= :sleep_window_start)
              and (:sleep_window_end is null or record_time <= :sleep_window_end)
              and sleep_state is not null
              and record_time <= :max_record_time
            order by record_time
            """
        ),
        {
            "user_id": user_id,
            "sleep_window_start": sleep_window_start,
            "sleep_window_end": sleep_window_end,
            "max_record_time": max_visible_record_time(),
        },
    ).mappings().all()
    return normalized_raw_sleep_state_rows(rows)


def raw_sleep_chart_data(db: Session, user_id: int, date_value: str | None) -> list[dict]:
    rows = raw_sleep_state_rows(db, user_id, date_value)
    chart = []
    for item in raw_sleep_state_intervals_from_rows(rows):
        record_time = item.get("start")
        end_time = item.get("end")
        minutes = int(item.get("minutes") or 0)
        if not isinstance(record_time, datetime) or not isinstance(end_time, datetime) or minutes <= 0:
            continue
        stage_key = str(item.get("stage_key") or "")
        stage_code = sleep_stage_code(stage_key)
        stage_name = SLEEP_STAGE_LABELS.get(stage_key, "")
        chart.append({
            "time": record_time.strftime("%H:%M"),
            "startTime": record_time.strftime("%H:%M"),
            "endTime": end_time.strftime("%H:%M"),
            # Keep the old Java interface contract: sleepDetail.chartData.value is
            # the sleep stage code, not duration minutes.
            "value": stage_code,
            "duration": minutes,
            "stageCode": stage_code,
            "sleepStageCode": stage_code,
            "sleepStage": stage_key,
            "sleepStageName": stage_name,
            "sleepType": stage_key,
            "sleepTypeName": stage_name,
        })
    return chart


SLEEP_STAGE_LABELS = {
    "AWAKE": "清醒",
    "REM": "快速眼动",
    "LIGHT": "浅睡",
    "DEEP": "深睡",
    "NAP": "小睡",
    "INVALID": "",
}

SLEEP_STAGE_CODES = {
    "INVALID": "0",
    "AWAKE": "1",
    "REM": "2",
    "LIGHT": "3",
    "DEEP": "4",
    "NAP": "5",
}


def sleep_stage_code(stage_key: str) -> str:
    return SLEEP_STAGE_CODES.get(stage_key, "0")


def sleep_time_hhmm(value) -> str:
    if isinstance(value, datetime):
        return value.strftime("%H:%M")
    text_value = str(value or "")
    if len(text_value) >= 16 and ":" in text_value[11:16]:
        return text_value[11:16]
    return text_value[:5] if ":" in text_value[:5] else ""


def sleep_record_chart_point(row) -> dict:
    item = dict(row._mapping)
    stage_key = sleep_type_key(item.get("type"))
    start_time = item.get("start_time")
    end_time = item.get("end_time")
    duration = int(item.get("sleep_time") or 0)
    stage_code = sleep_stage_code(stage_key)
    stage_name = SLEEP_STAGE_LABELS.get(stage_key, "")
    return {
        "time": sleep_time_hhmm(start_time),
        "startTime": sleep_time_hhmm(start_time),
        "endTime": sleep_time_hhmm(end_time),
        # Keep the old Java interface contract: sleepDetail.chartData.value is
        # the sleep stage code, not duration minutes.
        "value": stage_code,
        "duration": duration,
        "stageCode": stage_code,
        "sleepStageCode": stage_code,
        "sleepStage": stage_key,
        "sleepStageName": stage_name,
        "sleepType": stage_key,
        "sleepTypeName": stage_name,
    }


def sleep_record_session_intervals(rows) -> list[dict]:
    intervals: list[dict] = []
    for row in rows or []:
        item = dict(row._mapping)
        stage_key = sleep_type_key(item.get("type"))
        start_time = item.get("start_time")
        end_time = item.get("end_time")
        duration = int(item.get("sleep_time") or 0)
        if isinstance(start_time, str):
            try:
                start_time = datetime.fromisoformat(start_time.replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                start_time = None
        if isinstance(end_time, str):
            try:
                end_time = datetime.fromisoformat(end_time.replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                end_time = None
        if not isinstance(start_time, datetime) or not isinstance(end_time, datetime) or end_time <= start_time:
            continue
        minutes = max(1, round((end_time - start_time).total_seconds() / 60))
        if duration > 0 and abs(duration - minutes) <= 1:
            minutes = duration
        intervals.append({
            "row": row,
            "start": start_time,
            "end": end_time,
            "stage_key": stage_key,
            "minutes": minutes,
        })
    return primary_l19_sleep_session_intervals(intervals)


def sleep_record_chart_data(rows) -> list[dict]:
    chart = []
    for item in sleep_record_session_intervals(rows):
        stage_key = str(item.get("stage_key") or "INVALID")
        if stage_key in {"INVALID", "NAP"}:
            continue
        start_time = item.get("start")
        end_time = item.get("end")
        minutes = int(item.get("minutes") or 0)
        if not isinstance(start_time, datetime) or not isinstance(end_time, datetime) or minutes <= 0:
            continue
        stage_code = sleep_stage_code(stage_key)
        stage_name = SLEEP_STAGE_LABELS.get(stage_key, "")
        point = {
            "time": start_time.strftime("%H:%M"),
            "startTime": start_time.strftime("%H:%M"),
            "endTime": end_time.strftime("%H:%M"),
            # Keep the old Java interface contract: sleepDetail.chartData.value is
            # the sleep stage code, not duration minutes.
            "value": stage_code,
            "duration": minutes,
            "stageCode": stage_code,
            "sleepStageCode": stage_code,
            "sleepStage": stage_key,
            "sleepStageName": stage_name,
            "sleepType": stage_key,
            "sleepTypeName": stage_name,
        }
        chart.append(point)
    return chart


def raw_sleep_time_range(db: Session, user_id: int, date_value: str | None) -> tuple[str, str]:
    if not date_value:
        return "00:00", "00:00"
    intervals = raw_sleep_chart_data(db, user_id, date_value)
    if not intervals:
        return "00:00", "00:00"
    start_time = intervals[0].get("startTime")
    end_time = intervals[-1].get("endTime")
    return (
        str(start_time or "00:00")[:5],
        str(end_time or "00:00")[:5],
    )


def sleep_record_time_range(rows) -> tuple[str, str]:
    active_points = []
    fallback_points = []
    for item in sleep_record_session_intervals(rows):
        stage_key = str(item.get("stage_key") or "INVALID")
        start_time = item.get("start")
        end_time = item.get("end")
        if start_time:
            fallback_points.append(("start", start_time))
        if end_time:
            fallback_points.append(("end", end_time))
        if stage_key in {"REM", "LIGHT", "DEEP", "NAP"}:
            if start_time:
                active_points.append(("start", start_time))
            if end_time:
                active_points.append(("end", end_time))
    points = active_points or fallback_points
    if not points:
        return "00:00", "00:00"
    start_values = [value for kind, value in points if kind == "start"]
    end_values = [value for kind, value in points if kind == "end"]
    start_time = min(start_values) if start_values else None
    end_time = max(end_values) if end_values else None
    return (
        sleep_time_hhmm(start_time) or "00:00",
        sleep_time_hhmm(end_time) or "00:00",
    )


def sleep_range_minutes(start_time: str, end_time: str) -> int:
    try:
        start_minutes = int(str(start_time)[:2]) * 60 + int(str(start_time)[3:5])
        end_minutes = int(str(end_time)[:2]) * 60 + int(str(end_time)[3:5])
    except (TypeError, ValueError):
        return 0
    if start_minutes == end_minutes:
        return 0
    if end_minutes < start_minutes:
        end_minutes += 24 * 60
    return max(0, end_minutes - start_minutes)


def clamp_awake_to_sleep_range(values: dict[str, int], start_time: str, end_time: str) -> dict[str, int]:
    result = {
        "INVALID": max(0, int(values.get("INVALID", 0) or 0)),
        "AWAKE": max(0, int(values.get("AWAKE", 0) or 0)),
        "REM": max(0, int(values.get("REM", 0) or 0)),
        "LIGHT": max(0, int(values.get("LIGHT", 0) or 0)),
        "DEEP": max(0, int(values.get("DEEP", 0) or 0)),
        "NAP": max(0, int(values.get("NAP", 0) or 0)),
    }
    range_minutes = sleep_range_minutes(start_time, end_time)
    if range_minutes <= 0:
        return result
    active_minutes = sleep_stage_total(result)
    result["AWAKE"] = min(result["AWAKE"], max(0, range_minutes - active_minutes))
    return result


def sleep_values_time_range(db: Session, user_id: int, date_value: str | None, records, prefer_raw_sleep: bool) -> tuple[str, str]:
    if records and not prefer_raw_sleep:
        return sleep_record_time_range(records)
    return raw_sleep_time_range(db, user_id, date_value)


def gaussian(value: float, ideal: float, sigma: float) -> float:
    return math.exp(-((value - ideal) ** 2) / (2 * sigma * sigma))


def clamp_score(value: float) -> float:
    return max(0.0, min(100.0, value))


def calculate_sleep_score(awake: int, rem: int, light: int, deep: int, nap: int) -> int:
    total_time = awake + rem + light + deep + nap
    if total_time <= 0:
        return 0
    score_duration = 25 * min(1.0, total_time / 480.0)
    score_deep = 25 * gaussian(deep / total_time, 0.18, 0.1)
    score_light = 20 * gaussian(light / total_time, 0.55, 0.1)
    score_rem = 15 * gaussian(rem / total_time, 0.22, 0.1)
    score_awake = 10 * math.exp(-(awake / 60.0))
    restorative_time = rem + light + deep
    score_efficiency = 5 * min(1.0, (restorative_time / total_time) / 0.90)
    return round(clamp_score(score_duration + score_deep + score_light + score_rem + score_awake + score_efficiency))


def calculate_sleep_efficiency(awake: int, rem: int, light: int, deep: int, nap: int) -> float:
    total_time = awake + rem + light + deep + nap
    if total_time <= 0:
        return 0.0
    return ((rem + light + deep) / total_time) * 100.0


def sleep_records(db: Session, user_id: int, date_value: str | None):
    return db.execute(
        text(
            """
            select * from sleep_record
            where user_id=:user_id and (:date_value is null or date_ref=:date_value)
            order by start_time
            """
        ),
        {"user_id": user_id, "date_value": date_value},
    ).all()


def coerce_datetime(value) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    text_value = str(value or "").strip()
    if not text_value:
        return None
    normalized_text = text_value.replace("T", " ")
    for candidate, fmt in (
        (normalized_text[:19], "%Y-%m-%d %H:%M:%S"),
        (normalized_text[:16], "%Y-%m-%d %H:%M"),
        (normalized_text[:10], "%Y-%m-%d"),
    ):
        try:
            return datetime.strptime(candidate, fmt)
        except ValueError:
            continue
    return None


def sleep_metric_window(db: Session, user_id: int, date_value: str | None) -> tuple[datetime | None, datetime | None]:
    if not date_value:return None,None
    from app.api.sleep_insight import collect
    day=date.fromisoformat(str(date_value))
    values,_=collect(db,user_id,day)
    primary=max((v for v in values if v['record_date']==day.isoformat() and v['kind']=='long_sleep'),key=lambda v:v['sleep_minutes'],default=None)
    return (primary['start'],primary['end']) if primary else (None,None)


def stress_records(db: Session, user_id: int, date_value: str | None = None, days: int | None = None, include_hrv_only: bool = False):
    params = {"user_id": user_id, "date_value": date_value, "days": max((days or 1) - 1, 0), "max_record_time": max_visible_record_time()}
    if days and date_value:
        date_clause = "date(record_time) between date_sub(:date_value, interval :days day) and :date_value"
    elif date_value:
        date_clause = "date(record_time)=:date_value"
    else:
        date_clause = "1=1"
    metric_clause = (
        "((stress is not null and stress >= 1 and stress <= 100) or (hrv is not null and hrv >= 1 and hrv <= 300))"
        if include_hrv_only
        else "(stress is not null and stress >= 1 and stress <= 100)"
    )
    return db.execute(
        text(
            f"""
            select record_time, stress, hrv from health_raw
            where user_id=:user_id and {date_clause}
              and {metric_clause}
              and record_time <= :max_record_time
            order by record_time
            """
        ),
        params,
    ).all()


def stress_level(value: int) -> str:
    if value <= 29:
        return "放松"
    if value <= 49:
        return "正常"
    if value <= 69:
        return "中等"
    if value <= 89:
        return "偏高"
    return "很高"


def stress_bucket(value: int) -> str:
    if value < 30:
        return "放松"
    if value < 50:
        return "正常"
    if value < 70:
        return "中等"
    return "偏高"


def format_stress_record_time(value, time_format: str = "%H:%M") -> str:
    if not value:
        return ""
    if isinstance(value, datetime):
        return value.strftime(time_format)
    text_value = str(value).strip()
    if not text_value:
        return ""
    try:
        return datetime.fromisoformat(text_value.replace("T", " ").replace("Z", "")[:19]).strftime(time_format)
    except ValueError:
        if time_format == "%H:%M" and len(text_value) >= 16:
            return text_value[11:16]
        if time_format == "%m-%d" and len(text_value) >= 10:
            return text_value[5:10]
        return text_value


def row_mapping(row) -> dict:
    return dict(row._mapping) if hasattr(row, "_mapping") else dict(row or {})


def stress_value_from_row(row) -> int | None:
    mapping = row_mapping(row)
    raw_stress = mapping.get("stress")
    if raw_stress is not None and raw_stress != "":
        stress = valid_range(raw_stress, 1, 100)
        if stress is not None:
            return int(round(stress))
    return health.estimate_stress_from_hrv(mapping.get("hrv"))


def stress_chart(rows, time_format: str = "%H:%M") -> list[dict]:
    return [
        {
            "time": format_stress_record_time(row_mapping(row).get("record_time"), time_format),
            "value": str(stress_value),
        }
        for row in rows
        for stress_value in [stress_value_from_row(row)]
        if stress_value is not None
    ]


def stress_counts(rows) -> dict[str, int]:
    values = {"放松": 0, "正常": 0, "中等": 0, "偏高": 0}
    for row in rows:
        stress_value = stress_value_from_row(row)
        if stress_value is not None:
            values[stress_bucket(stress_value)] += 1
    return values


def pressure_proxy_value_from_bpm(bpm_value, previous_bpm=None) -> tuple[int, int] | None:
    bpm = valid_range(bpm_value, 40, 180)
    if bpm is None:
        return None
    delta = abs(float(bpm) - float(previous_bpm)) if previous_bpm is not None else 0.0
    # Display-only proxy: higher sustained heart rate and larger adjacent changes
    # lower the HRV proxy and therefore raise the pressure value.
    proxy_hrv = int(round(72 - max(0.0, float(bpm) - 60.0) * 0.9 - min(delta, 30.0) * 0.8))
    proxy_hrv = max(18, min(90, proxy_hrv))
    proxy_stress = health.estimate_stress_from_hrv(proxy_hrv)
    return proxy_hrv, max(1, int(proxy_stress or 1))


def pressure_proxy_records(
    db: Session,
    user_id: int,
    date_value: str | None,
    *,
    days: int = 1,
) -> list[dict]:
    try:
        end_date = datetime.strptime((date_value or str(current_app_datetime().date()))[:10], "%Y-%m-%d").date()
    except ValueError:
        end_date = current_app_datetime().date()
    start_date = end_date - timedelta(days=max(days - 1, 0))
    rows = db.execute(
        text(
            """
            select record_time, heart_rate
            from health_raw
            where user_id=:user_id
              and date(record_time) between :start_date and :end_date
              and heart_rate between 40 and 180
              and record_time <= :max_record_time
            order by record_time
            """
        ),
        {
            "user_id": user_id,
            "start_date": start_date,
            "end_date": end_date,
            "max_record_time": max_visible_record_time(),
        },
    ).mappings().all()

    result: list[dict] = []
    previous_bpm = None
    for raw_row in rows:
        row = dict(raw_row)
        proxy = pressure_proxy_value_from_bpm(row.get("heart_rate"), previous_bpm)
        if proxy is None:
            continue
        proxy_hrv, proxy_stress = proxy
        result.append({
            "record_time": row.get("record_time"),
            "stress": proxy_stress,
            "hrv": proxy_hrv,
            "pressure_proxy": True,
        })
        previous_bpm = row.get("heart_rate")

    if result or days != 1:
        return result

    # Some historical uploads only produced a daily average. Keep the inner page
    # populated with one current-day point instead of falling back to zero.
    summary = daily_summary(db, user_id, str(end_date)) or {}
    summary_bpm = summary.get("heartRateAvg") or summary.get("heart_rate_avg") or summary.get("heartRate")
    proxy = pressure_proxy_value_from_bpm(summary_bpm)
    if proxy is None:
        return []
    proxy_hrv, proxy_stress = proxy
    return [{
        "record_time": datetime.combine(end_date, min(current_app_datetime().time(), time(23, 59))),
        "stress": proxy_stress,
        "hrv": proxy_hrv,
        "pressure_proxy": True,
    }]


def format_raw_point_value(field: str, value) -> str:
    if value in (None, ""):
        return "0"
    if field not in {"heart_rate", "spo2", "hrv", "temperature"}:
        return str(value or 0)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if field == "temperature":
        return f"{number:.1f}"
    return str(int(round(number)))


def raw_points_from_series(series: list[dict], field: str) -> list[dict]:
    return [
        {
            "time": str(item.get("recordTime") or "")[11:16],
            "value": format_raw_point_value(field, item.get("value")),
        }
        for item in series
    ]


def raw_points(db: Session, user_id: int, date_value: str | None, field: str) -> list[dict]:
    return raw_points_from_series(raw_series(db, user_id, date_value, field), field)


def raw_values(db: Session, user_id: int, date_value: str | None, field: str) -> list[float]:
    return [
        float(item.get("value") or 0)
        for item in raw_series(db, user_id, date_value, field)
        if item.get("value") is not None
    ]


def raw_step_total(db: Session, user_id: int, date_value: str | None) -> int:
    return int(max(raw_values(db, user_id, date_value, "step_count") or [0]))


def summary_steps_or_raw(db: Session, user_id: int, date_value: str | None, summary: dict | None) -> int:
    if date_value:
        activity = health.daily_activity_steps(db, user_id, date_value)
        if activity["has_rw"]:
            return activity["total"]
    summary_steps = int((summary or {}).get("totalSteps") or 0)
    if summary_steps > 0 or not date_value:
        return summary_steps
    return raw_step_total(db, user_id, date_value)


def raw_metric_stats(db: Session, user_id: int, date_value: str | None, field: str) -> dict:
    values = raw_values(db, user_id, date_value, field)
    return {
        "values": values,
        "avg": (sum(values) / len(values)) if values else None,
        "min": min(values) if values else None,
        "max": max(values) if values else None,
        "latest": values[-1] if values else None,
    }


def summary_metric_or_raw(summary: dict | None, key: str, stats: dict, zero_invalid: bool = True):
    value = (summary or {}).get(key)
    if value not in (None, ""):
        try:
            if not zero_invalid or float(value) != 0:
                return value
        except (TypeError, ValueError):
            return value
    return stats.get("avg")


def rounded_metric(value, digits: int = 0):
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return value
    if digits <= 0:
        return int(round(number))
    return round(number, digits)


HRV_PROXY_ALGORITHM_VERSION = "bpm_proxy_display_v1"
HRV_PROXY_TIPS = "基于心率趋势估算，仅供参考"
HRV_PROXY_WINDOW_SECONDS = 5 * 60
HRV_PROXY_MIN_SAMPLES = 10
HRV_PROXY_MAX_AVG_INTERVAL_SECONDS = 60
HRV_PROXY_MAX_GAP_SECONDS = 2 * 60
HRV_PROXY_SPARSE_MIN_SAMPLES = 3
HRV_PROXY_SPARSE_TIPS = "基于离散心率趋势估算，仅供参考"


def conservative_hrv_proxy_from_bpm(bpm_value: float) -> int:
    """Map a sparse BPM snapshot to a conservative display-only HRV trend.

    Sparse, minutes-apart BPM points cannot be treated as beat-to-beat RR
    intervals.  Keep the fallback inside a deliberately narrow, non-alarming
    range and reserve larger HRV values for device/RR-derived measurements.
    """
    return max(18, min(90, int(round(72 - max(0.0, float(bpm_value) - 65.0) * 1.2))))


def hrv_real_display_meta() -> dict:
    return {
        "displayMode": "real",
        "hrvSource": "device_or_rr",
        "proxyMs": None,
        "proxyQuality": 100,
        "statusText": "",
        "tips": "",
        "emptyReason": "",
        "algorithmVersion": "",
    }


def hrv_proxy_empty_meta(reason: str, valid_bpm_count: int = 0, tips: str | None = None) -> dict:
    default_tips = {
        "no_bpm_data": "暂无可用于估算的数据",
        "insufficient_bpm_samples": "数据不足，暂无法估算",
        "sample_interval_too_large": "心率数据间隔较大，暂无法估算",
        "data_gap_too_large": "心率数据不连续，暂无法估算",
        "active_window": "运动期间暂不估算 HRV 趋势",
    }
    return {
        "displayMode": "empty",
        "hrvSource": "none",
        "proxyMs": None,
        "proxyQuality": 0,
        "statusText": "暂无数据",
        "tips": tips or default_tips.get(reason, "数据不足，暂无法估算"),
        "emptyReason": reason,
        "algorithmVersion": HRV_PROXY_ALGORITHM_VERSION,
        "validBpmCount": valid_bpm_count,
    }


def estimate_hrv_proxy_display(rows: list[dict], context: str = "day") -> dict:
    """Build a display-only HRV trend proxy from densely sampled BPM.

    This deliberately does not return chart points and must never be persisted as
    health_raw.hrv. Converting sparse BPM snapshots to approximate IBI is only a
    qualitative fallback, not an RMSSD measurement.
    """
    points: list[tuple[datetime, float]] = []
    low_activity_count = 0
    valid_bpm_count = 0
    for raw_row in rows:
        row = row_mapping(raw_row)
        record_time = coerce_datetime(row.get("record_time"))
        bpm = valid_range(row.get("heart_rate"), 40, 180)
        if record_time is None or bpm is None:
            continue
        valid_bpm_count += 1
        if context == "sleep":
            eligible = True
        else:
            raw_motion = row.get("motion_intensity")
            motion = valid_range(raw_motion, 0, 4) if raw_motion not in (None, "") else None
            sleep_state = row.get("sleep_state")
            sleeping = sleep_state not in (None, "") and sleep_type_value(sleep_state) in {2, 3, 4, 5}
            eligible = sleeping or (motion is not None and motion <= 1)
        if not eligible:
            continue
        low_activity_count += 1
        points.append((record_time, float(bpm)))

    points.sort(key=lambda item: item[0])
    if valid_bpm_count == 0:
        return hrv_proxy_empty_meta("no_bpm_data")
    if low_activity_count == 0:
        return hrv_proxy_empty_meta("active_window", valid_bpm_count)
    if len(points) < HRV_PROXY_MIN_SAMPLES:
        return hrv_proxy_empty_meta("insufficient_bpm_samples", len(points))

    candidates: list[tuple[int, int]] = []
    saw_dense_sample_count = False
    saw_acceptable_average_interval = False
    for start_index in range(len(points)):
        window: list[tuple[datetime, float]] = []
        window_start = points[start_index][0]
        for point in points[start_index:]:
            if (point[0] - window_start).total_seconds() > HRV_PROXY_WINDOW_SECONDS:
                break
            window.append(point)
        if len(window) < HRV_PROXY_MIN_SAMPLES:
            continue
        saw_dense_sample_count = True
        intervals = [
            (window[index][0] - window[index - 1][0]).total_seconds()
            for index in range(1, len(window))
        ]
        avg_interval = sum(intervals) / len(intervals)
        if avg_interval > HRV_PROXY_MAX_AVG_INTERVAL_SECONDS:
            continue
        saw_acceptable_average_interval = True
        if max(intervals) > HRV_PROXY_MAX_GAP_SECONDS:
            continue

        approximate_ibi = [60000.0 / bpm for _, bpm in window]
        squared_diffs = [
            (approximate_ibi[index] - approximate_ibi[index - 1]) ** 2
            for index in range(1, len(approximate_ibi))
        ]
        if not squared_diffs:
            continue
        proxy_ms = int(round(math.sqrt(sum(squared_diffs) / len(squared_diffs))))
        proxy_ms = max(18, min(90, proxy_ms))
        interval_score = max(0, min(20, round((HRV_PROXY_MAX_AVG_INTERVAL_SECONDS - avg_interval) / 3)))
        sample_score = min(20, len(window))
        context_score = 10 if context == "sleep" else 5
        quality = max(50, min(100, 45 + sample_score + interval_score + context_score))
        candidates.append((proxy_ms, quality))

    if not candidates:
        if not saw_dense_sample_count:
            reason = "insufficient_bpm_samples"
        elif not saw_acceptable_average_interval:
            reason = "sample_interval_too_large"
        else:
            reason = "data_gap_too_large"
        return hrv_proxy_empty_meta(reason, len(points))

    ordered_proxy_values = sorted(item[0] for item in candidates)
    proxy_ms = ordered_proxy_values[len(ordered_proxy_values) // 2]
    quality = round(sum(item[1] for item in candidates) / len(candidates))
    if proxy_ms < 20:
        status_text = "建议观察"
    elif proxy_ms <= 100:
        status_text = "平稳"
    else:
        status_text = "波动较大"
    return {
        "displayMode": "proxy",
        "hrvSource": "bpm_proxy",
        "proxyMs": proxy_ms,
        "proxyQuality": quality,
        "statusText": status_text,
        "tips": HRV_PROXY_TIPS,
        "emptyReason": "",
        "algorithmVersion": HRV_PROXY_ALGORITHM_VERSION,
        "validBpmCount": len(points),
        "proxyWindowCount": len(candidates),
        "newValue": str(proxy_ms),
        "avgValue": str(proxy_ms),
        "minValue": str(proxy_ms),
        "maxValue": str(proxy_ms),
        "avgValueRange": f"{proxy_ms}-{proxy_ms}",
    }


def estimate_sparse_hrv_proxy_display(rows: list[dict]) -> dict:
    """Build a display-only HRV trend from sparse historical BPM samples."""
    samples: list[tuple[datetime, float, float | None, object]] = []
    for raw_row in rows:
        row = row_mapping(raw_row)
        record_time = coerce_datetime(row.get("record_time"))
        bpm = valid_range(row.get("heart_rate"), 40, 180)
        if record_time is None or bpm is None:
            continue
        raw_motion = row.get("motion_intensity")
        motion = valid_range(raw_motion, 0, 4) if raw_motion not in (None, "") else None
        samples.append((record_time, float(bpm), motion, row.get("sleep_state")))

    if len(samples) < HRV_PROXY_SPARSE_MIN_SAMPLES:
        return hrv_proxy_empty_meta("insufficient_bpm_samples", len(samples))

    # Prefer sleeping/resting samples. Older L19 history may not contain motion
    # intensity, so missing activity metadata remains eligible at lower quality.
    resting = [
        item
        for item in samples
        if item[2] is None
        or item[2] <= 1
        or (item[3] not in (None, "") and sleep_type_value(item[3]) in {2, 3, 4, 5})
    ]
    selected = resting if len(resting) >= HRV_PROXY_SPARSE_MIN_SAMPLES else samples
    selected.sort(key=lambda item: item[0])
    bpm_values = [item[1] for item in selected]
    average_bpm = sum(bpm_values) / len(bpm_values)
    ordered = sorted(bpm_values)
    median_bpm = ordered[len(ordered) // 2]
    spread = ordered[-1] - ordered[0]

    # These samples are commonly 20-120 minutes apart.  Their IBI difference
    # is not RMSSD and previously produced frightening 150-300 ms spikes.
    # Convert each BPM snapshot independently, then use the median trend value.
    proxy_values = [conservative_hrv_proxy_from_bpm(bpm) for bpm in bpm_values]
    ordered_proxy_values = sorted(proxy_values)
    proxy_ms = ordered_proxy_values[len(ordered_proxy_values) // 2]

    if average_bpm >= 78 or spread >= 25:
        status_text = "略有波动"
    else:
        status_text = "平稳"

    chart_data = [
        {"time": sample[0].strftime("%H:%M"), "value": proxy_value}
        for sample, proxy_value in zip(selected, proxy_values)
    ]
    chart_min = min(proxy_values)
    chart_max = max(proxy_values)

    return {
        "displayMode": "proxy",
        "hrvSource": "sparse_bpm_proxy",
        "proxyMs": proxy_ms,
        "proxyQuality": min(55, 30 + min(25, len(selected))),
        "statusText": status_text,
        "tips": HRV_PROXY_SPARSE_TIPS,
        "emptyReason": "",
        "algorithmVersion": f"{HRV_PROXY_ALGORITHM_VERSION}_sparse_v2",
        "validBpmCount": len(selected),
        "proxyWindowCount": 1,
        "medianBpm": int(round(median_bpm)),
        "sparseEstimate": True,
        "chartData": chart_data,
        "newValue": str(proxy_values[-1]),
        "avgValue": str(proxy_ms),
        "minValue": str(chart_min),
        "maxValue": str(chart_max),
        "avgValueRange": f"{chart_min}-{chart_max}",
    }


def build_hrv_proxy_display(
    db: Session,
    user_id: int,
    date_value: str | None,
    *,
    start_time: datetime | None = None,
    end_time: datetime | None = None,
    context: str = "day",
    allow_sparse_pressure: bool = False,
) -> dict:
    if start_time and end_time:
        date_clause = "record_time between :start_time and :end_time"
        params = {
            "user_id": user_id,
            "start_time": start_time,
            "end_time": end_time,
            "max_record_time": max_visible_record_time(),
        }
    elif date_value:
        date_clause = "date(record_time)=:date_value"
        params = {
            "user_id": user_id,
            "date_value": date_value,
            "max_record_time": max_visible_record_time(),
        }
    else:
        return hrv_proxy_empty_meta("no_bpm_data")
    rows = db.execute(
        text(
            f"""
            select record_time, heart_rate, motion_intensity, sleep_state
            from health_raw
            where user_id=:user_id and {date_clause}
              and heart_rate is not null
              and record_time <= :max_record_time
            order by record_time
            """
        ),
        params,
    ).mappings().all()
    normalized_rows = [dict(row) for row in rows]
    result = estimate_hrv_proxy_display(normalized_rows, context=context)
    if allow_sparse_pressure and result.get("displayMode") != "proxy":
        result = estimate_sparse_hrv_proxy_display(normalized_rows)
    log_event = "hrv_fallback_calculated" if result.get("displayMode") == "proxy" else "hrv_fallback_rejected"
    write_algorithm_log(
        log_event,
        user_id=user_id,
        date_value=date_value,
        context=context,
        source=result.get("hrvSource"),
        quality=result.get("proxyQuality"),
        valid_bpm_count=result.get("validBpmCount"),
        empty_reason=result.get("emptyReason"),
        algorithm_version=result.get("algorithmVersion") or HRV_PROXY_ALGORITHM_VERSION,
    )
    return result


def build_vital_sign_payload(db: Session, user_id: int, date_value: str | None) -> dict:
    summary = daily_summary(db, user_id, date_value) or {}
    heart_stats = raw_metric_stats(db, user_id, date_value, "heart_rate")
    spo2_stats = raw_metric_stats(db, user_id, date_value, "spo2")
    hrv_stats = raw_metric_stats(db, user_id, date_value, "hrv")
    temperature_stats = raw_metric_stats(db, user_id, date_value, "temperature")
    stress_stats = raw_metric_stats(db, user_id, date_value, "stress")
    blood_sugar_stats = raw_metric_stats(db, user_id, date_value, "blood_sugar")
    systolic_stats = raw_metric_stats(db, user_id, date_value, "systolic")
    diastolic_stats = raw_metric_stats(db, user_id, date_value, "diastolic")

    heart_rate_avg = rounded_metric(summary_metric_or_raw(summary, "heartRateAvg", heart_stats))
    spo2_avg = rounded_metric(summary_metric_or_raw(summary, "spo2Avg", spo2_stats))
    hrv_avg = rounded_metric(summary_metric_or_raw(summary, "hrvAvg", hrv_stats))
    temperature_avg = rounded_metric(summary_metric_or_raw(summary, "temperatureAvg", temperature_stats), 1)
    stress_avg = summary_metric_or_raw(summary, "stressAvg", stress_stats, zero_invalid=False)
    blood_sugar_avg = summary_metric_or_raw(summary, "bloodSugarAvg", blood_sugar_stats)
    systolic_avg = summary_metric_or_raw(summary, "systolicAvg", systolic_stats)
    diastolic_avg = summary_metric_or_raw(summary, "diastolicAvg", diastolic_stats)

    vital_scores = [
        summary.get("heartRateScore") if summary.get("heartRateScore") is not None else l3_score_heart_rate(heart_rate_avg),
        summary.get("spo2Score") if summary.get("spo2Score") is not None else l3_score_spo2(spo2_avg),
        summary.get("temperatureScore")
        if summary.get("temperatureScore") is not None
        else health.calculate_temperature_score(temperature_stats["values"]),
    ]
    vital_scores = [item for item in vital_scores if item is not None]
    hrv_display = hrv_real_display_meta() if hrv_avg not in (None, "", 0, "0") else build_hrv_proxy_display(
        db,
        user_id,
        date_value,
        allow_sparse_pressure=True,
    )
    return {
        "overallScore": round(sum(vital_scores) / len(vital_scores)) if vital_scores else summary.get("healthScore"),
        "heartRate": rounded_metric(heart_rate_avg) or 0,
        "spo2": rounded_metric(spo2_avg) or 0,
        "heartRateChart": raw_points(db, user_id, date_value, "heart_rate"),
        "heartRateAvg": heart_rate_avg,
        "hrv": hrv_avg,
        "hrvAvg": hrv_avg,
        "hrvMin": rounded_metric(summary.get("hrvMin") if summary.get("hrvMin") is not None else hrv_stats["min"]),
        "hrvMax": rounded_metric(summary.get("hrvMax") if summary.get("hrvMax") is not None else hrv_stats["max"]),
        "hrvChart": raw_points(db, user_id, date_value, "hrv"),
        "hrvDisplay": hrv_display,
        "spo2Avg": spo2_avg,
        "spo2Chart": raw_points(db, user_id, date_value, "spo2"),
        "temperatureAvg": temperature_avg,
        "stressAvg": stress_avg,
        "bloodSugar": blood_sugar_avg,
        "bloodSugarAvg": blood_sugar_avg,
        "bloodSugarMin": summary.get("bloodSugarMin") if summary.get("bloodSugarMin") is not None else blood_sugar_stats["min"],
        "bloodSugarMax": summary.get("bloodSugarMax") if summary.get("bloodSugarMax") is not None else blood_sugar_stats["max"],
        "bloodSugarChart": raw_points(db, user_id, date_value, "blood_sugar"),
        "systolic": systolic_avg,
        "diastolic": diastolic_avg,
        "bloodPressure": f"{round(float(systolic_avg))}/{round(float(diastolic_avg))}" if systolic_avg is not None and diastolic_avg is not None else None,
        "systolicAvg": systolic_avg,
        "systolicMin": summary.get("systolicMin") if summary.get("systolicMin") is not None else systolic_stats["min"],
        "systolicMax": summary.get("systolicMax") if summary.get("systolicMax") is not None else systolic_stats["max"],
        "diastolicAvg": diastolic_avg,
        "diastolicMin": summary.get("diastolicMin") if summary.get("diastolicMin") is not None else diastolic_stats["min"],
        "diastolicMax": summary.get("diastolicMax") if summary.get("diastolicMax") is not None else diastolic_stats["max"],
        "systolicChart": raw_points(db, user_id, date_value, "systolic"),
        "diastolicChart": raw_points(db, user_id, date_value, "diastolic"),
        "algorithm": {},
        "summary": summary,
    }


def data_detail_response(
    db: Session,
    user_id: int,
    date_value: str | None,
    field: str,
    score_field: str | None = None,
    summary_avg_field: str | None = None,
    latest_desc: str | None = None,
    period_type: str = "day",
) -> dict:
    normalized_period = str(period_type or "day").strip().lower()
    if normalized_period not in {"week", "month"}:
        normalized_period = "day"

    if normalized_period != "day":
        try:
            anchor_date = datetime.strptime(str(date_value or "")[:10], "%Y-%m-%d").date()
        except ValueError:
            anchor_date = date.today()

        if normalized_period == "week":
            start_date = anchor_date - timedelta(days=anchor_date.weekday())
            end_date = start_date + timedelta(days=6)
        else:
            start_date = anchor_date.replace(day=1)
            if start_date.month == 12:
                next_month = date(start_date.year + 1, 1, 1)
            else:
                next_month = date(start_date.year, start_date.month + 1, 1)
            end_date = next_month - timedelta(days=1)

        start_time = datetime.combine(start_date, time.min)
        end_time = datetime.combine(end_date, time.max)
        series = raw_series_between(db, user_id, start_time, end_time, field)
        grouped_values: dict[date, list[float]] = {}
        raw_period_values: list[float] = []
        latest_value = None
        for item in series:
            record_time = coerce_datetime(item.get("recordTime") or item.get("record_time"))
            try:
                value = float(item.get("value"))
            except (TypeError, ValueError):
                continue
            if record_time is None:
                continue
            grouped_values.setdefault(record_time.date(), []).append(value)
            raw_period_values.append(value)
            latest_value = value

        summaries = summaries_between(db, user_id, start_date, end_date)
        summary_by_date: dict[date, dict] = {}
        for item in summaries:
            try:
                item_date = datetime.strptime(str(item.get("recordDate") or "")[:10], "%Y-%m-%d").date()
            except ValueError:
                continue
            summary_by_date[item_date] = item

        chart_values: list[tuple[date, float]] = []
        cursor = start_date
        while cursor <= end_date:
            values_for_day = grouped_values.get(cursor, [])
            daily_value = (sum(values_for_day) / len(values_for_day)) if values_for_day else None
            if daily_value is None and summary_avg_field:
                summary_value = (summary_by_date.get(cursor) or {}).get(summary_avg_field)
                try:
                    daily_value = float(summary_value) if summary_value not in (None, "", 0, "0") else None
                except (TypeError, ValueError):
                    daily_value = None
            if daily_value is not None:
                chart_values.append((cursor, daily_value))
            cursor += timedelta(days=1)

        average_values = [value for _, value in chart_values]
        avg_value = sum(average_values) / len(average_values) if average_values else None
        range_values = raw_period_values or average_values
        min_value = min(range_values) if range_values else None
        max_value = max(range_values) if range_values else None
        if latest_value is None and chart_values:
            latest_value = chart_values[-1][1]
        digits = 1 if field == "temperature" else 0

        def format_period_metric(value, fallback: str = "0") -> str:
            if value in (None, ""):
                return fallback
            try:
                number = float(value)
            except (TypeError, ValueError):
                return str(value)
            if digits <= 0:
                return str(int(round(number)))
            return f"{number:.1f}"

        score_values = [
            float(item.get(score_field))
            for item in summaries
            if score_field and item.get(score_field) not in (None, "")
        ]
        latest_summary = summaries[-1] if summaries else {}
        payload = {
            "healthScore": round(sum(score_values) / len(score_values)) if score_values else None,
            "latestDesc": latest_desc or latest_summary.get("healthLevel"),
            "minValue": format_period_metric(min_value),
            "maxValue": format_period_metric(max_value),
            "newValue": format_period_metric(latest_value),
            "avgValue": format_period_metric(avg_value),
            "avgValueRange": f"{format_period_metric(min_value)}-{format_period_metric(max_value)}" if range_values else "--",
            "baseValue": format_period_metric(avg_value),
            "baseValueMax": format_period_metric(max_value),
            "baseValueMin": format_period_metric(min_value),
            "diffValue": "0",
            "type": normalized_period,
            "granularity": "day",
            "startDate": start_date.isoformat(),
            "endDate": end_date.isoformat(),
            "chartData": [
                {"time": item_date.strftime("%m-%d"), "value": format_period_metric(value)}
                for item_date, value in chart_values
            ],
        }
        if field == "hrv":
            payload.update(hrv_real_display_meta() if average_values else hrv_proxy_empty_meta("no_bpm_data"))
        return localize_payload_levels(payload)

    summary = daily_summary(db, user_id, date_value) or {}
    values = raw_values(db, user_id, date_value, field)
    avg_value = sum(values) / len(values) if values else summary.get(summary_avg_field or "")
    min_value = min(values) if values else None
    max_value = max(values) if values else None
    new_value = values[-1] if values else None
    digits = 1 if field == "temperature" else 0

    def format_detail_metric(value, fallback: str = "0") -> str:
        if value in (None, ""):
            return fallback
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        if digits <= 0:
            return str(int(round(number)))
        return f"{number:.1f}"

    payload = {
        "healthScore": summary.get(score_field) if score_field else summary.get("healthScore"),
        "latestDesc": latest_desc or summary.get("healthLevel"),
        "minValue": format_detail_metric(min_value),
        "maxValue": format_detail_metric(max_value),
        "newValue": format_detail_metric(new_value),
        "avgValue": format_detail_metric(avg_value),
        "avgValueRange": f"{format_detail_metric(min_value)}-{format_detail_metric(max_value)}",
        "baseValue": format_detail_metric(avg_value),
        "baseValueMax": format_detail_metric(max_value),
        "baseValueMin": format_detail_metric(min_value),
        "diffValue": "0",
        "type": "day",
        "granularity": "hour",
        "startDate": date_value,
        "endDate": date_value,
        "chartData": raw_points(db, user_id, date_value, field),
    }
    if field == "hrv":
        hrv_display = (
            hrv_real_display_meta()
            if avg_value not in (None, "", 0, "0")
            else build_hrv_proxy_display(
                db,
                user_id,
                date_value,
                context="day",
                allow_sparse_pressure=True,
            )
        )
        payload.update(hrv_display)
    return localize_payload_levels(payload)


def sleep_metric_detail_response(
    db: Session,
    user_id: int,
    date_value: str | None,
    field: str,
    score_field: str | None = None,
    summary_avg_field: str | None = None,
    latest_desc: str | None = None,
) -> dict:
    summary = daily_summary(db, user_id, date_value) or {}
    start_time, end_time = sleep_metric_window(db, user_id, date_value)
    series = raw_series_between(db, user_id, start_time, end_time, field)
    values = [
        float(item.get("value") or 0)
        for item in series
        if item.get("value") is not None
    ]
    avg_value = sum(values) / len(values) if values else summary.get(summary_avg_field or "")
    min_value = min(values) if values else None
    max_value = max(values) if values else None
    new_value = values[-1] if values else None
    digits = 1 if field == "temperature" else 0

    def format_detail_metric(value, fallback: str = "0") -> str:
        if value in (None, ""):
            return fallback
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        if digits <= 0:
            return str(int(round(number)))
        return f"{number:.1f}"

    chart_data = raw_points_from_series(series, field)
    metric_source = "sleep-window-raw" if chart_data else "none"
    if not chart_data and avg_value not in (None, "", 0, "0") and start_time and end_time:
        fallback_value = format_detail_metric(avg_value)
        chart_data = [
            {"time": start_time.strftime("%H:%M"), "value": fallback_value},
            {"time": end_time.strftime("%H:%M"), "value": fallback_value},
        ]
        metric_source = "daily-summary-fallback"
        min_value = avg_value
        max_value = avg_value
        new_value = avg_value

    payload = {
        "healthScore": summary.get(score_field) if score_field else summary.get("healthScore"),
        "latestDesc": latest_desc or summary.get("healthLevel"),
        "minValue": format_detail_metric(min_value),
        "maxValue": format_detail_metric(max_value),
        "newValue": format_detail_metric(new_value),
        "avgValue": format_detail_metric(avg_value),
        "avgValueRange": f"{format_detail_metric(min_value)}-{format_detail_metric(max_value)}",
        "baseValue": format_detail_metric(avg_value),
        "baseValueMax": format_detail_metric(max_value),
        "baseValueMin": format_detail_metric(min_value),
        "diffValue": "0",
        "type": "sleep",
        "granularity": "sleep",
        "startDate": start_time.isoformat(sep=" ") if start_time else date_value,
        "endDate": end_time.isoformat(sep=" ") if end_time else date_value,
        "metricSource": metric_source,
        "chartData": chart_data,
    }
    if field == "hrv":
        hrv_display = (
            hrv_real_display_meta()
            if avg_value not in (None, "", 0, "0")
            else build_hrv_proxy_display(
                db,
                user_id,
                date_value,
                start_time=start_time,
                end_time=end_time,
                context="sleep",
                allow_sparse_pressure=True,
            )
        )
        payload.update(hrv_display)
    return localize_payload_levels(payload)


def motion_intensity_counts(db: Session, user_id: int, date_value: str | None) -> dict[str, int]:
    rows = raw_series(db, user_id, date_value, "motion_intensity")
    counts = {"inactive": 0, "low": 0, "moderate": 0, "high": 0}
    for item in rows:
        value = int(item.get("value") or 0)
        if value <= 0:
            counts["inactive"] += 1
        elif value == 1:
            counts["low"] += 1
        elif value == 2:
            counts["moderate"] += 1
        else:
            counts["high"] += 1
    return counts


def health_report_payload(db: Session, user: dict, request: Request) -> dict:
    user_id = int(user["id"])
    summary = daily_summary(db, user_id, date.today().isoformat()) or {}
    heart_rate = rounded_metric(request.query_params.get("heartRate") or summary.get("heartRateAvg")) or 0
    hrv = rounded_metric(request.query_params.get("hrv") or summary.get("hrvAvg")) or 0
    spo2 = rounded_metric(request.query_params.get("spo2") or summary.get("spo2Avg")) or 0
    temperature = rounded_metric(request.query_params.get("temperature") or summary.get("temperatureAvg"), 1) or 0
    stress = request.query_params.get("stress") or summary.get("stressAvg") or 0
    score_value = int(summary.get("healthScore") or 0)
    return {
        "userInfo": {
            "nickname": user.get("nickname") or user.get("nickName") or "",
            "avatar": user.get("avatar") or "",
            "reportDate": date.today().isoformat(),
        },
        "healthScore": {
            "score": score_value,
            "level": score_level(score_value),
        },
        "radarChart": {
            "exercise": str(summary.get("motionScore") or 0),
            "stress": str(summary.get("stressScore") or stress or 0),
            "spo2": str(summary.get("spo2Score") or spo2 or 0),
            "hrv": str(summary.get("hrvScore") or hrv or 0),
            "heartRate": str(summary.get("heartRateScore") or heart_rate or 0),
            "sleep": str(summary["sleepScore"]) if summary.get("sleepScore") is not None else None,
            "temperature": str(summary.get("temperatureScore") or temperature or 0),
        },
        "indicators": {
            "heartRate": str(heart_rate),
            "hrv": str(hrv),
            "spo2": str(spo2),
            "temperature": str(temperature),
            "stress": str(stress),
            "exercise": str(summary.get("motionScore") or 0),
            "activity": str(summary.get("activeTime") or 0),
            "sleep": str(summary.get("sleepTotalTime") or 0),
        },
    }


def score_level(value: int | float | None) -> str:
    score_value = int(value or 0)
    if score_value >= 85:
        return "优秀"
    if score_value >= 60:
        return "良好"
    return "待改善"


LEVEL_TEXT_MAP = {
    "needs improvement": "待改善",
    "needsimprovement": "待改善",
    "need improvement": "待改善",
    "needimprovement": "待改善",
    "improvement needed": "待改善",
    "improvementneeded": "待改善",
    "suboptimal": "待改善",
    "insufficient": "不足",
    "inadequate": "不足",
    "very poor": "待改善",
    "poor": "待改善",
    "bad": "待改善",
    "worse": "有下降",
    "worsened": "有下降",
    "declined": "有下降",
    "inactive": "静息",
    "sedentary": "久坐",
    "low activity": "活动偏低",
    "lowactivity": "活动偏低",
    "high activity": "活动偏高",
    "highactivity": "活动偏高",
    "insufficient activity": "活动不足",
    "insufficientactivity": "活动不足",
    "activity": "活动",
    "lifestyle": "生活习惯",
    "sleep": "睡眠",
    "sleep activation": "睡眠激活",
    "sleepactivation": "睡眠激活",
    "sleep preparation": "睡眠准备",
    "sleeppreparation": "睡眠准备",
    "sleep recovery": "睡眠恢复",
    "sleeprecovery": "睡眠恢复",
    "sleep rhythm": "睡眠节律",
    "sleeprhythm": "睡眠节律",
    "sleep quality": "睡眠质量",
    "sleepquality": "睡眠质量",
    "sleep duration": "睡眠时长",
    "sleepduration": "睡眠时长",
    "risk": "风险",
    "activity risk": "活动强度",
    "activityrisk": "活动强度",
    "sedentary risk": "久坐风险",
    "sedentaryrisk": "久坐风险",
    "exercise regularity": "运动规律性",
    "exerciseregularity": "运动规律性",
    "score": "评分",
    "quality": "质量",
    "duration": "时长",
    "preparation": "准备",
    "recovery": "恢复",
    "regularity": "规律性",
    "rhythm": "节律",
    "activation": "激活",
    "vital signs": "生命体征",
    "vitalsigns": "生命体征",
    "heart rate": "心率",
    "heartrate": "心率",
    "blood oxygen": "血氧",
    "bloodoxygen": "血氧",
    "body temperature": "体温",
    "bodytemperature": "体温",
    "active": "活跃",
    "very low": "很低",
    "light": "偏低",
    "low": "偏低",
    "low intensity": "低强度",
    "lowintensity": "低强度",
    "normal": "正常",
    "medium": "正常",
    "moderate": "中等",
    "medium intensity": "中等强度",
    "mediumintensity": "中等强度",
    "moderate intensity": "中等强度",
    "moderateintensity": "中等强度",
    "fair": "一般",
    "average": "一般",
    "below average": "待改善",
    "good": "良好",
    "better": "有改善",
    "improved": "有改善",
    "great": "优秀",
    "excellent": "优秀",
    "optimal": "优秀",
    "ideal": "优秀",
    "high": "偏高",
    "very high": "很高",
    "intense": "高强度",
    "severe": "严重",
    "mild": "轻度",
    "sufficient": "充足",
    "adequate": "充足",
    "needs attention": "待关注",
    "need attention": "待关注",
    "attention needed": "待关注",
    "room for improvement": "待改善",
    "roomforimprovement": "待改善",
    "not ideal": "待改善",
    "notideal": "待改善",
    "not good": "待改善",
    "notgood": "待改善",
    "relax": "放松",
    "relaxed": "放松",
    "no change": "保持不变",
    "nochange": "保持不变",
    "unchanged": "保持不变",
    "stable": "保持不变",
    "low risk": "低风险",
    "lowrisk": "低风险",
    "medium risk": "中风险",
    "mediumrisk": "中风险",
    "moderate risk": "中风险",
    "moderaterisk": "中风险",
    "high risk": "高风险",
    "highrisk": "高风险",
    "normal load": "正常负荷",
    "normalload": "正常负荷",
    "light load": "轻度负荷",
    "lightload": "轻度负荷",
    "heavy load": "重度负荷",
    "heavyload": "重度负荷",
    "awake": "清醒",
    "rem": "快速眼动",
    "light sleep": "浅睡",
    "deep": "深睡",
    "deep sleep": "深睡",
    "core sleep": "核心睡眠",
    "pending": "等待中",
    "pending key": "待配置",
    "pending_key": "待配置",
    "provider error": "服务异常",
    "provider_error": "服务异常",
    "error": "异常",
    "failed": "失败",
    "failure": "失败",
    "success": "成功",
    "ok": "正常",
}


def compact_level_text_key(value: str) -> str:
    return re.sub(r"[\W_]+", "", value.strip().lower())


COMPACT_LEVEL_TEXT_MAP = {compact_level_text_key(source): target for source, target in LEVEL_TEXT_MAP.items()}

NON_LOCALIZED_PAYLOAD_KEYS = {
    "metricsource",
    "hrvsource",
    "displaymode",
    "stagecode",
    "stage_code",
    "sleepstagecode",
    "sleep_stage_code",
    "sleepstage",
    "sleep_stage",
    "sleepstagename",
    "sleep_stage_name",
    "sleeptype",
    "sleep_type",
    "sleeptypename",
    "sleep_type_name",
}

MOJIBAKE_TEXT_REPLACEMENTS = {
    "淇濇寔涓嶅彉": "保持不变",
    "鐢熸椿涔犳儻璇勫垎": "生活习惯评分",
    "鐢熸椿涔犳儻": "生活习惯",
    "蹇冭剦浠嬬粛": "心脉介绍",
    "鑹ソ": "良好",
    "浼樼": "优秀",
    "灏忔椂": "小时",
    "鍒嗛挓": "分钟",
    "鍏呰冻": "充足",
    "姝ｅ父璐熻嵎": "正常负荷",
    "杞诲害璐熻嵎": "轻度负荷",
    "姝ｅ父": "正常",
    "涓嶈冻": "不足",
    "鏀炬澗": "放松",
    "涓瓑寮哄害": "中等强度",
    "涓瓑": "中等",
    "鍋忛珮": "偏高",
    "寰堥珮": "很高",
    "杈冨樊": "较差",
    "寰呮敼鍠?": "待改善",
    "娣辩潯": "深睡",
    "娴呯潯": "浅睡",
    "娓呴啋": "清醒",
    "灏忕潯": "小睡",
    "绠楁硶鎺ュ彛璇锋眰澶辫触": "算法接口请求失败",
    "绠楁硶鎺ュ彛杩炴帴澶辫触": "算法接口连接失败",
    "鏃犲コ鎬у仴搴峰熀纭€淇℃伅": "无女性健康基础信息",
}

LOCALIZED_TEXT_FALLBACK_KEYWORDS = (
    "status",
    "level",
    "risk",
    "type",
    "activation",
    "quality",
    "trend",
    "summary",
    "suggestion",
    "message",
    "desc",
    "text",
)


def should_localize_fallback_by_key(key) -> bool:
    key_text = str(key or "").lower()
    return any(keyword in key_text for keyword in LOCALIZED_TEXT_FALLBACK_KEYWORDS)


def replace_known_english_phrases(text_value: str) -> str:
    localized = text_value
    for source, target in sorted(LEVEL_TEXT_MAP.items(), key=lambda item: len(item[0]), reverse=True):
        pattern = r"\b" + re.escape(source).replace(r"\ ", r"\s+") + r"\b"
        localized = re.sub(pattern, target, localized, flags=re.IGNORECASE)
    localized = re.sub(r"\s+for\s+(.+)$", r"，\1相关", localized, flags=re.IGNORECASE)
    return localized


def localize_level_text(value, key=None):
    if not isinstance(value, str):
        return value
    text_value = value.strip()
    if not text_value:
        return value
    for source, target in MOJIBAKE_TEXT_REPLACEMENTS.items():
        text_value = text_value.replace(source, target)
    normalized = re.sub(r"[\s_-]+", " ", text_value).lower()
    if normalized in LEVEL_TEXT_MAP:
        return LEVEL_TEXT_MAP[normalized]
    compact = compact_level_text_key(text_value)
    if compact in COMPACT_LEVEL_TEXT_MAP:
        return COMPACT_LEVEL_TEXT_MAP[compact]
    trend_match = re.fullmatch(r"([+-]?\d+)\s+vs previous", normalized)
    if trend_match:
        diff = int(trend_match.group(1))
        if diff > 0:
            return f"较上期+{diff}"
        if diff < 0:
            return f"较上期{diff}"
        return "保持不变"
    text_value = replace_known_english_phrases(text_value)
    text_value = re.sub(r"\s+to\s+", " 至 ", text_value, flags=re.IGNORECASE)
    if should_localize_fallback_by_key(key) and re.search(r"[A-Za-z]", text_value):
        key_text = str(key or "").lower()
        if "risk" in key_text:
            return "风险待评估"
        if "status" in key_text:
            return "待处理"
        if "activation" in key_text:
            return "待改善"
        return "待改善"
    return text_value


def localize_payload_levels(payload, key=None):
    if isinstance(payload, list):
        return [localize_payload_levels(item, key=key) for item in payload]
    if not isinstance(payload, dict):
        return localize_level_text(payload, key=key)

    localized = {}
    for key, value in payload.items():
        if isinstance(value, (dict, list)):
            localized[key] = localize_payload_levels(value, key=key)
            continue

        key_text = str(key)
        if key_text.lower() in NON_LOCALIZED_PAYLOAD_KEYS:
            localized[key] = value
        elif key_text == "status" or key_text == "level" or key_text.endswith("Level"):
            localized[key] = localize_level_text(value, key=key)
        else:
            localized[key] = localize_level_text(value, key=key)
    return localized


def localized_success(payload=None, msg: str = "success"):
    return success(localize_payload_levels(payload), msg)


def week_start(value: date | None = None) -> date:
    value = value or date.today()
    return value - timedelta(days=value.weekday())


def week_label(start: date) -> str:
    return f"{start.month}/{start.day}"


def week_range_label(start: date, end: date) -> str:
    return f"{start.month:02d}-{start.day:02d} 至 {end.month:02d}-{end.day:02d}"


def week_ranges(current_start: date | None = None) -> list[tuple[date, date]]:
    current_start = current_start or week_start()
    return [(current_start - timedelta(weeks=index), current_start - timedelta(weeks=index) + timedelta(days=6)) for index in range(4, -1, -1)]


def summaries_between(db: Session, user_id: int, start: date, end: date, refresh: bool = False) -> list[dict]:
    if refresh:
        current = start
        while current <= min(end, date.today()):
            health.calculate_daily_summary(db, user_id, current)
            current += timedelta(days=1)
    rows = db.execute(
        text(
            """
            select * from health_daily_summary
            where user_id=:user_id and record_date between :start_date and :end_date
            order by record_date
            """
        ),
        {"user_id": user_id, "start_date": start.isoformat(), "end_date": end.isoformat()},
    ).all()
    result=[camelize_dict(dict(row._mapping)) for row in rows]
    for row in result:
        row['sleepScore']=upstream_sleep_page_score(db,user_id,str(row['recordDate']))[0]
    return result


def avg_value(items: list[dict], field: str, positive: bool = True) -> float | None:
    values = [
        float(item.get(field) or 0)
        for item in items
        if item.get(field) is not None and (not positive or float(item.get(field) or 0) > 0)
    ]
    return sum(values) / len(values) if values else None


def overview_payload(score_value: int | float | None = 0, prev_score: int | float | None = None, start: date | None = None, end: date | None = None, level_func=None) -> dict:
    if score_value is None:
        return {'level':None,'trend':None,'trendValue':None,'dateRange':week_range_label(start,end) if start and end else ''}
    value = int(round(score_value))
    level_func = level_func or score_level
    trend_value = int(round(value - prev_score)) if prev_score is not None and prev_score > 0 else 0
    if trend_value > 0:
        trend = f"较上期+{trend_value}"
    elif trend_value < 0:
        trend = f"较上期{trend_value}"
    else:
        trend = "保持不变"
    return {
        "level": level_func(value),
        "trend": trend,
        "trendValue": trend_value,
        "dateRange": week_range_label(start, end) if start and end else "",
    }


def score_item(value: int | float | None = None, prev_value: int | float | None = None, level_func=None) -> dict | None:
    if value is None:
        return None
    current = int(round(value))
    avg = int(round(prev_value)) if prev_value is not None and prev_value > 0 else None
    level_func = level_func or score_level
    return {
        "score": current - avg if avg is not None else None,
        "level": level_func(current),
        "current": current,
        "avg": avg,
    }


def recent_summaries(db: Session, user_id: int, days: int = 7) -> list[dict]:
    start = date.today() - timedelta(days=days - 1)
    return list(reversed(summaries_between(db, user_id, start, date.today(), refresh=True)))


def weekly_context(db: Session, user_id: int):
    current_start = week_start()
    current_end = current_start + timedelta(days=6)
    prev_start = current_start - timedelta(weeks=4)
    prev_end = current_start - timedelta(days=1)
    current = summaries_between(db, user_id, current_start, current_end, refresh=True)
    previous = summaries_between(db, user_id, prev_start, prev_end)
    return current_start, current_end, current, previous


def sleep_records_between(db: Session, user_id: int, start: date, end: date, require_start: bool = False, require_end: bool = False) -> list[dict]:
    clauses = ["user_id=:user_id", "date_ref between :start_date and :end_date"]
    if require_start:
        clauses.append("start_time is not null")
    if require_end:
        clauses.append("end_time is not null")
    rows = db.execute(
        text(f"select * from sleep_record where {' and '.join(clauses)} order by date_ref, start_time"),
        {"user_id": user_id, "start_date": start.isoformat(), "end_date": end.isoformat()},
    ).all()
    return [camelize_dict(dict(row._mapping)) for row in rows]


def sleep_rhythm_score(records: list[dict]) -> int | None:
    minutes = []
    for item in records:
        if sleep_type_key(item.get("type")) in {"INVALID", "AWAKE", "NAP"}:
            continue
        start_time = item.get("startTime")
        if isinstance(start_time, datetime):
            minute = start_time.hour * 60 + start_time.minute
            if minute < 720:
                minute += 1440
            minutes.append(minute)
    if len(minutes) < 2:
        return None
    avg = sum(minutes) / len(minutes)
    std_dev = math.sqrt(sum((value - avg) ** 2 for value in minutes) / len(minutes))
    if std_dev < 30:
        score = 90 + (30 - std_dev) / 3
    elif std_dev < 60:
        score = 70 + (60 - std_dev) / 1.5
    elif std_dev < 90:
        score = 50 + (90 - std_dev) / 2
    else:
        score = max(30, 50 - (std_dev - 90) / 3)
    return int(round(clamp_score(score)))


def recovery_score(items: list[dict]) -> int | None:
    scores = []
    for item in items:
        total = int(item.get("sleepTotalTime") or 0)
        if total <= 0:
            continue
        recovery_ratio_value = (int(item.get("sleepDeepTime") or 0) + int(item.get("sleepRemTime") or 0)) * 100 / total
        hours = total // 60
        if 7 <= hours <= 9:
            duration_score = 100
        elif 6 <= hours < 7 or 9 < hours <= 10:
            duration_score = 80
        elif 5 <= hours < 6:
            duration_score = 60
        else:
            duration_score = 40
        if 25 <= recovery_ratio_value <= 35:
            recovery_score_value = 100
        elif 20 <= recovery_ratio_value < 25 or 35 < recovery_ratio_value <= 40:
            recovery_score_value = 80
        elif 15 <= recovery_ratio_value < 20:
            recovery_score_value = 60
        else:
            recovery_score_value = 40
        scores.append((duration_score + recovery_score_value) // 2)
    return int(sum(scores) / len(scores)) if scores else None


def recovery_ratio(items: list[dict]) -> int | None:
    total = sum(int(item.get("sleepTotalTime") or 0) for item in items)
    recovery = sum(int(item.get("sleepDeepTime") or 0) + int(item.get("sleepRemTime") or 0) for item in items)
    return round(recovery * 100 / total) if total else None


def sedentary_score(items: list[dict]) -> int | None:
    scores = []
    for item in items:
        steps = int(item.get("totalSteps") or 0)
        active = int(item.get("activeTime") or 0)
        if steps >= 10000:
            step_score = 100
        elif steps >= 8000:
            step_score = 90
        elif steps >= 6000:
            step_score = 75
        elif steps >= 4000:
            step_score = 60
        elif steps >= 2000:
            step_score = 45
        else:
            step_score = 30
        if active >= 90:
            active_score = 100
        elif active >= 60:
            active_score = 90
        elif active >= 45:
            active_score = 75
        elif active >= 30:
            active_score = 60
        else:
            active_score = 40
        scores.append((step_score + active_score) // 2)
    return int(sum(scores) / len(scores)) if scores else None


def intensity_score(items: list[dict]) -> int | None:
    scores = []
    for item in items:
        active = int(item.get("activeTime") or 0)
        if active >= 60:
            scores.append(100)
        elif active >= 45:
            scores.append(90)
        elif active >= 30:
            scores.append(80)
        elif active >= 20:
            scores.append(70)
        elif active >= 10:
            scores.append(55)
        else:
            scores.append(40)
    return int(sum(scores) / len(scores)) if scores else None


def regularity_score(items: list[dict]) -> int | None:
    if not items:
        return None
    active_days = sum(1 for item in items if int(item.get("totalSteps") or 0) >= 6000 or int(item.get("activeTime") or 0) >= 30)
    ratio = active_days / len(items)
    if ratio >= 0.7:
        days_score = 90
    elif ratio >= 0.5:
        days_score = 75
    elif ratio >= 0.3:
        days_score = 60
    else:
        days_score = 40
    steps = [int(item.get("totalSteps") or 0) for item in items if item.get("totalSteps") is not None]
    if len(steps) > 1 and sum(steps) > 0:
        mean = sum(steps) / len(steps)
        cv = math.sqrt(sum((value - mean) ** 2 for value in steps) / len(steps)) / mean
    else:
        cv = 0
    if cv < 0.2:
        regular_score = 90
    elif cv < 0.4:
        regular_score = 75
    elif cv < 0.6:
        regular_score = 60
    else:
        regular_score = 40
    return (days_score + regular_score) // 2


def weekly_trend(db: Session, user_id: int, scorer, level_func=None) -> list[dict]:
    level_func = level_func or score_level
    chart = []
    for start, end in week_ranges():
        items = summaries_between(db, user_id, start, end)
        score = scorer(items)
        chart.append({"weekLabel": week_label(start), "score": score, "value": score, "level": level_func(score) if score else None})
    return chart


def duration_text(minutes: int) -> str:
    hours = minutes // 60
    remain = minutes % 60
    return f"{hours}小时" if remain == 0 else f"{hours}小时{remain}分钟"


def duration_level(minutes: int) -> str:
    hours = minutes // 60
    if 7 <= hours <= 9:
        return "充足"
    if hours >= 6:
        return "正常"
    return "不足"


def trend_chart(items: list[dict], field: str = "healthScore") -> list[dict]:
    result = []
    for item in reversed(items):
        value = int(item.get(field) or 0)
        result.append({"weekLabel": str(item.get("recordDate") or "")[5:10], "level": score_level(value), "score": value, "value": value})
    return result


def vital_score_from_summaries(items: list[dict]) -> float | None:
    values = [
        avg_value(items, "heartRateScore"),
        avg_value(items, "hrvScore"),
        avg_value(items, "spo2Score"),
        avg_value(items, "temperatureScore"),
    ]
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def health_index_payload(db: Session, user_id: int) -> dict:
    current_start, current_end, current, previous = weekly_context(db, user_id)
    habit = avg_value(current, "healthScore")
    prev_habit = avg_value(previous, "healthScore")
    sleep_score = avg_value(current, "sleepScore")
    prev_sleep_score = avg_value(previous, "sleepScore")
    motion_score = avg_value(current, "motionScore")
    prev_motion_score = avg_value(previous, "motionScore")
    rhythm = sleep_rhythm_score(sleep_records_between(db, user_id, current_start, current_end, require_start=True))
    prev_rhythm = sleep_rhythm_score(sleep_records_between(db, user_id, current_start - timedelta(weeks=4), current_start - timedelta(days=1), require_start=True))
    recovery = recovery_score(current)
    prev_recovery = recovery_score(previous)
    sedentary = sedentary_score(current)
    prev_sedentary = sedentary_score(previous)
    regularity = regularity_score(current)
    prev_regularity = regularity_score(previous)
    vital_score = vital_score_from_summaries(current)
    prev_vital_score = vital_score_from_summaries(previous)
    stress_score = avg_value(current, "stressScore")
    prev_stress_score = avg_value(previous, "stressScore")
    score_parts = [item for item in (sleep_score, motion_score, stress_score, vital_score) if item is not None]
    if score_parts:
        habit = sum(score_parts) / len(score_parts)
    prev_parts = [item for item in (prev_sleep_score, prev_motion_score, prev_stress_score, prev_vital_score) if item is not None]
    if prev_parts:
        prev_habit = sum(prev_parts) / len(prev_parts)
    habit_overview = overview_payload(habit, prev_habit)
    return {
        "dateRange": week_range_label(current_start, current_end),
        "habitScore": {
            "score": int(round(habit or 0)),
            "status": score_level(habit),
            "trend": habit_overview["trend"],
            "trendValue": habit_overview["trendValue"],
            "level": score_level(habit),
        },
        "sleep": {
            "preparation": score_item(sleep_score, prev_sleep_score),
            "rhythm": score_item(rhythm, prev_rhythm),
            "recovery": score_item(recovery, prev_recovery),
            "activation": score_item(sleep_score, prev_sleep_score),
        },
        "activity": {
            "sedentaryRisk": score_item(sedentary, prev_sedentary),
            "activityRisk": score_item(motion_score, prev_motion_score),
            "exerciseRegularity": score_item(regularity, prev_regularity),
        },
    }


def post_json(url: str, payload: dict, timeout: int = 20) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        if url.rstrip('/').endswith('/physicalHealth/sleepScore'):
            import ssl
            import certifi
            # Explicit trust bundle: independent of BaoTa shell/env loading.
            context = ssl.create_default_context(cafile=certifi.where())
            connection = urllib.request.urlopen(request, timeout=timeout, context=context)
        else:
            connection = urllib.request.urlopen(request, timeout=timeout)
        with connection as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        if exc.code == 422 and url.rstrip('/').endswith('/physicalHealth/sleepScore'):
            try:
                rejected=json.loads(body)
                if isinstance(rejected,dict):
                    return {key:rejected[key] for key in ('score','diagnostics','metrics','requestId','algorithmVersion','scoreExplanation','durationDetails','level') if key in rejected} | {'httpStatus':422}
            except (ValueError,TypeError):
                pass
        raise RuntimeError(f"算法接口请求失败: HTTP {exc.code} {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"算法接口连接失败: {exc.reason}") from exc
    return json.loads(body) if body else {}


def algorithm_enabled() -> bool:
    return bool(settings.other_api_base_url)


def algorithm_path(path: str) -> str:
    base_url = (settings.sleep_score_base_url if path == "/physicalHealth/sleepScore" else settings.other_api_base_url).rstrip("/")
    return base_url + path


def algorithm_user_name_from_id(user_id) -> str:
    if user_id in (None, ""):
        return ""
    try:
        normalized_user_id = int(user_id)
    except (TypeError, ValueError):
        return ""
    db = SessionLocal()
    try:
        row = db.execute(
            text("select nick_name from app_user where id=:id and del_flag=0 limit 1"),
            {"id": normalized_user_id},
        ).first()
        if row:
            nick_name = str(row._mapping.get("nick_name") or "").strip()
            if nick_name:
                return nick_name
    except Exception as exc:
        write_algorithm_log("user_name_lookup_error", user_id=normalized_user_id, error=str(exc))
    finally:
        db.close()
    return f"用户{normalized_user_id}"


def algorithm_payload_with_user_id(payload: dict, context: dict | None = None) -> dict:
    context = context or {}
    user_id = payload.get("user_id") or context.get("user_id") or context.get("userId")
    if user_id not in (None, ""):
        payload["user_id"] = user_id
    user_name = (
        payload.get("user_name")
        or context.get("user_name")
        or context.get("userName")
        or context.get("nick_name")
        or context.get("nickName")
    )
    if user_name not in (None, ""):
        user_name = str(user_name).strip()
    if not user_name and user_id not in (None, ""):
        user_name = algorithm_user_name_from_id(user_id)
    if user_name:
        payload["user_name"] = user_name
    return payload


def call_algorithm(path: str, payload: dict, default: dict | None = None, context: dict | None = None, timeout: int = 20) -> dict:
    payload = algorithm_payload_with_user_id(payload, context)
    if not (bool(settings.sleep_score_base_url) if path == "/physicalHealth/sleepScore" else algorithm_enabled()):
        write_algorithm_log("disabled", path=path, context=context or {}, payload=payload)
        return default or {}
    call_id = uuid4().hex
    url = algorithm_path(path)
    records = payload.get("records") if isinstance(payload, dict) else None
    write_algorithm_log("request", callId=call_id, path=path, url=url, context=context or {}, recordCount=len(records) if isinstance(records, list) else None, payload=payload)
    try:
        result = post_json(url, payload, timeout=timeout)
        write_algorithm_log("response", callId=call_id, path=path, url=url, context=context or {}, result=result)
        return result
    except Exception as exc:
        write_algorithm_log("error", callId=call_id, path=path, url=url, context=context or {}, error=str(exc), payload=payload)
        if path == '/physicalHealth/sleepScore':
            import ssl
            cause = getattr(exc, '__cause__', None)
            reason = getattr(cause, 'reason', cause)
            code = ('tls_certificate_failed' if isinstance(reason, ssl.SSLCertVerificationError) else
                    'upstream_timeout' if isinstance(reason, TimeoutError) or isinstance(exc, TimeoutError) else
                    'upstream_request_failed')
            return {'diagnostics': {'outcome':'failed','issues':[{'code':code}]}}
        return default or {}


def epoch_seconds(value) -> int:
    if isinstance(value, datetime):
        return int(value.timestamp())
    if isinstance(value, date):
        return int(datetime(value.year, value.month, value.day).timestamp())
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return int(parsed.timestamp())
    except Exception:
        return 0


def int_value(value, default: int = 0) -> int:
    try:
        if value is None:
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def float_value(value, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def sleep_type_value(value) -> int:
    key = sleep_type_key(value)
    return {"INVALID": 0, "AWAKE": 1, "LIGHT": 2, "DEEP": 3, "REM": 4, "NAP": 5}.get(key, int_value(value))


def algorithm_sleep_type_value(value) -> int | None:
    key = sleep_type_key(value)
    mapping = {"AWAKE": 0, "LIGHT": 1, "DEEP": 2, "REM": 3, "NAP": 0}
    return mapping.get(key)


def valid_range(value, low: float, high: float) -> float | None:
    number = float_value(value)
    return number if low <= number <= high else None


def temperature_celsius(value) -> float | None:
    number = float_value(value)
    if 3000 <= number <= 4500:
        return number / 100.0
    if 250 <= number <= 450:
        return number / 10.0
    if 25 <= number <= 45:
        return number
    return None


def dedupe_records(records: list[dict]) -> list[dict]:
    deduped: dict[int, dict] = {}
    for record in records:
        ts = int_value(record.get("ts"))
        if not ts:
            continue
        previous = deduped.get(ts)
        if previous is None:
            deduped[ts] = record
            continue
        merged = dict(previous)
        for key, value in record.items():
            if key == "ts":
                continue
            if value not in (None, "", 0, 0.0):
                merged[key] = value
        deduped[ts] = merged
    return [deduped[key] for key in sorted(deduped)]


def raw_health_rows(db: Session, user_id: int, start: date, end: date) -> list[dict]:
    rows = db.execute(
        text(
            """
            select record_time, heart_rate, hrv, spo2, temperature, stress,
                   step_count, motion_intensity, sleep_state
            from health_raw
            where user_id=:user_id
              and date(record_time) between :start_date and :end_date
            order by record_time
            """
        ),
        {"user_id": user_id, "start_date": start.isoformat(), "end_date": end.isoformat()},
    ).mappings().all()
    return [dict(row) for row in rows]


def hourly_activity_records(rows: list[dict]) -> list[dict]:
    buckets: dict[datetime, dict] = {}
    state_by_day: dict[date, dict[str, int | None]] = {}
    for row in rows:
        record_time = row.get("record_time")
        ts = epoch_seconds(record_time)
        if not ts or not isinstance(record_time, datetime):
            continue
        raw_steps = int_value(row.get("step_count"))
        day_state = state_by_day.setdefault(record_time.date(), {"last": None, "offset": 0})
        last_steps = day_state["last"]
        if last_steps is not None and raw_steps + 100 < int(last_steps):
            day_state["offset"] = int(day_state["offset"] or 0) + int(last_steps)
        normalized_steps = int(day_state["offset"] or 0) + raw_steps
        day_state["last"] = raw_steps
        hour = record_time.replace(minute=0, second=0, microsecond=0)
        bucket = buckets.setdefault(hour, {"ts": epoch_seconds(hour), "steps": 0, "activity": 0})
        bucket["steps"] = max(bucket["steps"], normalized_steps)
    # Second pass: mark hours with significant step increase as active
    sorted_hours = sorted(buckets.keys())
    for i, hour in enumerate(sorted_hours):
        bucket = buckets[hour]
        if i == 0:
            prev_steps = 0
        else:
            prev_hour = sorted_hours[i - 1]
            if (hour - prev_hour).total_seconds() <= 3600 and hour.date() == prev_hour.date():
                prev_steps = buckets[prev_hour]["steps"]
            else:
                prev_steps = 0
        step_delta = bucket["steps"] - prev_steps
        if step_delta > 200:
            bucket["activity"] = 1
    return dedupe_records([buckets[key] for key in sorted_hours])


def hourly_vital_records(rows: list[dict]) -> list[dict]:
    buckets: dict[datetime, dict[str, list[float]]] = {}
    for row in rows:
        record_time = row.get("record_time")
        if not isinstance(record_time, datetime):
            continue
        hour = record_time.replace(minute=0, second=0, microsecond=0)
        bucket = buckets.setdefault(hour, {"hr": [], "spo2": [], "hrv": [], "temp": []})
        for key, column, low, high in (
            ("hr", "heart_rate", 30, 220),
            ("spo2", "spo2", 70, 100),
            ("hrv", "hrv", 1, 200),
        ):
            value = valid_range(row.get(column), low, high)
            if value is not None:
                bucket[key].append(value)
        temp_value = temperature_celsius(row.get("temperature"))
        if temp_value is not None:
            bucket["temp"].append(temp_value)
    records = []
    for hour in sorted(buckets):
        bucket = buckets[hour]
        if any(bucket[key] for key in ("hr", "spo2", "hrv", "temp")):
            temp = round(sum(bucket["temp"]) / len(bucket["temp"]) * 100) if bucket["temp"] else 0
            records.append({
                "ts": epoch_seconds(hour),
                "hr": round(sum(bucket["hr"]) / len(bucket["hr"])) if bucket["hr"] else 0,
                "spo2": round(sum(bucket["spo2"]) / len(bucket["spo2"])) if bucket["spo2"] else 0,
                "hrv": round(sum(bucket["hrv"]) / len(bucket["hrv"])) if bucket["hrv"] else 0,
                "temp": temp,
            })
    return dedupe_records(records)


def daily_lifestyle_records(rows: list[dict]) -> list[dict]:
    buckets: dict[date, dict] = {}
    for row in rows:
        record_time = row.get("record_time")
        if not isinstance(record_time, datetime):
            continue
        bucket = buckets.setdefault(record_time.date(), {"ts": epoch_seconds(record_time.date()), "steps": 0, "sleep_counts": {}})
        bucket["steps"] = max(bucket["steps"], int_value(row.get("step_count")))
        sleep_type = algorithm_sleep_type_value(row.get("sleep_state"))
        if sleep_type is not None:
            bucket["sleep_counts"][sleep_type] = bucket["sleep_counts"].get(sleep_type, 0) + 1
    records = []
    for day in sorted(buckets):
        bucket = buckets[day]
        sleep_counts = bucket["sleep_counts"]
        sleep_type = max(sleep_counts, key=sleep_counts.get) if sleep_counts else 0
        records.append({"ts": bucket["ts"], "steps": bucket["steps"], "sleepType": sleep_type})
    return dedupe_records(records)


def hourly_stress_records(rows: list[dict]) -> list[dict]:
    buckets: dict[datetime, list[float]] = {}
    for row in rows:
        mapping = row_mapping(row)
        record_time = mapping.get("record_time")
        if not isinstance(record_time, datetime):
            continue
        stress = stress_value_from_row(mapping)
        if stress is None:
            continue
        hour = record_time.replace(minute=0, second=0, microsecond=0)
        buckets.setdefault(hour, []).append(stress)
    return [
        {"ts": epoch_seconds(hour), "stress": round(sum(values) / len(values), 2)}
        for hour, values in sorted(buckets.items())
        if values
    ]


_STRESS_ALGORITHM_CACHE_TTL_SECONDS = 10.0
_STRESS_ALGORITHM_CACHE: dict[str, tuple[float, dict]] = {}
_STRESS_ALGORITHM_CACHE_LOCK = threading.Lock()
_STRESS_ALGORITHM_KEY_LOCKS = tuple(threading.Lock() for _ in range(64))


def stress_algorithm_response(rows, context: dict) -> dict:
    records = hourly_stress_records([row_mapping(row) for row in rows])
    if not records:
        return {}
    cache_key = hashlib.sha256(
        json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    with _STRESS_ALGORITHM_CACHE_LOCK:
        now = perf_counter()
        cached = _STRESS_ALGORITHM_CACHE.get(cache_key)
        if cached and now - cached[0] < _STRESS_ALGORITHM_CACHE_TTL_SECONDS:
            write_algorithm_log(
                "algorithm_cache_hit",
                path="/physicalHealth/stressRatio",
                context=context,
                cache_age_ms=round((now - cached[0]) * 1000),
            )
            return dict(cached[1])
        key_lock = _STRESS_ALGORITHM_KEY_LOCKS[int(cache_key[:8], 16) % len(_STRESS_ALGORITHM_KEY_LOCKS)]

    # Detail and summary requests are often issued together.  Serialize only
    # identical payloads so the second caller can reuse the first result while
    # requests for other users/devices remain independent.
    with key_lock:
        with _STRESS_ALGORITHM_CACHE_LOCK:
            now = perf_counter()
            cached = _STRESS_ALGORITHM_CACHE.get(cache_key)
            if cached and now - cached[0] < _STRESS_ALGORITHM_CACHE_TTL_SECONDS:
                write_algorithm_log(
                    "algorithm_cache_hit_after_wait",
                    path="/physicalHealth/stressRatio",
                    context=context,
                    cache_age_ms=round((now - cached[0]) * 1000),
                )
                return dict(cached[1])

        result = localize_payload_levels(call_algorithm(
            "/physicalHealth/stressRatio",
            {"records": records},
            default={},
            context=context,
            timeout=3,
        ))
        cached_at = perf_counter()
        with _STRESS_ALGORITHM_CACHE_LOCK:
            expired_keys = [
                key
                for key, (created_at, _) in _STRESS_ALGORITHM_CACHE.items()
                if cached_at - created_at >= _STRESS_ALGORITHM_CACHE_TTL_SECONDS
            ]
            for key in expired_keys:
                _STRESS_ALGORITHM_CACHE.pop(key, None)
            _STRESS_ALGORITHM_CACHE[cache_key] = (cached_at, dict(result))
        return result


STRESS_EMOTION_KEYS = (
    "stressEmotion",
    "pressureEmotion",
    "emotion",
    "emotionLabel",
    "emotionStatus",
    "emotionalState",
    "mood",
    "moodLabel",
    "moodStatus",
    "mentalState",
)

STRESS_LEVEL_TEXTS = {"压力偏高", "偏高", "很高", "中等", "正常", "压力正常", "压力中等", "高压力"}


def text_from_algorithm_payload(payload, keys: tuple[str, ...]) -> str:
    if not isinstance(payload, dict):
        return ""

    def normalize_text(value) -> str:
        if isinstance(value, str):
            return value.strip()
        return ""

    def nested_text(value) -> str:
        direct = normalize_text(value)
        if direct:
            return direct
        if isinstance(value, dict):
            for nested_key in ("text", "label", "name", "value", "status", "state", "desc", "description"):
                text = nested_text(value.get(nested_key))
                if text:
                    return text
        return ""

    lower_key_map = {str(key).lower(): key for key in payload.keys()}
    for key in keys:
        actual_key = lower_key_map.get(key.lower())
        if actual_key is None:
            continue
        text = nested_text(payload.get(actual_key))
        if text:
            return text
    for value in payload.values():
        if isinstance(value, dict):
            text = text_from_algorithm_payload(value, keys)
            if text:
                return text
    return ""


def stress_emotion_from_algorithm(algorithm: dict) -> str:
    text = text_from_algorithm_payload(algorithm, STRESS_EMOTION_KEYS)
    if not text or text in STRESS_LEVEL_TEXTS:
        return ""
    return text


def algorithm_records(rows: list[dict], kind: str) -> list[dict]:
    if kind in {"activity", "sedentary", "regularity"}:
        return hourly_activity_records(rows)
    if kind == "vital":
        return hourly_vital_records(rows)
    if kind == "stress":
        return hourly_stress_records(rows)
    if kind == "lifestyle":
        return daily_lifestyle_records(rows)

    records = []
    for row in rows:
        ts = epoch_seconds(row.get("record_time"))
        if not ts:
            continue
        activity = int_value(row.get("motion_intensity"))
        if kind == "sleep":
            sleep_type = algorithm_sleep_type_value(row.get("sleep_state"))
            if sleep_type is not None:
                hrv_val = valid_range(row.get("hrv"), 1, 200)
                records.append({"ts": ts, "hrv": hrv_val if hrv_val is not None else 0.0, "activity": activity, "sleepType": sleep_type})
        elif kind == "rhythm":
            sleep_type = algorithm_sleep_type_value(row.get("sleep_state"))
            if sleep_type is not None:
                records.append({"ts": ts, "sleepType": sleep_type})
        elif kind == "activation":
            sleep_type = algorithm_sleep_type_value(row.get("sleep_state"))
            if sleep_type is not None:
                records.append({"ts": ts, "activity": activity, "sleepType": sleep_type})
        elif kind == "ovulation":
            hr = valid_range(row.get("heart_rate"), 30, 220)
            temp = temperature_celsius(row.get("temperature"))
            if hr is not None and temp is not None:
                records.append({"ts": ts, "hr": round(hr), "temp": round(temp * 100)})
    return dedupe_records(records)


def algorithm_report(db: Session, user_id: int, start: date, end: date) -> dict:
    day_rows = raw_health_rows(db, user_id, start, end)
    seven_day_rows = raw_health_rows(db, user_id, end - timedelta(days=6), end)
    regularity_rows = raw_health_rows(db, user_id, end - timedelta(days=27), end)
    lifestyle_rows = raw_health_rows(db, user_id, end - timedelta(days=29), end)
    sleep_records_payload = algorithm_records(day_rows, "sleep")
    vital_records_payload = algorithm_records(day_rows, "vital")
    stress_records_payload = algorithm_records(seven_day_rows, "stress")
    sedentary_records_payload = algorithm_records(day_rows, "sedentary")
    activity_records_payload = algorithm_records(day_rows, "activity")
    regularity_records_payload = algorithm_records(regularity_rows, "regularity")
    rhythm_records_payload = algorithm_records(regularity_rows, "rhythm")
    activation_records_payload = algorithm_records(day_rows, "activation")
    lifestyle_records_payload = algorithm_records(lifestyle_rows, "lifestyle")
    context = {"source": "algorithm_report", "userId": user_id, "userName": algorithm_user_name_from_id(user_id), "start": start.isoformat(), "end": end.isoformat()}
    write_algorithm_log(
        "build",
        context=context,
        counts={
            "raw": len(day_rows),
            "raw7d": len(seven_day_rows),
            "raw28d": len(regularity_rows),
            "raw30d": len(lifestyle_rows),
            "sleep": len(sleep_records_payload),
            "vital": len(vital_records_payload),
            "stress": len(stress_records_payload),
            "sedentary": len(sedentary_records_payload),
            "activity": len(activity_records_payload),
            "regularity": len(regularity_records_payload),
            "rhythm": len(rhythm_records_payload),
            "activation": len(activation_records_payload),
            "lifestyle": len(lifestyle_records_payload),
        },
    )
    payloads = {
        "sleepScore": ("/physicalHealth/sleepScore", {"records": sleep_records_payload}),
        "vitalSignsScore": ("/physicalHealth/vitalSignsScore", {"records": vital_records_payload}),
        "stressRatio": ("/physicalHealth/stressRatio", {"records": stress_records_payload}),
        "sedentaryRisk": ("/physicalHealth/sedentaryRisk", {"records": sedentary_records_payload}),
        "activityRisk": ("/physicalHealth/activityRisk", {"records": activity_records_payload}),
        "exerciseRegularity": ("/physicalHealth/exerciseRegularity", {"records": regularity_records_payload}),
        "sleepRhythm": ("/physicalHealth/sleepRhythm", {"records": rhythm_records_payload}),
        "sleepActivation": ("/physicalHealth/sleepActivation", {"records": activation_records_payload}),
        "lifestyleScore": ("/physicalHealth/lifestyleScore", {"records": lifestyle_records_payload}),
    }
    result = {}
    debug_snapshots = {}
    for key, (path, payload) in payloads.items():
        records = payload.get("records") or []
        response = call_algorithm(path, payload, context=context) if records else {}
        localized_response = localize_payload_levels(response)
        result[key] = localized_response
        if records:
            debug_snapshots[key] = {
                "endpoint": f"/api{path}",
                "requestBody": payload,
                "responseBody": localized_response,
                "recordCount": len(records),
                "algoVersion": "current",
                "context": context,
            }
    result["_debugAlgorithmSnapshots"] = debug_snapshots
    return result


def score_from_result(result: dict, *keys: str) -> float | None:
    for key in keys:
        if key in result and result.get(key) is not None:
            return float_value(result.get(key))
    return None


def inverse_risk_score(result: dict) -> float | None:
    value = score_from_result(result, "riskScore")
    return max(0.0, min(100.0, 100.0 - value)) if value is not None else None


def algorithm_activity_score(algo: dict) -> float | None:
    return first_score(
        inverse_risk_score(algo.get("activityRisk") or {}),
        score_from_result(algo.get("lifestyleScore") or {}, "score"),
    )


def stress_good_score(result: dict) -> float | None:
    stress_value = score_from_result(result, "avgStressLevel", "stressRatio")
    return max(0.0, min(100.0, 100.0 - stress_value)) if stress_value is not None else None


def first_score(*values):
    for value in values:
        if value is not None:
            return value
    return None


def get_json(url: str, timeout: int = 20) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"微信接口请求失败: HTTP {exc.code} {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"微信接口连接失败: {exc.reason}") from exc
    return json.loads(body) if body else {}


def require_wechat_config() -> tuple[str, str]:
    if not settings.wx_miniapp_appid or not settings.wx_miniapp_secret:
        raise app_auth.AppAuthError("微信小程序 appid/secret 未配置")
    return settings.wx_miniapp_appid, settings.wx_miniapp_secret


def wechat_open_id(login_code: str) -> str:
    appid, secret = require_wechat_config()
    params = urlencode({
        "appid": appid,
        "secret": secret,
        "js_code": login_code,
        "grant_type": "authorization_code",
    })
    data = get_json(f"https://api.weixin.qq.com/sns/jscode2session?{params}")
    if data.get("errcode"):
        raise app_auth.AppAuthError(f"微信登录失败: {data.get('errmsg') or data.get('errcode')}")
    open_id = str(data.get("openid") or "")
    if not open_id:
        raise app_auth.AppAuthError("微信登录未返回 openid")
    return open_id


def wechat_access_token() -> str:
    appid, secret = require_wechat_config()
    params = urlencode({
        "grant_type": "client_credential",
        "appid": appid,
        "secret": secret,
    })
    data = get_json(f"https://api.weixin.qq.com/cgi-bin/token?{params}")
    if data.get("errcode"):
        raise app_auth.AppAuthError(f"微信 access_token 获取失败: {data.get('errmsg') or data.get('errcode')}")
    token = str(data.get("access_token") or "")
    if not token:
        raise app_auth.AppAuthError("微信未返回 access_token")
    return token


def wechat_mini_program_code(invite_code: str) -> bytes:
    token = wechat_access_token()
    payload = json.dumps({
        "scene": f"i={str(invite_code or '').strip().upper()}",
        "page": "pages/family/family",
        "check_path": False,
        "env_version": "release",
        "width": 430,
    }, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"https://api.weixin.qq.com/wxa/getwxacodeunlimit?access_token={token}",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            content = response.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        raise app_auth.AppAuthError(f"微信小程序码生成失败: {exc}") from exc
    if content.lstrip().startswith(b"{"):
        data = json.loads(content.decode("utf-8", errors="replace"))
        raise app_auth.AppAuthError(
            f"微信小程序码生成失败: {data.get('errmsg') or data.get('errcode') or '未知错误'}"
        )
    return content


def wechat_phone_number(phone_code: str) -> str:
    token = wechat_access_token()
    data = post_json(
        f"https://api.weixin.qq.com/wxa/business/getuserphonenumber?access_token={token}",
        {"code": phone_code},
    )
    if data.get("errcode"):
        raise app_auth.AppAuthError(f"微信手机号获取失败: {data.get('errmsg') or data.get('errcode')}")
    phone_info = data.get("phone_info") or {}
    phone = str(phone_info.get("phoneNumber") or phone_info.get("purePhoneNumber") or "")
    if not phone:
        raise app_auth.AppAuthError("微信未返回手机号")
    return phone


def tencent_sms_configured() -> bool:
    return all(
        [
            str(settings.tencent_sms_secret_id or "").strip(),
            str(settings.tencent_sms_secret_key or "").strip(),
            str(settings.tencent_sms_sdk_app_id or "").strip(),
            str(settings.sms_sign_name or "").strip(),
            str(settings.sms_template_code or "").strip(),
        ]
    )


def tencent_sms_missing_config_fields() -> list[str]:
    checks = {
        "TENCENT_SMS_SECRET_ID": settings.tencent_sms_secret_id,
        "TENCENT_SMS_SECRET_KEY": settings.tencent_sms_secret_key,
        "TENCENT_SMS_SDK_APP_ID": settings.tencent_sms_sdk_app_id,
        "SMS_SIGN_NAME": settings.sms_sign_name,
        "SMS_TEMPLATE_CODE": settings.sms_template_code,
    }
    return [name for name, value in checks.items() if not str(value or "").strip()]


def sms_gateway_configured() -> bool:
    return tencent_sms_configured() or bool(str(settings.sms_api_url or "").strip())


def sms_send_succeeded(data: dict) -> bool:
    if data.get("success") is True:
        return True
    code = str(data.get("code") or data.get("Code") or data.get("status") or data.get("Status") or "").strip().lower()
    if code in {"0", "ok", "success", "200"}:
        return True
    message = str(data.get("msg") or data.get("message") or data.get("Message") or "").strip().lower()
    return message in {"ok", "success", "操作成功", "发送成功"}


def normalize_tencent_sms_phone(phone: str) -> str:
    raw = str(phone or "").strip()
    if raw.startswith("+"):
        return raw
    digits = re.sub(r"\D+", "", raw)
    if digits.startswith("00"):
        return f"+{digits[2:]}"
    if digits.startswith("86") and len(digits) == 13:
        return f"+{digits}"
    nation_code = str(settings.tencent_sms_nation_code or "+86").strip() or "+86"
    if not nation_code.startswith("+"):
        nation_code = f"+{nation_code}"
    return f"{nation_code}{digits}"


def tencent_hmac_sha256(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def tencent_sms_send_succeeded(data: dict) -> bool:
    response = data.get("Response") if isinstance(data, dict) else None
    if not isinstance(response, dict):
        return False
    if response.get("Error"):
        return False
    statuses = response.get("SendStatusSet") or []
    if not statuses:
        return False
    return all(str(item.get("Code") or "").strip().lower() == "ok" for item in statuses if isinstance(item, dict))


def tencent_sms_error_message(data: dict) -> str:
    response = data.get("Response") if isinstance(data, dict) else None
    if isinstance(response, dict):
        error_data = response.get("Error")
        if isinstance(error_data, dict):
            return str(error_data.get("Message") or error_data.get("Code") or "腾讯云短信发送失败")
        statuses = response.get("SendStatusSet") or []
        for item in statuses:
            if not isinstance(item, dict):
                continue
            if str(item.get("Code") or "").strip().lower() != "ok":
                return str(item.get("Message") or item.get("Code") or "腾讯云短信发送失败")
    return "腾讯云短信发送失败"


def build_tencent_sms_template_params(code: str) -> list[str]:
    names = [
        item.strip().lower()
        for item in str(settings.tencent_sms_template_params or "code").split(",")
        if item.strip()
    ]
    if not names:
        names = ["code"]
    values = {
        "code": str(code),
        "expire": str(settings.tencent_sms_code_expire_minutes),
        "expires": str(settings.tencent_sms_code_expire_minutes),
        "expire_minute": str(settings.tencent_sms_code_expire_minutes),
        "expire_minutes": str(settings.tencent_sms_code_expire_minutes),
        "minutes": str(settings.tencent_sms_code_expire_minutes),
        "minute": str(settings.tencent_sms_code_expire_minutes),
    }
    return [values.get(name, name) for name in names]


def send_tencent_phone_code_sms(phone: str, code: str) -> dict:
    if not tencent_sms_configured():
        write_sms_log(
            "phone_code_sms_tencent_missing_config",
            phone=phone,
            env=settings.env,
            provider=settings.sms_provider,
            missing=tencent_sms_missing_config_fields(),
        )
        raise app_auth.AppAuthError("腾讯云短信服务未配置")

    host = str(settings.tencent_sms_endpoint or "sms.tencentcloudapi.com").strip()
    url = host if host.startswith("http://") or host.startswith("https://") else f"https://{host}"
    host = host.replace("https://", "").replace("http://", "").strip("/")
    timestamp = int(datetime.now(timezone.utc).timestamp())
    date_text = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")
    service = "sms"
    action = "SendSms"
    version = "2021-01-11"
    region = str(settings.tencent_sms_region or "ap-guangzhou").strip() or "ap-guangzhou"
    payload = {
        "PhoneNumberSet": [normalize_tencent_sms_phone(phone)],
        "SmsSdkAppId": str(settings.tencent_sms_sdk_app_id).strip(),
        "SignName": str(settings.sms_sign_name).strip(),
        "TemplateId": str(settings.sms_template_code).strip(),
        "TemplateParamSet": build_tencent_sms_template_params(code),
    }
    payload_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    hashed_payload = hashlib.sha256(payload_text.encode("utf-8")).hexdigest()
    canonical_headers = f"content-type:application/json; charset=utf-8\nhost:{host}\nx-tc-action:{action.lower()}\n"
    signed_headers = "content-type;host;x-tc-action"
    canonical_request = "\n".join(["POST", "/", "", canonical_headers, signed_headers, hashed_payload])
    credential_scope = f"{date_text}/{service}/tc3_request"
    hashed_canonical_request = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
    string_to_sign = "\n".join(["TC3-HMAC-SHA256", str(timestamp), credential_scope, hashed_canonical_request])
    secret_date = tencent_hmac_sha256(("TC3" + str(settings.tencent_sms_secret_key)).encode("utf-8"), date_text)
    secret_service = tencent_hmac_sha256(secret_date, service)
    secret_signing = tencent_hmac_sha256(secret_service, "tc3_request")
    signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    authorization = (
        "TC3-HMAC-SHA256 "
        f"Credential={str(settings.tencent_sms_secret_id).strip()}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    headers = {
        "Authorization": authorization,
        "Content-Type": "application/json; charset=utf-8",
        "Host": host,
        "X-TC-Action": action,
        "X-TC-Timestamp": str(timestamp),
        "X-TC-Version": version,
        "X-TC-Region": region,
    }
    request = urllib.request.Request(url, data=payload_text.encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=settings.sms_timeout_seconds) as response:
            body = response.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        write_sms_log("phone_code_sms_tencent_http_error", phone=phone, status=exc.code, body=body[:500])
        raise app_auth.AppAuthError(f"腾讯云短信发送失败: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        write_sms_log("phone_code_sms_tencent_url_error", phone=phone, reason=str(exc.reason))
        raise app_auth.AppAuthError("腾讯云短信发送失败，请稍后重试") from exc
    except Exception as exc:
        write_sms_log("phone_code_sms_tencent_error", phone=phone, error=str(exc))
        raise app_auth.AppAuthError("腾讯云短信发送失败，请稍后重试") from exc

    try:
        data = json.loads(body) if body else {}
    except json.JSONDecodeError as exc:
        write_sms_log("phone_code_sms_tencent_bad_json", phone=phone, body=body[:500])
        raise app_auth.AppAuthError("腾讯云短信服务返回异常") from exc

    if not tencent_sms_send_succeeded(data):
        write_sms_log("phone_code_sms_tencent_failed", phone=phone, response=data)
        raise app_auth.AppAuthError(tencent_sms_error_message(data))

    response = data.get("Response") if isinstance(data, dict) else {}
    statuses = response.get("SendStatusSet") if isinstance(response, dict) else []
    write_sms_log("phone_code_sms_tencent_sent", phone=phone, response={"SendStatusSet": statuses})
    return data


def send_phone_code_sms(phone: str, code: str) -> dict:
    provider = str(settings.sms_provider or "").strip().strip('"').strip("'").lower()
    if provider == "tencent":
        return send_tencent_phone_code_sms(phone, code)

    if not sms_gateway_configured():
        if settings.env.lower() == "development":
            write_sms_log("phone_code_sms_mock", phone=phone)
            return {"mock": True}
        write_sms_log("phone_code_sms_missing_config", phone=phone)
        raise app_auth.AppAuthError("短信服务未配置")

    if not provider and tencent_sms_configured():
        return send_tencent_phone_code_sms(phone, code)

    payload = {
        "phone": phone,
        "code": code,
        "templateParam": {"code": code},
    }
    if settings.sms_sign_name:
        payload["signName"] = settings.sms_sign_name
    if settings.sms_template_code:
        payload["templateCode"] = settings.sms_template_code

    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if settings.sms_api_token:
        headers["Authorization"] = f"Bearer {settings.sms_api_token}"

    request = urllib.request.Request(
        settings.sms_api_url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.sms_timeout_seconds) as response:
            body = response.read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="ignore")
        write_sms_log("phone_code_sms_http_error", phone=phone, status=exc.code, body=body[:500])
        raise app_auth.AppAuthError(f"短信发送失败: HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        write_sms_log("phone_code_sms_url_error", phone=phone, reason=str(exc.reason))
        raise app_auth.AppAuthError("短信发送失败，请稍后重试") from exc
    except Exception as exc:
        write_sms_log("phone_code_sms_error", phone=phone, error=str(exc))
        raise app_auth.AppAuthError("短信发送失败，请稍后重试") from exc

    try:
        data = json.loads(body) if body else {}
    except json.JSONDecodeError as exc:
        write_sms_log("phone_code_sms_bad_json", phone=phone, body=body[:500])
        raise app_auth.AppAuthError("短信服务返回异常") from exc

    if not sms_send_succeeded(data):
        write_sms_log("phone_code_sms_failed", phone=phone, response=data)
        message = str(data.get("msg") or data.get("message") or data.get("Message") or "短信发送失败")
        raise app_auth.AppAuthError(message)

    write_sms_log("phone_code_sms_sent", phone=phone, response={k: v for k, v in data.items() if k.lower() not in {"code"}})
    return data


@router.post("/login/getPhoneCode")
async def get_phone_code(request: Request, redis: Redis | None = Depends(get_redis)):
    payload = await request.json()
    phone = str(payload.get("phone") or "").strip()
    if not phone:
        return error("请输入手机号")
    if redis is None:
        return error("验证码服务不可用")
    code = "".join(random.choice("0123456789") for _ in range(6))
    key = f"{app_auth.PHONE_CODE_KEY}{phone}"
    try:
        redis.setex(key, 300, code)
    except Exception as exc:
        write_sms_log("phone_code_redis_error", phone=phone, error=str(exc))
        return error(f"验证码服务异常: {exc}")
    try:
        sms_result = send_phone_code_sms(phone, code)
    except app_auth.AppAuthError as exc:
        try:
            redis.delete(key)
        except Exception:
            pass
        return error(str(exc))
    data = success("sent")
    if settings.env.lower() == "development":
        data["debugCode"] = code
    if sms_result.get("mock"):
        data["smsMode"] = "mock"
    return data


@router.post("/login/phoneLogin")
async def phone_login(request: Request, db: Session = Depends(get_db), redis: Redis | None = Depends(get_redis)):
    payload = await request.json()
    try:
        open_id_code = str(payload.get("openIdCode") or payload.get("openidCode") or "").strip()
        open_id = wechat_open_id(open_id_code) if open_id_code else ""
        token = app_auth.login_by_phone(
            db,
            redis,
            str(payload.get("phone") or ""),
            str(payload.get("code") or ""),
            open_id,
            request_ip(request),
        )
        return success({"token": token}, "鐧诲綍鎴愬姛")
    except app_auth.AppAuthError as exc:
        return app_auth.auth_error_response(exc)
    except RuntimeError as exc:
        return error(str(exc))


@router.post("/login/wxLogin")
def wx_login(openIdCode: str, request: Request, db: Session = Depends(get_db), redis: Redis | None = Depends(get_redis)):
    try:
        open_id = wechat_open_id(str(openIdCode or "").strip())
        token = app_auth.login_by_open_id(db, redis, open_id, request_ip(request))
        return success({"token": token}, "鐧诲綍鎴愬姛")
    except app_auth.AppAuthError as exc:
        return app_auth.auth_error_response(exc)
    except RuntimeError as exc:
        return error(str(exc))


@router.post("/login/wechatLogin")
async def wechat_login(request: Request, db: Session = Depends(get_db), redis: Redis | None = Depends(get_redis)):
    payload = await request.json()
    open_id_code = str(payload.get("openidCode") or payload.get("openIdCode") or "")
    phone_code = str(payload.get("phoneCode") or "")
    try:
        ticket = str(payload.get("switchTicket") or "")
        if ticket:
            if redis is None or payload.get("confirmSwitch") is not True:
                raise app_auth.AppAuthError("请重新授权并确认账号切换")
            cached = redis.eval("local v=redis.call('GET',KEYS[1]); if v then redis.call('DEL',KEYS[1]); end; return v", 1, "qkeer:wechat-switch:" + ticket)
            if not cached:
                raise app_auth.AppAuthError("账号切换确认已过期，请重新授权")
            verified = json.loads(cached)
            open_id, phone = verified["openId"], verified["phone"]
            current = app_auth.user_by_open_id(db, open_id) or {}
            target = app_auth.user_by_phone(db, phone) or {}
            if (current.get("id") != verified["oldUserId"] or target.get("id") != verified["targetUserId"]
                    or current.get("phone") != verified["oldPhone"]):
                raise app_auth.AppAuthError("账号关联已变化，请重新授权确认")
        else:
            open_id = wechat_open_id(open_id_code)
            phone = wechat_phone_number(phone_code)
            current = app_auth.user_by_open_id(db, open_id) or {}
            app_auth.ensure_account_active(current)
            app_auth.ensure_account_active(app_auth.user_by_phone(db,phone))
            if current and not app_auth.is_shadow_phone(current.get("phone")) and str(current.get("phone")) != phone:
                if redis is None:
                    raise app_auth.AppAuthError("账号切换服务暂不可用，请稍后重试")
                target = app_auth.user_by_phone(db, phone) or {}
                ticket = app_auth.uuid4().hex
                redis.setex("qkeer:wechat-switch:" + ticket, 180, json.dumps({
                    "openId": open_id, "phone": phone, "oldUserId": current.get("id"),
                    "oldPhone": current.get("phone"), "targetUserId": target.get("id")
                }))
                return success({"requiresConfirmation": True, "switchTicket": ticket,
                                "oldPhone": str(current.get("phone"))[:3] + "****" + str(current.get("phone"))[-4:],
                                "newPhone": phone[:3] + "****" + phone[-4:]})
        token = app_auth.login_by_wechat_identity(db, redis, open_id, phone, request_ip(request))
        return success({"token": token}, "鐧诲綍鎴愬姛")
    except app_auth.AppAuthError as exc:
        return app_auth.auth_error_response(exc)
    except RuntimeError as exc:
        return error(str(exc))


DEFAULT_PRIVACY_POLICY = """
<h2>QKeer智能指环隐私政策</h2>
<p>我们重视您的隐私和个人信息保护。本政策说明 QKeer智能指环小程序如何收集、使用、保存和保护您的信息。</p>
<h3>一、信息收集</h3>
<p>为向您提供账号登录、设备连接、健康数据展示和数据同步服务，我们可能收集您的微信授权信息、手机号、设备信息、蓝牙连接信息，以及由智能指环采集并同步的心率、血氧、体温、活动、睡眠等健康相关数据。</p>
<h3>二、信息使用</h3>
<p>上述信息仅用于完成身份识别、设备绑定、数据同步、健康趋势展示、算法评分和服务安全保障。未经您的授权，我们不会将您的个人信息用于与本服务无关的用途。</p>
<h3>三、信息存储与保护</h3>
<p>我们会采取合理的安全措施保护您的个人信息，防止信息丢失、被不当使用、未经授权访问或披露。</p>
<h3>四、用户权利</h3>
<p>您可以在小程序内查看、修改相关个人资料，也可以通过解绑设备、退出登录等方式管理您的授权。</p>
<h3>五、联系我们</h3>
<p>如您对本隐私政策或个人信息保护有疑问，可通过小程序内客服或运营方公布的联系方式与我们联系。</p>
"""

DEFAULT_USER_AGREEMENT = """
<h2>QKeer智能指环用户协议</h2>
<p>欢迎使用 QKeer智能指环小程序。请您在使用本服务前仔细阅读并理解本协议。</p>
<h3>一、服务内容</h3>
<p>本小程序为用户提供智能指环设备连接、健康数据同步、健康指标展示、趋势分析和相关辅助功能。</p>
<h3>二、账号与使用规范</h3>
<p>您应保证提交的信息真实、准确，并妥善保管账号及设备。您不得利用本服务从事违法违规或损害他人合法权益的行为。</p>
<h3>三、健康数据说明</h3>
<p>本服务展示的健康数据和评分仅用于日常健康管理参考，不作为医学诊断、治疗或用药依据。如您身体不适，请及时咨询专业医疗机构。</p>
<h3>四、设备与网络</h3>
<p>部分功能依赖蓝牙、网络连接和智能指环设备状态。因设备未连接、网络异常、系统权限限制等原因，可能导致部分功能暂时不可用。</p>
<h3>五、协议变更</h3>
<p>我们可能根据服务调整更新本协议。更新后继续使用本服务，即视为您已理解并接受更新内容。</p>
"""


def configuration_content(db: Session, key_name: str, default_value: str) -> dict:
    row = db.execute(text("select * from sys_configuration where key_name=:key_name limit 1"), {"key_name": key_name}).first()
    if row:
        data = camelize_dict(dict(row._mapping))
        if str(data.get("value") or "").strip():
            return data
        data["value"] = default_value
        return data
    return {"keyName": key_name, "value": default_value}


@router.get("/login/privacyPolicy")
def privacy_policy(db: Session = Depends(get_db)):
    return success(configuration_content(db, "APP_SYSTEM_PRIVACY", DEFAULT_PRIVACY_POLICY))


@router.get("/login/userAgreement")
def user_agreement(db: Session = Depends(get_db)):
    return success(configuration_content(db, "APP_SYSTEM_USER", DEFAULT_USER_AGREEMENT))


@router.post('/user/cancelAccount')
def cancel_current_account(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(app_auth.cancel_account(db,int(user['id'])),'账号已注销')


@router.get("/user/getInfo")
def user_info(user: dict = Depends(app_user)):
    public_user = dict(user)
    if app_auth.is_shadow_phone(public_user.get("phone")):
        public_user["phone"] = ""
    return success(public_user)


@router.put("/user/update")
async def user_update(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    app_auth.update_current_user(db, int(user["id"]), await request.json())
    return success(True)


@router.post("/aiLab/apply")
async def ai_lab_apply(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    try:
        status = ai_lab.apply(db, int(user["id"]), payload.get("inviteCode"))
        message = "Application submitted" if status["status"] == 0 else "AI lab enabled"
        return success(status, msg=message)
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.get("/aiLab/status")
def ai_lab_status(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(ai_lab.get_status(db, int(user["id"])))


@router.get("/user/goal/getInfo")
def user_goal_info(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    row = db.execute(text("select * from user_goal where user_id=:user_id limit 1"), {"user_id": user["id"]}).first()
    if row is None:
        app_auth.init_user_defaults(db, int(user["id"]))
        db.commit()
        row = db.execute(text("select * from user_goal where user_id=:user_id limit 1"), {"user_id": user["id"]}).first()
    if not row:
        return success(None)
    row_data = dict(row._mapping)
    normalized_calorie = normalize_calorie_goal(row_data.get("calorie"))
    if row_data.get("calorie") != normalized_calorie:
        db.execute(
            text("update user_goal set calorie=:calorie where user_id=:user_id"),
            {"calorie": normalized_calorie, "user_id": user["id"]},
        )
        db.commit()
        row_data["calorie"] = normalized_calorie
    result = camelize_dict(row_data)
    return success(result)


@router.put("/user/goal/update")
async def user_goal_update(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    table = get_table("user_goal")
    values = clean_payload(table, payload)
    if "calorie" in values:
        try:
            calorie = int(values["calorie"])
        except (TypeError, ValueError):
            return error("热量目标必须为整数千卡")
        if calorie < MIN_CALORIE_GOAL_KCAL or calorie > MAX_CALORIE_GOAL_KCAL:
            return error(f"热量目标需设置在 {MIN_CALORIE_GOAL_KCAL}-{MAX_CALORIE_GOAL_KCAL} 千卡之间")
        values["calorie"] = calorie
    values["user_id"] = user["id"]
    existing = db.execute(text("select id from user_goal where user_id=:user_id"), {"user_id": user["id"]}).scalar()
    if existing:
        db.execute(table.update().where(table.c.id == existing).values(**values))
    else:
        db.execute(table.insert().values(**values))
    db.commit()
    return success(True)


@router.get("/user/cardConfig/getCardConfig")
def user_card_config(cardGroup: str | None = None, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    sql = "select * from user_card_config where user_id=:user_id"
    params = {"user_id": user["id"]}
    if cardGroup:
        sql += " and card_group=:card_group"
        params["card_group"] = cardGroup
    sql += " order by card_order"
    return success([camelize_dict(dict(row._mapping)) for row in db.execute(text(sql), params).all()])


@router.put("/user/cardConfig/updateCardConfig")
async def user_card_config_update(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    table = get_table("user_card_config")
    values = clean_payload(table, payload)
    values["user_id"] = user["id"]
    row_id = values.get("id")
    if row_id:
        db.execute(table.update().where(table.c.id == row_id).where(table.c.user_id == user["id"]).values(**values))
    else:
        db.execute(table.insert().values(**values))
    db.commit()
    return success(True)


@router.get("/device/model/list")
def device_model_list(request: Request, db: Session = Depends(get_db)):
    rows, _ = list_rows(db, "device_model", dict(request.query_params), 1, 500, {"modelKey", "modelName"})
    return success(rows)


@router.get("/fqaGuid/list")
def fqa_guid_list(request: Request, db: Session = Depends(get_db)):
    rows, _ = list_rows(db, "fqa_guid", dict(request.query_params), 1, 500, {"title", "content"})
    return success(rows)


@router.get("/fqaGuid/getInfo")
def fqa_guid_detail(id: str, db: Session = Depends(get_db)):
    return success(get_row(db, "fqa_guid", id))


@router.get("/device/info")
def device_info(mac: str, db: Session = Depends(get_db)):
    row = db.execute(
        text(
            """
            select d.*, m.model_key, m.model_name, m.device_version
            from device d left join device_model m on m.id = d.model_id
            where d.mac=:mac and d.del_flag=0 limit 1
            """
        ),
        {"mac": mac},
    ).first()
    return success(camelize_dict(dict(row._mapping)) if row else None)


@router.post("/device/batteryLog")
async def device_battery_log_report(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    user_id = int(user["id"])
    device_mac = str(payload.get("deviceMac") or payload.get("device_mac") or payload.get("mac") or "").strip()
    device_mac_norm = normalize_device_mac_norm(device_mac)
    real_battery = normalize_real_battery_value(
        payload.get("realBattery")
        if payload.get("realBattery") not in (None, "")
        else payload.get("real_battery")
        if payload.get("real_battery") not in (None, "")
        else payload.get("battery")
    )
    display_battery = normalize_real_battery_value(
        payload.get("displayBattery")
        if payload.get("displayBattery") not in (None, "")
        else payload.get("display_battery")
    )
    if not device_mac_norm:
        return error("缺少设备Mac")
    if real_battery is None:
        return error("电量值无效")

    ensure_device_battery_log_schema(db)
    record_time = parse_device_battery_record_time(payload.get("recordTime") or payload.get("record_time"))
    source = str(payload.get("source") or "")[:64] or None
    db.execute(
        text(
            """
            insert into device_battery_log
              (user_id, device_mac, device_mac_norm, real_battery, display_battery, record_time, source)
            values
              (:user_id, :device_mac, :device_mac_norm, :real_battery, :display_battery, :record_time, :source)
            """
        ),
        {
            "user_id": user_id,
            "device_mac": device_mac,
            "device_mac_norm": device_mac_norm,
            "real_battery": real_battery,
            "display_battery": display_battery,
            "record_time": record_time,
            "source": source,
        },
    )
    # A battery reply is a live device observation, independent from a health
    # history sync. Preserve every observation above and also refresh the
    # bound device's current real battery so operations can monitor L19/RW
    # consumption without waiting for a separate device-data upload.
    device_update = db.execute(
        text(
            """
            update device
            set battery=:real_battery,
                update_time=now()
            where user_id=:user_id
              and del_flag=0
              and lower(replace(replace(replace(replace(coalesce(mac,''), ':', ''), '-', ''), '"', ''), '''', ''))=:device_mac_norm
            """
        ),
        {
            "user_id": user_id,
            "device_mac_norm": device_mac_norm,
            "real_battery": real_battery,
        },
    )
    db.commit()
    return success(
        {
            "saved": True,
            "currentDeviceUpdated": bool(device_update.rowcount),
            "realBattery": real_battery,
            "displayBattery": display_battery,
            "recordTime": record_time.isoformat(sep=" "),
        }
    )


@router.post("/device/version/report")
async def device_version_report(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    user_id = int(user["id"])
    firmware_version = normalize_device_version_value(
        payload.get("firmwareVersion") or payload.get("firmware_version") or payload.get("hardwareVersion")
    )
    software_version = normalize_device_version_value(
        payload.get("softwareVersion") or payload.get("software_version") or payload.get("uiVersion")
    )
    if not firmware_version and not software_version:
        return error("缺少有效版本信息")

    ensure_device_version_schema(db)
    row = select_current_bound_device(db, user_id)
    if not row:
        return error("当前用户未绑定设备")
    current = dict(row._mapping)
    reported_mac_norm = normalize_device_mac_norm(
        payload.get("deviceMac") or payload.get("device_mac") or payload.get("mac")
    )
    current_mac_norm = normalize_device_mac_norm(current.get("mac"))
    if reported_mac_norm and current_mac_norm and reported_mac_norm != current_mac_norm:
        return error("版本信息与当前绑定设备不一致")

    assignments = []
    params = {"id": current["id"]}
    current_firmware_version = normalize_device_version_value(current.get("firmware_version"))
    current_software_version = normalize_device_version_value(current.get("software_version"))
    if firmware_version and not current_firmware_version:
        assignments.append("firmware_version=:firmware_version")
        params["firmware_version"] = firmware_version
    if software_version and not current_software_version:
        assignments.append("software_version=:software_version")
        params["software_version"] = software_version
    if assignments:
        db.execute(
            text(f"update device set {', '.join(assignments)} where id=:id and user_id=:user_id and del_flag=0"),
            {**params, "user_id": user_id},
        )
        db.commit()
    return success(
        {
            "saved": bool(assignments),
            "mac": current.get("mac"),
            "firmwareVersion": current_firmware_version or firmware_version,
            "softwareVersion": current_software_version or software_version,
        }
    )


@router.get("/device/scanQRCode")
def scan_qrcode(sn: str, db: Session = Depends(get_db)):
    row = db.execute(text("select device_name, mac from device where sn=:sn and del_flag=0 limit 1"), {"sn": sn}).first()
    if not row:
        return success(None)
    return success({"name": row._mapping["device_name"], "mac": row._mapping["mac"]})


def redis_get_text(redis: Redis | None, key: str) -> str | None:
    if redis is None:
        return None
    try:
        value = redis.get(key)
    except Exception:
        return None
    return value.decode() if isinstance(value, bytes) else value


def redis_set_text(redis: Redis | None, key: str, value: str | None) -> None:
    if redis is None or value in (None, ""):
        return
    try:
        redis.set(key, value)
    except Exception:
        return


def redis_delete_key(redis: Redis | None, key: str) -> None:
    if redis is None:
        return
    try:
        redis.delete(key)
    except Exception:
        return


def normalize_device_mac_norm(value: str | None) -> str:
    return re.sub(r"[^0-9a-fA-F]", "", str(value or "")).lower()


def parse_positive_int(value) -> int | None:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


DEVICE_MAC_NORM_SQL = "lower(replace(replace(coalesce(mac,''), ':', ''), '-', ''))"
FAMILY_DEVICE_MAC_NORM_SQL = "lower(replace(replace(coalesce(device_mac,''), ':', ''), '-', ''))"
DEVICE_BIND_LOG_TABLE_AVAILABLE: bool | None = None
DEVICE_BATTERY_LOG_SCHEMA_READY = False
DEVICE_VERSION_SCHEMA_READY = False


def ensure_device_version_schema(db: Session) -> None:
    """Keep BLE version metadata on the bound device instead of reading it every session."""
    global DEVICE_VERSION_SCHEMA_READY
    if DEVICE_VERSION_SCHEMA_READY:
        return
    software_version_column_exists = db.execute(
        text(
            """
            select count(*)
            from information_schema.columns
            where table_schema=database()
              and table_name='device'
              and column_name='software_version'
            """
        )
    ).scalar()
    if not software_version_column_exists:
        db.execute(text("alter table device add column software_version varchar(128) null after firmware_version"))
    db.commit()
    DEVICE_VERSION_SCHEMA_READY = True


def normalize_device_version_value(value) -> str | None:
    text_value = str(value or "").strip()
    if not text_value or text_value in {"-", "--"}:
        return None
    return text_value[:128]


def is_truthy_payload_value(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on"}


def ensure_device_battery_log_schema(db: Session) -> None:
    global DEVICE_BATTERY_LOG_SCHEMA_READY
    if DEVICE_BATTERY_LOG_SCHEMA_READY:
        return
    db.execute(
        text(
            """
            create table if not exists device_battery_log (
              id bigint primary key auto_increment,
              user_id bigint not null,
              device_mac varchar(64) not null,
              device_mac_norm varchar(32) not null,
              real_battery int not null,
              display_battery int null,
              record_time datetime not null,
              source varchar(64) null,
              create_time datetime not null default current_timestamp,
              key idx_device_battery_user_time (user_id, record_time),
              key idx_device_battery_mac_time (device_mac_norm, record_time),
              key idx_device_battery_time (record_time)
            ) engine=InnoDB default charset=utf8mb4
            """
        )
    )
    display_battery_column_exists = db.execute(
        text(
            """
            select count(*)
            from information_schema.columns
            where table_schema=database()
              and table_name='device_battery_log'
              and column_name='display_battery'
            """
        )
    ).scalar()
    if not display_battery_column_exists:
        db.execute(text("alter table device_battery_log add column display_battery int null after real_battery"))
    db.commit()
    DEVICE_BATTERY_LOG_SCHEMA_READY = True


def normalize_real_battery_value(value) -> int | None:
    if value in (None, ""):
        return None
    try:
        parsed = float(str(value).replace("%", "").strip())
    except (TypeError, ValueError):
        return None
    if parsed != parsed:
        return None
    return max(0, min(100, int(round(parsed))))


def parse_device_battery_record_time(value) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif value not in (None, ""):
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            parsed = datetime.now(APP_TIMEZONE)
    else:
        parsed = datetime.now(APP_TIMEZONE)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(APP_TIMEZONE).replace(tzinfo=None)
    return parsed.replace(tzinfo=None)


def binding_conflict(message: str, reason_code: str, extra: dict | None = None) -> dict:
    data = {"reasonCode": reason_code}
    if extra:
        data.update(extra)
    return error(message, code=409, data=data)


DEVICE_DISPLAY_NAME_FALLBACK = "轻刻智能戒指"
# One-time production cleanup requested for the affected device. The Redis
# marker makes the migration idempotent and keeps other devices untouched.
DEVICE_IDENTITY_CACHE_RESET_MAC_NORMS = {"b006022511b0"}
DEVICE_WRAPPING_QUOTE_PAIRS = {
    '"': '"',
    "'": "'",
    "“": "”",
    "‘": "’",
}


def clean_device_text(value) -> str:
    """Trim whitespace and complete wrapping quote pairs from device text."""
    if value is None:
        return ""
    result = str(value).strip()
    while len(result) >= 2 and DEVICE_WRAPPING_QUOTE_PAIRS.get(result[0]) == result[-1]:
        result = result[1:-1].strip()
    return result


def is_ble_only_device_name(value) -> bool:
    return bool(re.fullmatch(r"HR\d+", clean_device_text(value), flags=re.IGNORECASE))


def clean_device_response_values(value):
    if isinstance(value, dict):
        return {key: clean_device_response_values(item) for key, item in value.items()}
    if isinstance(value, list):
        return [clean_device_response_values(item) for item in value]
    if isinstance(value, tuple):
        return tuple(clean_device_response_values(item) for item in value)
    return clean_device_text(value) if isinstance(value, str) else value


def select_current_bound_device(db: Session, user_id: int):
    return db.execute(
        text(
            """
            select d.*, m.model_key, m.model_name, m.device_version
            from device d left join device_model m on m.id = d.model_id
            where d.user_id=:user_id and d.del_flag=0 order by d.update_time desc, d.create_time desc, d.id desc limit 1
            """
        ),
        {"user_id": user_id},
    ).first()


def migrate_dirty_device_identity_cache(row, user_id: int, db: Session, redis: Redis | None) -> bool:
    if not row:
        return False
    row_data = dict(row._mapping)
    mac_norm = normalize_device_mac_norm(row_data.get("mac"))
    if mac_norm not in DEVICE_IDENTITY_CACHE_RESET_MAC_NORMS:
        return False
    marker_key = f"{app_auth.DEVICE_IDENTITY_CLEANUP_KEY}{mac_norm}"
    if redis_get_text(redis, marker_key):
        return False

    stored_device_name = clean_device_text(row_data.get("device_name"))
    if is_ble_only_device_name(stored_device_name):
        db.execute(text("update device set device_name=null where id=:id and del_flag=0"), {"id": row_data.get("id")})
        db.commit()
    redis_delete_key(redis, f"{app_auth.DEVICE_NAME_KEY}{user_id}")
    redis_delete_key(redis, f"{app_auth.DEVICE_BLE_NAME_KEY}{user_id}")
    redis_delete_key(redis, f"{app_auth.DEVICE_LINK_SERVICE_KEY}{user_id}")
    redis_set_text(redis, marker_key, datetime.now(APP_TIMEZONE).isoformat(timespec="seconds"))
    return True


def build_bound_device_response(row, user_id: int, redis: Redis | None = None, service_id: str | None = None, device_name: str | None = None, payload: dict | None = None):
    if not row:
        return None
    data = camelize_dict(dict(row._mapping))
    payload = payload or {}
    mac = clean_device_text(data.get("mac") or data.get("deviceMac") or payload.get("mac"))
    resolved_service_id = clean_device_text(
        service_id if service_id is not None else redis_get_text(redis, f"{app_auth.DEVICE_LINK_SERVICE_KEY}{user_id}")
    )
    model_name = clean_device_text(data.get("modelName") or data.get("productName"))
    stored_device_name = clean_device_text(data.get("deviceName") or data.get("name"))
    stored_display_name = "" if is_ble_only_device_name(stored_device_name) else stored_device_name
    requested_device_name = clean_device_text(device_name)
    requested_display_name = "" if is_ble_only_device_name(requested_device_name) else requested_device_name
    display_name = stored_display_name or requested_display_name or model_name or DEVICE_DISPLAY_NAME_FALLBACK
    device_size = data.get("deviceSize") if data.get("deviceSize") is not None else data.get("ringSize")
    firmware_version = clean_device_text(data.get("firmwareVersion") or data.get("firmware_version"))
    hardware_version = clean_device_text(data.get("hardwareVersion") or data.get("hardware_version"))
    software_version = clean_device_text(
        data.get("softwareVersion") or data.get("software_version") or data.get("uiVersion") or data.get("ui_version")
    )
    device_version = clean_device_text(data.get("deviceVersion") or data.get("version") or hardware_version)
    serial_number = clean_device_text(data.get("sn") or data.get("serialNumber") or data.get("serial_number"))
    ble_name = clean_device_text(
        payload.get("bleName")
        or payload.get("ble_name")
        or payload.get("localName")
        or payload.get("local_name")
        or redis_get_text(redis, f"{app_auth.DEVICE_BLE_NAME_KEY}{user_id}")
    )
    data.update(
        {
            "scope": "personal",
            "dataUserId": user_id,
            "ownerUserId": user_id,
            "mac": mac,
            "deviceMac": mac,
            "macNorm": normalize_device_mac_norm(mac),
            "modelName": model_name or None,
            "productName": model_name or None,
            "deviceName": display_name,
            "name": display_name,
            "bleName": ble_name or None,
            "deviceSize": device_size,
            "ringSize": device_size,
            "firmwareVersion": firmware_version or None,
            "hardwareVersion": hardware_version or None,
            "softwareVersion": software_version or None,
            "deviceVersion": device_version or None,
            "version": device_version or None,
            "sn": serial_number or None,
            "serialNumber": serial_number or None,
            "serviceId": resolved_service_id or clean_device_text(data.get("serviceId") or payload.get("serviceId")),
            "protocol": clean_device_text(payload.get("protocol") or data.get("protocol")),
            "bindingVersion": data.get("updateTime") or data.get("createTime") or datetime.now().isoformat(timespec="seconds"),
            "source": "remote",
        }
    )
    for key in ("deviceId", "uniMacId", "cmdCharId", "dataCharId", "dataServiceId", "advertis"):
        if payload.get(key) not in (None, ""):
            data[key] = clean_device_response_values(payload.get(key))
    return clean_device_response_values(data)


def device_bind_log_table_available(db: Session) -> bool:
    global DEVICE_BIND_LOG_TABLE_AVAILABLE
    if DEVICE_BIND_LOG_TABLE_AVAILABLE is not None:
        return DEVICE_BIND_LOG_TABLE_AVAILABLE
    row = db.execute(
        text(
            """
            select 1
            from information_schema.tables
            where table_schema=database() and table_name='device_bind_log'
            limit 1
            """
        )
    ).first()
    DEVICE_BIND_LOG_TABLE_AVAILABLE = bool(row)
    return DEVICE_BIND_LOG_TABLE_AVAILABLE


def write_device_bind_log(db: Session, *, device_id, device_mac: str, old_user_id, new_user_id, operator_user_id: int, action: str, reason: str):
    if not device_bind_log_table_available(db):
        return
    db.execute(
        text(
            """
            insert into device_bind_log(device_id, device_mac, device_sn, old_user_id, new_user_id, operator_user_id, operator_type, action, reason)
            values(:device_id, :device_mac, :device_sn, :old_user_id, :new_user_id, :operator_user_id, 1, :action, :reason)
            """
        ),
        {
            "device_id": device_id,
            "device_mac": device_mac,
            "device_sn": device_mac,
            "old_user_id": old_user_id,
            "new_user_id": new_user_id,
            "operator_user_id": operator_user_id,
            "action": action,
            "reason": reason,
        },
    )


def upload_json_snapshot(value, limit: int = 20000) -> str | None:
    try:
        text_value = json.dumps(value, ensure_ascii=False, default=str)
    except Exception:
        return None
    return text_value[:limit]


def ensure_device_upload_session_schema(db: Session) -> bool:
    try:
        db.execute(
            text(
                """
                create table if not exists device_upload_session (
                  id bigint primary key auto_increment,
                  upload_session_id varchar(96) not null,
                  operator_user_id bigint null,
                  data_user_id bigint null,
                  binding_id bigint null,
                  binding_version varchar(96) null,
                  device_mac varchar(64) null,
                  device_mac_norm varchar(64) null,
                  protocol varchar(32) null,
                  status varchar(32) null,
                  data_status varchar(32) null,
                  raw_local_status varchar(32) null,
                  raw_status varchar(32) null,
                  data_count int null,
                  raw_frame_count int null,
                  can_delete_device_blocks tinyint(1) not null default 0,
                  reason_code varchar(64) null,
                  last_error varchar(512) null,
                  request_snapshot longtext null,
                  response_snapshot longtext null,
                  create_time datetime null,
                  update_time datetime null,
                  unique key uk_upload_session_id (upload_session_id),
                  key idx_upload_session_device (device_mac_norm, update_time),
                  key idx_upload_session_user (data_user_id, update_time)
                ) engine=InnoDB default charset=utf8mb4
                """
            )
        )
        db.commit()
        return True
    except Exception:
        db.rollback()
        return False


def upsert_device_upload_session(db: Session, **values) -> None:
    if not values.get("upload_session_id") or not ensure_device_upload_session_schema(db):
        return
    now = datetime.now()
    payload = {
        "upload_session_id": values.get("upload_session_id"),
        "operator_user_id": values.get("operator_user_id"),
        "data_user_id": values.get("data_user_id"),
        "binding_id": values.get("binding_id"),
        "binding_version": values.get("binding_version"),
        "device_mac": values.get("device_mac"),
        "device_mac_norm": normalize_device_mac_norm(values.get("device_mac_norm") or values.get("device_mac")),
        "protocol": values.get("protocol"),
        "status": values.get("status"),
        "data_status": values.get("data_status"),
        "raw_local_status": values.get("raw_local_status"),
        "raw_status": values.get("raw_status"),
        "data_count": values.get("data_count"),
        "raw_frame_count": values.get("raw_frame_count"),
        "can_delete_device_blocks": 1 if values.get("can_delete_device_blocks") else 0,
        "reason_code": values.get("reason_code"),
        "last_error": values.get("last_error"),
        "request_snapshot": upload_json_snapshot(values.get("request_snapshot")),
        "response_snapshot": upload_json_snapshot(values.get("response_snapshot")),
        "create_time": now,
        "update_time": now,
    }
    try:
        db.execute(
            text(
                """
                insert into device_upload_session (
                  upload_session_id, operator_user_id, data_user_id, binding_id, binding_version,
                  device_mac, device_mac_norm, protocol, status, data_status, raw_local_status, raw_status,
                  data_count, raw_frame_count, can_delete_device_blocks, reason_code, last_error,
                  request_snapshot, response_snapshot, create_time, update_time
                ) values (
                  :upload_session_id, :operator_user_id, :data_user_id, :binding_id, :binding_version,
                  :device_mac, :device_mac_norm, :protocol, :status, :data_status, :raw_local_status, :raw_status,
                  :data_count, :raw_frame_count, :can_delete_device_blocks, :reason_code, :last_error,
                  :request_snapshot, :response_snapshot, :create_time, :update_time
                )
                on duplicate key update
                  operator_user_id=coalesce(values(operator_user_id), operator_user_id),
                  data_user_id=coalesce(values(data_user_id), data_user_id),
                  binding_id=coalesce(values(binding_id), binding_id),
                  binding_version=coalesce(values(binding_version), binding_version),
                  device_mac=coalesce(values(device_mac), device_mac),
                  device_mac_norm=coalesce(values(device_mac_norm), device_mac_norm),
                  protocol=coalesce(values(protocol), protocol),
                  status=coalesce(values(status), status),
                  data_status=coalesce(values(data_status), data_status),
                  raw_local_status=coalesce(values(raw_local_status), raw_local_status),
                  raw_status=coalesce(values(raw_status), raw_status),
                  data_count=coalesce(values(data_count), data_count),
                  raw_frame_count=coalesce(values(raw_frame_count), raw_frame_count),
                  can_delete_device_blocks=values(can_delete_device_blocks),
                  reason_code=coalesce(values(reason_code), reason_code),
                  last_error=coalesce(values(last_error), last_error),
                  request_snapshot=coalesce(values(request_snapshot), request_snapshot),
                  response_snapshot=coalesce(values(response_snapshot), response_snapshot),
                  update_time=values(update_time)
                """
            ),
            payload,
        )
        db.commit()
    except Exception:
        db.rollback()


def ensure_device_upload_batch_receipt_schema(db: Session) -> bool:
    try:
        db.execute(
            text(
                """
                create table if not exists device_upload_batch_receipt (
                  id bigint primary key auto_increment,
                  operator_user_id bigint not null,
                  batch_id varchar(191) not null,
                  request_hash char(64) not null,
                  upload_session_id varchar(96) null,
                  device_mac_norm varchar(64) null,
                  accepted_count int not null default 0,
                  duplicate_count int not null default 0,
                  accepted_through bigint null,
                  has_gap tinyint(1) not null default 0,
                  response_snapshot longtext not null,
                  create_time datetime not null,
                  update_time datetime not null,
                  unique key uk_upload_batch_operator (operator_user_id, batch_id),
                  key idx_upload_batch_device (device_mac_norm, create_time),
                  key idx_upload_batch_session (upload_session_id, create_time)
                ) engine=InnoDB default charset=utf8mb4
                """
            )
        )
        db.commit()
        return True
    except Exception:
        db.rollback()
        return False


def build_device_upload_batch_request_hash(payload: dict) -> str:
    canonical = {
        "deviceMac": normalize_device_mac_norm(payload.get("deviceMac") or payload.get("device_mac")),
        "records": payload.get("dataList") or payload.get("records") or payload.get("data") or payload.get("list") or [],
        "rawFrames": payload.get("rawFrames") or payload.get("raw_frames") or payload.get("frames") or [],
        "protocol": payload.get("protocol"),
        "deviceReadDone": payload.get("deviceReadDone") or payload.get("device_read_done"),
        "historyCompleted": payload.get("historyCompleted") or payload.get("history_completed"),
        "partialUpload": payload.get("partialUpload") or payload.get("partial_upload"),
        "coverageStatus": payload.get("coverageStatus") or payload.get("coverage_status"),
    }
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def get_device_upload_batch_receipt(
    db: Session,
    *,
    operator_user_id: int,
    batch_id: str,
    request_hash: str,
) -> dict | None:
    if not batch_id or not ensure_device_upload_batch_receipt_schema(db):
        return None
    row = db.execute(
        text(
            """
            select request_hash, response_snapshot
            from device_upload_batch_receipt
            where operator_user_id=:operator_user_id and batch_id=:batch_id
            limit 1
            """
        ),
        {"operator_user_id": operator_user_id, "batch_id": batch_id},
    ).mappings().first()
    if not row:
        return None
    if str(row.get("request_hash") or "") != request_hash:
        raise ValueError("batchId 已被不同内容使用，请重新生成批次编号")
    try:
        snapshot = json.loads(str(row.get("response_snapshot") or "{}"))
    except (TypeError, ValueError, json.JSONDecodeError):
        return None
    if not isinstance(snapshot, dict):
        return None
    return snapshot


def save_device_upload_batch_receipt(
    db: Session,
    *,
    operator_user_id: int,
    batch_id: str,
    request_hash: str,
    upload_session_id: str,
    device_mac: str | None,
    response_snapshot: dict,
) -> dict:
    if not batch_id or not ensure_device_upload_batch_receipt_schema(db):
        return response_snapshot
    now = datetime.now()
    payload = {
        "operator_user_id": operator_user_id,
        "batch_id": batch_id,
        "request_hash": request_hash,
        "upload_session_id": upload_session_id,
        "device_mac_norm": normalize_device_mac_norm(device_mac),
        "accepted_count": int(response_snapshot.get("acceptedCount") or 0),
        "duplicate_count": int(response_snapshot.get("duplicateCount") or 0),
        "accepted_through": response_snapshot.get("acceptedThrough"),
        "has_gap": 1 if response_snapshot.get("hasGap") else 0,
        "response_snapshot": json.dumps(response_snapshot, ensure_ascii=False, default=str),
        "create_time": now,
        "update_time": now,
    }
    db.execute(
        text(
            """
            insert ignore into device_upload_batch_receipt (
              operator_user_id, batch_id, request_hash, upload_session_id, device_mac_norm,
              accepted_count, duplicate_count, accepted_through, has_gap, response_snapshot,
              create_time, update_time
            ) values (
              :operator_user_id, :batch_id, :request_hash, :upload_session_id, :device_mac_norm,
              :accepted_count, :duplicate_count, :accepted_through, :has_gap, :response_snapshot,
              :create_time, :update_time
            )
            """
        ),
        payload,
    )
    db.commit()
    saved = get_device_upload_batch_receipt(
        db,
        operator_user_id=operator_user_id,
        batch_id=batch_id,
        request_hash=request_hash,
    )
    return saved or response_snapshot


def ensure_health_upload_exception_schema(db: Session) -> bool:
    try:
        db.execute(
            text(
                """
                create table if not exists health_upload_exception (
                  id bigint primary key auto_increment,
                  upload_session_id varchar(96) null,
                  operator_user_id bigint null,
                  data_user_id bigint null,
                  device_mac varchar(64) null,
                  device_mac_norm varchar(64) null,
                  reason_code varchar(64) null,
                  message varchar(512) null,
                  payload_snapshot longtext null,
                  create_time datetime null,
                  key idx_upload_exception_session (upload_session_id),
                  key idx_upload_exception_device (device_mac_norm, create_time)
                ) engine=InnoDB default charset=utf8mb4
                """
            )
        )
        db.commit()
        return True
    except Exception:
        db.rollback()
        return False


def write_health_upload_exception(db: Session, *, upload_session_id: str | None, operator_user_id: int, data_user_id: int | None, device_mac: str | None, reason_code: str, message: str, payload=None) -> None:
    if not ensure_health_upload_exception_schema(db):
        return
    try:
        db.execute(
            text(
                """
                insert into health_upload_exception(
                  upload_session_id, operator_user_id, data_user_id, device_mac, device_mac_norm,
                  reason_code, message, payload_snapshot, create_time
                ) values (
                  :upload_session_id, :operator_user_id, :data_user_id, :device_mac, :device_mac_norm,
                  :reason_code, :message, :payload_snapshot, :create_time
                )
                """
            ),
            {
                "upload_session_id": upload_session_id,
                "operator_user_id": operator_user_id,
                "data_user_id": data_user_id,
                "device_mac": device_mac,
                "device_mac_norm": normalize_device_mac_norm(device_mac),
                "reason_code": reason_code,
                "message": message[:512],
                "payload_snapshot": upload_json_snapshot(payload),
                "create_time": datetime.now(),
            },
        )
        db.commit()
    except Exception:
        db.rollback()


def resolve_upload_family_user_id(db: Session, operator_user_id: int, device_mac_norm: str) -> int | None:
    if not device_mac_norm:
        return None
    row = db.execute(
        text(
            f"""
            select data_user_id
            from family_member_device
            where owner_user_id=:owner_user_id
              and {FAMILY_DEVICE_MAC_NORM_SQL}=:device_mac_norm
              and del_flag=0 and status='active'
            order by update_time desc limit 1
            """
        ),
        {"owner_user_id": operator_user_id, "device_mac_norm": device_mac_norm},
    ).first()
    return int(row._mapping["data_user_id"]) if row else None


def resolve_active_upload_binding(db: Session, operator_user_id: int, device_mac: str | None) -> dict:
    input_mac_norm = normalize_device_mac_norm(device_mac)
    row = None
    if input_mac_norm:
        row = db.execute(
            text(
                f"""
                select id, user_id, mac, update_time, create_time
                from device
                where {DEVICE_MAC_NORM_SQL}=:device_mac_norm and del_flag=0
                order by update_time desc, create_time desc, id desc limit 1
                """
            ),
            {"device_mac_norm": input_mac_norm},
        ).first()
    elif operator_user_id:
        row = select_current_bound_device(db, operator_user_id)
    if not row:
        return {"ok": False, "reasonCode": "NO_ACTIVE_BINDING", "message": "当前没有有效绑定设备", "deviceMacNorm": input_mac_norm}
    data = dict(row._mapping)
    active_mac = data.get("mac") or device_mac
    active_mac_norm = normalize_device_mac_norm(active_mac)
    active_user_id = int(data.get("user_id") or 0)
    if active_user_id <= 0:
        return {"ok": False, "reasonCode": "NO_ACTIVE_BINDING", "message": "设备没有绑定用户", "deviceMac": active_mac, "deviceMacNorm": active_mac_norm}
    family_user_id = resolve_upload_family_user_id(db, operator_user_id, active_mac_norm)
    allowed_data_user_id = family_user_id or operator_user_id
    if active_user_id != operator_user_id and active_user_id != allowed_data_user_id:
        return {
            "ok": False,
            "reasonCode": "BOUND_TO_OTHER_USER",
            "message": "设备已绑定到其他用户",
            "deviceMac": active_mac,
            "deviceMacNorm": active_mac_norm,
            "dataUserId": active_user_id,
        }
    return {
        "ok": True,
        "bindingId": data.get("id"),
        "bindingVersion": data.get("update_time") or data.get("create_time"),
        "dataUserId": active_user_id,
        "deviceMac": active_mac,
        "deviceMacNorm": active_mac_norm,
        "protocol": data.get("protocol"),
    }


@router.get("/device/bindInfo")
def bind_info(user: dict = Depends(app_user), db: Session = Depends(get_db), redis: Redis | None = Depends(get_redis)):
    user_id = int(user["id"])
    row = select_current_bound_device(db, user_id)
    if not row:
        return success(None, "not bound")
    migrate_dirty_device_identity_cache(row, user_id, db, redis)
    service_id = redis_get_text(redis, f"{app_auth.DEVICE_LINK_SERVICE_KEY}{user['id']}")
    return success(build_bound_device_response(row, user_id, redis, service_id))


@router.get("/device/current")
def current_device(user: dict = Depends(app_user), db: Session = Depends(get_db), redis: Redis | None = Depends(get_redis)):
    return bind_info(user, db, redis)


@router.get("/device/bindStatus")
def device_bind_status(mac: str = "", user: dict = Depends(app_user), db: Session = Depends(get_db)):
    """只读查询设备归属，供客户端在建立蓝牙连接前提示"已被其他账号绑定"。

    只返回布尔状态，不返回归属人信息。判断逻辑与 bind_device_authoritatively
    的冲突检查保持一致（个人绑定 + 家庭绑定），避免提示结果与实际绑定结果不一致。
    """
    mac_norm = normalize_device_mac_norm(clean_device_text(mac))
    if len(mac_norm) < 6:
        return error("设备 MAC 不合法", code=400)
    current_user_id = int(user["id"])
    device_row = db.execute(
        text(
            f"""
            select id, user_id from device
            where {DEVICE_MAC_NORM_SQL}=:mac_norm and del_flag=0
            order by id desc limit 1
            """
        ),
        {"mac_norm": mac_norm},
    ).first()
    owner_user_id = parse_positive_int(device_row._mapping.get("user_id")) if device_row else None
    bound_to_current_user = bool(owner_user_id and owner_user_id == current_user_id)
    bound_by_other = bool(owner_user_id and owner_user_id != current_user_id)
    if not bound_by_other:
        family_binding = db.execute(
            text(
                f"""
                select data_user_id
                from family_member_device
                where {FAMILY_DEVICE_MAC_NORM_SQL}=:mac_norm and del_flag=0 and status='active'
                order by update_time desc limit 1
                """
            ),
            {"mac_norm": mac_norm},
        ).first()
        if family_binding:
            family_data_user_id = parse_positive_int(family_binding._mapping.get("data_user_id"))
            bound_by_other = bool(family_data_user_id and family_data_user_id != current_user_id)
    return success({
        "mac": clean_device_text(mac),
        "boundByOther": bound_by_other,
        "boundToCurrentUser": bound_to_current_user,
    })


def bind_device_authoritatively(payload: dict, user: dict, db: Session, redis: Redis | None):
    mac = clean_device_text(payload.get("mac") or payload.get("deviceMac"))
    mac_norm = normalize_device_mac_norm(mac)
    if not mac:
        return error("设备 MAC 不能为空")
    if len(mac_norm) < 6:
        return binding_conflict("设备 MAC 不合法", "INVALID_DEVICE_MAC")
    current_user_id = int(user["id"])
    service_id = clean_device_text(payload.get("serviceId") or payload.get("service_id"))
    ble_name = clean_device_text(
        payload.get("bleName")
        or payload.get("ble_name")
        or payload.get("localName")
        or payload.get("local_name")
        or payload.get("deviceName")
        or payload.get("device_name")
        or payload.get("name")
    )
    replace = is_truthy_payload_value(payload.get("replace"))

    current_device = select_current_bound_device(db, current_user_id)
    current_device_data = dict(current_device._mapping) if current_device else {}
    device_row = db.execute(
        text(
            f"""
            select d.id, d.user_id, d.model_id, d.device_name, m.model_name
            from device d left join device_model m on m.id=d.model_id
            where lower(replace(replace(coalesce(d.mac,''), ':', ''), '-', ''))=:mac_norm and d.del_flag=0
            order by d.id desc limit 1
            """
        ),
        {"mac_norm": mac_norm},
    ).first()
    device_data = dict(device_row._mapping) if device_row else {}
    model_name = clean_device_text(device_data.get("model_name"))
    stored_device_name = clean_device_text(device_data.get("device_name"))
    device_name = ("" if is_ble_only_device_name(stored_device_name) else stored_device_name) or model_name or DEVICE_DISPLAY_NAME_FALLBACK

    current_mac_norm = normalize_device_mac_norm(current_device_data.get("mac"))
    target_device_id = device_data.get("id")
    target_bound_user_id = parse_positive_int(device_data.get("user_id"))

    def ownership_conflict(source_table: str, record_id=None):
        # Do not bypass ownership when the device row and family binding disagree.
        # Record the exact source instead of returning an indistinguishable error.
        write_backend_diagnostic_log(
            "device_binding_conflict", source="BACKEND DEVICE BIND",
            user_id=current_user_id, device_id=mac,
            details={"deviceMac": mac, "operatorUserId": current_user_id,
                     "reasonCode": "DEVICE_BOUND_BY_OTHER", "conflictSource": source_table,
                     "conflictRecordId": record_id},
        )
        return binding_conflict("该设备已被其他用户绑定，请先解除原绑定", "DEVICE_BOUND_BY_OTHER",
                                {"conflictSource": source_table})

    bound_by_other_device = db.execute(
        text(
            f"""
            select id, user_id from device
            where {DEVICE_MAC_NORM_SQL}=:mac_norm
              and del_flag=0
              and user_id is not null
              and cast(user_id as signed) > 0
              and user_id<>:user_id
            order by id desc limit 1
            """
        ),
        {"mac_norm": mac_norm, "user_id": current_user_id},
    ).first()
    if bound_by_other_device:
        return ownership_conflict("device", bound_by_other_device._mapping.get("id"))

    if current_device_data and current_mac_norm and current_mac_norm != mac_norm and not replace:
        return binding_conflict(
            "当前用户已绑定设备，请先解除绑定或确认替换设备",
            "USER_HAS_ACTIVE_DEVICE",
            {"currentMac": current_device_data.get("mac"), "targetMac": mac},
        )

    if device_row:
        if target_bound_user_id and target_bound_user_id != current_user_id:
            return ownership_conflict("device", target_device_id)
    family_binding = db.execute(
        text(
            f"""
            select id, data_user_id
            from family_member_device
            where {FAMILY_DEVICE_MAC_NORM_SQL}=:mac_norm and del_flag=0 and status='active'
            order by update_time desc limit 1
            """
        ),
        {"mac_norm": mac_norm},
    ).first()
    if family_binding:
        family_data_user_id = parse_positive_int(family_binding._mapping.get("data_user_id"))
        if family_data_user_id and family_data_user_id != current_user_id:
            return ownership_conflict("family_member_device", family_binding._mapping.get("id"))

    if current_device_data and current_mac_norm and current_mac_norm != mac_norm and replace:
        release_personal_family_device_binding(db, current_mac_norm, current_user_id)
        db.execute(
            text("update device set user_id=null, update_time=now() where id=:id and user_id=:user_id"),
            {"id": current_device_data.get("id"), "user_id": current_user_id},
        )
        write_device_bind_log(
            db,
            device_id=current_device_data.get("id"),
            device_mac=current_device_data.get("mac") or "",
            old_user_id=current_user_id,
            new_user_id=None,
            operator_user_id=current_user_id,
            action="replace",
            reason="personal_replace_old_device",
        )

    db.execute(
        text(
            f"""
            insert into device(device_name, device_size, sn, mac, del_flag, create_time, update_time)
            select :device_name, 0, :sn, :mac, 0, now(), now()
            where not exists (
              select 1 from device where {DEVICE_MAC_NORM_SQL}=:mac_norm and del_flag=0
            )
            """
        ),
        {"device_name": device_name, "sn": mac, "mac": mac, "mac_norm": mac_norm},
    )
    target_row = db.execute(
        text(
            f"""
            select id, user_id from device
            where {DEVICE_MAC_NORM_SQL}=:mac_norm and del_flag=0
            order by id desc limit 1
            """
        ),
        {"mac_norm": mac_norm},
    ).first()
    if not target_row:
        db.rollback()
        return error("设备绑定失败，请重新搜索后再试")
    target_device_id = target_row._mapping.get("id")
    target_bound_user_id = target_row._mapping.get("user_id")

    result = db.execute(
        text(
            """
            update device
            set user_id=:user_id, device_name=coalesce(nullif(:device_name,''), device_name), update_time=now()
            where id=:id and del_flag=0
            """
        ),
        {"user_id": current_user_id, "device_name": device_name, "id": target_device_id},
    )
    if (result.rowcount or 0) <= 0:
        db.rollback()
        return error("设备绑定失败，请重新搜索后再试")

    bound_row = db.execute(
        text(
            f"""
            select d.*, m.model_key, m.model_name, m.device_version
            from device d left join device_model m on m.id = d.model_id
            where d.id=:id and d.del_flag=0
            """
        ),
        {"id": target_device_id},
    ).first()
    bound_device_id = bound_row._mapping.get("id") if bound_row else target_device_id
    write_device_bind_log(
        db,
        device_id=bound_device_id,
        device_mac=mac,
        old_user_id=target_bound_user_id,
        new_user_id=current_user_id,
        operator_user_id=current_user_id,
        action="bind",
        reason="personal_bind",
    )
    redis_delete_key(redis, f"{app_auth.DEVICE_LINK_SERVICE_KEY}{user['id']}")
    redis_set_text(redis, f"{app_auth.DEVICE_LINK_SERVICE_KEY}{user['id']}", service_id)
    redis_delete_key(redis, f"{app_auth.DEVICE_NAME_KEY}{user['id']}")
    redis_delete_key(redis, f"{app_auth.DEVICE_BLE_NAME_KEY}{user['id']}")
    redis_set_text(redis, f"{app_auth.DEVICE_BLE_NAME_KEY}{user['id']}", ble_name)
    db.commit()
    return success(build_bound_device_response(bound_row, current_user_id, redis, service_id, device_name, {**payload, "bleName": ble_name}))


@router.post("/device/bind")
async def bind_device_post(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db), redis: Redis | None = Depends(get_redis)):
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    try:
        return bind_device_authoritatively(payload or {}, user, db, redis)
    except IntegrityError:
        db.rollback()
        return binding_conflict("该设备或用户已存在有效绑定，请刷新后重试", "BINDING_UNIQUE_CONFLICT")


@router.get("/device/bind")
def bind_device_get(mac: str, serviceId: str = "", deviceName: str = "", user: dict = Depends(app_user), db: Session = Depends(get_db), redis: Redis | None = Depends(get_redis)):
    payload = {"mac": mac, "serviceId": serviceId, "deviceName": deviceName}
    try:
        return bind_device_authoritatively(payload, user, db, redis)
    except IntegrityError:
        db.rollback()
        return binding_conflict("该设备或用户已存在有效绑定，请刷新后重试", "BINDING_UNIQUE_CONFLICT")


def release_personal_family_device_binding(db: Session, mac_norm: str, user_id: int) -> int:
    # A device may be linked from either side of a family relationship.  When the
    # current user unbinds it, release every active family-device link they own or
    # receive data for; otherwise a stale relation can block the next binding.
    result = db.execute(text(f"""
        update family_member_device
        set status='unbound', del_flag=2, update_time=now()
        where {FAMILY_DEVICE_MAC_NORM_SQL}=:mac_norm
          and (data_user_id=:user_id or owner_user_id=:user_id)
          and del_flag=0 and status='active'
    """), {"mac_norm": mac_norm, "user_id": user_id})
    return max(0, int(result.rowcount or 0))


def unbind_device_authoritatively(payload: dict, user: dict, db: Session, redis: Redis | None):
    mac = clean_device_text(payload.get("mac") or payload.get("deviceMac"))
    mac_norm = normalize_device_mac_norm(mac)
    if not mac_norm:
        return error("设备 MAC 不能为空")
    current_user_id = int(user["id"])
    target = db.execute(
        text(
            f"""
            select id, mac, user_id from device
            where {DEVICE_MAC_NORM_SQL}=:mac_norm and user_id=:user_id and del_flag=0
            order by id desc limit 1
            """
        ),
        {"mac_norm": mac_norm, "user_id": current_user_id},
    ).first()
    result = db.execute(
        text(
            f"""
            update device set user_id=null, update_time=now()
            where {DEVICE_MAC_NORM_SQL}=:mac_norm and user_id=:user_id and del_flag=0
            """
        ),
        {"mac_norm": mac_norm, "user_id": current_user_id},
    )
    family_released = release_personal_family_device_binding(db, mac_norm, current_user_id)
    if target or family_released:
        target_data = dict(target._mapping) if target else {}
        write_device_bind_log(
            db,
            device_id=target_data.get("id"),
            device_mac=target_data.get("mac") or mac,
            old_user_id=current_user_id,
            new_user_id=None,
            operator_user_id=current_user_id,
            action="unbind",
            reason=str(payload.get("reason") or "personal_unbind"),
        )
    redis_delete_key(redis, f"{app_auth.DEVICE_LINK_SERVICE_KEY}{user['id']}")
    redis_delete_key(redis, f"{app_auth.DEVICE_NAME_KEY}{user['id']}")
    redis_delete_key(redis, f"{app_auth.DEVICE_BLE_NAME_KEY}{user['id']}")
    db.commit()
    return success((result.rowcount or 0) > 0 or family_released > 0)


@router.post("/device/unbind")
async def unbind_device_post(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db), redis: Redis | None = Depends(get_redis)):
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    return unbind_device_authoritatively(payload or {}, user, db, redis)


@router.get("/device/unbind")
def unbind_device_get(mac: str, user: dict = Depends(app_user), db: Session = Depends(get_db), redis: Redis | None = Depends(get_redis)):
    return unbind_device_authoritatively({"mac": mac}, user, db, redis)


@router.get("/family/member/list")
def family_member_list(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success([family.public_member(member) for member in family.list_members(db, int(user["id"]))])


@router.get("/family/home")
def family_home(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(family.family_home(db, user))


@router.get("/family/care/reminders")
def family_care_reminders(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(family.care_reminders(db, user))


@router.post("/family/care/subscribe")
async def family_care_subscribe(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    return success(family.update_care_subscription(db, int(user["id"]), payload))


@router.get("/family/groups")
def family_groups(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(family.list_family_groups(db, int(user["id"])))


@router.post("/family/groups")
async def family_group_create(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    try:
        return success(family.create_family_group(db, int(user["id"]), payload))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.post("/family/groups/{groupId}/relations")
async def family_group_relation_add(groupId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    try:
        relation_id = int(payload.get("relationId") or 0)
        return success(family.add_family_group_relation(db, int(user["id"]), groupId, relation_id))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.get("/family/assist/list")
def family_assist_list(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(family.list_assist_requests(db, int(user["id"])))


@router.post("/family/assist")
async def family_assist_create(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    try:
        return success(family.submit_assist_request(db, int(user["id"]), payload))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.get("/family/elders")
def family_elders(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(family.list_elder_relations(db, int(user["id"])))


@router.post("/family/elder-profile")
async def family_elder_profile(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    try:
        return success(family.create_elder_profile_with_relation(db, user, payload))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.post("/family/elder-profile/{profileId}/claim")
def family_elder_profile_claim(profileId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        return success(family.claim_elder_profile(db, user, profileId))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.get("/family/users/search")
def family_users_search(phone: str, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        return success(family.search_users(db, phone))
    except ValueError as exc:
        return error(str(exc))


@router.get("/family/invite/list")
def family_invite_list(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(family.list_invites(db, user))


@router.get("/family/invite/capabilities")
def family_invite_capabilities(user: dict = Depends(app_user)):
    from app.services.family_invite_scope import PROTOCOL, KEYS
    return success({"scopeProtocol":PROTOCOL,"permissionKeys":list(KEYS),"dateRange":False})


@router.post("/family/invite")
async def family_invite_create(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    try:
        result = family.create_invite(db, int(user["id"]), payload)
        result["miniProgramCodeUrl"] = (
            f"{str(request.base_url).rstrip('/')}"
            f"/app/family/invite/{result['inviteCode']}/mini-code"
        )
        return success(result)
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.get("/family/invite/{inviteCode}/preview")
def family_invite_preview(inviteCode: str, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        return success(family.get_invite_preview(db, inviteCode, int(user["id"])))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.get("/family/invite/{inviteCode}/mini-code")
def family_invite_mini_code(inviteCode: str, db: Session = Depends(get_db)):
    try:
        family.require_pending_invite(db, inviteCode)
        return Response(
            content=wechat_mini_program_code(inviteCode),
            media_type="image/png",
            headers={"Cache-Control": "no-store"},
        )
    except (ValueError, app_auth.AppAuthError) as exc:
        db.rollback()
        return error(str(exc))


@router.post("/family/invite/{inviteCode}/accept")
def family_invite_accept(inviteCode: str, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        return success(family.handle_invite(db, int(user["id"]), inviteCode, True))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.post("/family/invite/{inviteCode}/reject")
def family_invite_reject(inviteCode: str, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        return success(family.handle_invite(db, int(user["id"]), inviteCode, False))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


def family_member_dashboard_payload(db: Session, member: dict) -> dict:
    """Build a shared dashboard with the same resolved sleep total as the owner home page."""
    dashboard = family.member_dashboard(db, member, health_index_payload)
    if family.has_permission(member, "sleep"):
        data_user_id = int(member["dataUserId"])
        values = effective_sleep_values(db, data_user_id, date.today().isoformat())
        sleep_duration = values["REM"] + values["LIGHT"] + values["DEEP"] + values["NAP"]
        dashboard.setdefault("summary", {})["sleepDuration"] = sleep_duration
    return dashboard


@router.get("/family/elders/{relationId}/health/overview")
def family_relation_health_overview(relationId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.member_for_relation(db, int(user["id"]), relationId)
        return localized_success(family_member_dashboard_payload(db, member))
    except ValueError as exc:
        return error(str(exc))


@router.get("/family/elders/{relationId}/ai/weeklyReport")
def family_relation_ai_weekly_report(relationId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.member_for_relation(db, int(user["id"]), relationId)
        return success(family.weekly_ai_report(db, member))
    except ValueError as exc:
        return error(str(exc))


@router.get("/family/elders/{relationId}/ai/monthlyReport")
def family_relation_ai_monthly_report(relationId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.member_for_relation(db, int(user["id"]), relationId)
        return success(family.monthly_ai_report(db, member))
    except ValueError as exc:
        return error(str(exc))


@router.get("/family/elders/{relationId}/health/heart-rate")
def family_relation_heart_rate(relationId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.member_for_relation(db, int(user["id"]), relationId)
        return family_data_vital_sign(int(member["id"]), request, user, db)
    except ValueError as exc:
        return error(str(exc))


@router.get("/family/elders/{relationId}/health/spo2")
def family_relation_spo2(relationId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.member_for_relation(db, int(user["id"]), relationId)
        return family_data_vital_sign(int(member["id"]), request, user, db)
    except ValueError as exc:
        return error(str(exc))


@router.get("/family/elders/{relationId}/health/temperature")
def family_relation_temperature(relationId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.member_for_relation(db, int(user["id"]), relationId)
        return family_data_vital_sign(int(member["id"]), request, user, db)
    except ValueError as exc:
        return error(str(exc))


@router.get("/family/elders/{relationId}/health/sleep")
def family_relation_sleep(relationId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.member_for_relation(db, int(user["id"]), relationId)
        return family_sleep_overview(int(member["id"]), request, user, db)
    except ValueError as exc:
        return error(str(exc))


@router.get("/family/elders/{relationId}/health/motion")
def family_relation_motion(relationId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.member_for_relation(db, int(user["id"]), relationId)
        return family_motion_overview(int(member["id"]), request, user, db)
    except ValueError as exc:
        return error(str(exc))


@router.post("/family/elders/{relationId}/devices/bind")
async def family_relation_device_bind(relationId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    try:
        member = family.member_for_relation(db, int(user["id"]), relationId)
        payload["memberId"] = member["id"]
        return success(family.bind_device(db, user, payload))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.put("/family/relations/{relationId}")
async def family_relation_update(relationId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    try:
        return success(family.update_relation(db, int(user["id"]), relationId, payload))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.delete("/family/relations/{relationId}")
def family_relation_delete(relationId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        return success(family.delete_relation(db, int(user["id"]), relationId))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.get("/family/guardians")
def family_guardians(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(family.list_guardians(db, int(user["id"])))


@router.post("/family/member/add")
async def family_member_add(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    return success(family.public_member(family.create_member(db, user, payload)))


@router.get("/family/member/detail")
def family_member_detail(memberId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(family.public_member(family.require_member(db, int(user["id"]), memberId)))


@router.post("/family/member/remove")
async def family_member_remove(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    member_id = int(payload.get("memberId") or payload.get("id") or 0)
    return success(family.remove_member(db, int(user["id"]), member_id))


@router.post("/family/share/updatePermissions")
async def family_share_update_permissions(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    member_id = int(payload.get("memberId") or payload.get("id") or 0)
    return success(family.public_member(family.update_permissions(db, int(user["id"]), member_id, payload.get("permissions") or {})))


@router.post("/family/device/bind")
async def family_device_bind(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    try:
        return success(family.public_member(family.bind_device(db, user, payload)))
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


@router.get("/family/health/dashboard")
def family_health_dashboard(memberId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    member = family.require_member(db, int(user["id"]), memberId)
    return localized_success(family_member_dashboard_payload(db, member))


@router.get("/family/health/index")
def family_health_index(memberId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    member = family.require_member(db, int(user["id"]), memberId)
    if str(member.get("status") or "active") != "active":
        return error("该共享关系已暂停或取消")
    payload = health_index_payload(db, int(member["dataUserId"]))
    return localized_success(family.filter_health_payload_by_permissions(payload, member))


@router.get("/family/data/vitalSign")
def family_data_vital_sign(memberId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    member = family.require_member(db, int(user["id"]), memberId)
    family.require_permission(member, "vitalSigns")
    user_id = int(member["dataUserId"])
    return localized_success(build_vital_sign_payload(db, user_id, date_from_request(request)))


@router.get("/family/data/motion/motionOverview")
def family_motion_overview(memberId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    member = family.require_member(db, int(user["id"]), memberId)
    family.require_permission(member, "motion")
    data_user_id = int(member["dataUserId"])
    date_value = date_from_request(request)
    summary = daily_summary(db, data_user_id, date_value) or {}
    targets = user_goal_targets(db, data_user_id)
    return success({
        "step": summary_steps_or_raw(db, data_user_id, date_value, summary),
        "calorie": round(float(summary.get("totalCalorie") or 0)),
        "calorieUnit": CALORIE_UNIT,
        "motionTime": int(summary.get("activeTime") or 0),
        **targets,
    })


@router.get("/family/data/sleep/sleepOverview")
def family_sleep_overview(memberId: int, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    member = family.require_member(db, int(user["id"]), memberId)
    family.require_permission(member, "sleep")
    date_value = date_from_request(request)
    user_id = int(member["dataUserId"])
    records = sleep_records(db, user_id, date_value)
    values, prefer_raw_sleep = resolved_sleep_values(db, user_id, date_value, records)
    start_time, end_time = sleep_values_time_range(db, user_id, date_value, records, prefer_raw_sleep)
    values = clamp_awake_to_sleep_range(values, start_time, end_time)
    awake = values["AWAKE"]
    rem = values["REM"]
    light = values["LIGHT"]
    deep = values["DEEP"]
    nap = values["NAP"]
    total_sleep_time = rem + light + deep + nap
    awake_count = resolved_sleep_awake_count(db, user_id, date_value, records, prefer_raw_sleep)
    trend_end = date.fromisoformat(date_value)
    trend_7d = []
    for offset in range(6, -1, -1):
        trend_date = trend_end - timedelta(days=offset)
        trend_date_value = trend_date.isoformat()
        trend_records = sleep_records(db, user_id, trend_date_value)
        trend_values, _ = resolved_sleep_values(db, user_id, trend_date_value, trend_records)
        trend_7d.append({
            "date": trend_date_value,
            "sleepDuration": (
                trend_values["REM"]
                + trend_values["LIGHT"]
                + trend_values["DEEP"]
                + trend_values["NAP"]
            ),
        })
    return localized_success({
        "sleepDuration": score_info.get("metrics",{}).get("totalSleepMinutes"),
        "sleepQuality": score_info.get("metrics",{}).get("sleepEfficiency"),
        "unknownMinutes": score_info.get("metrics",{}).get("unknownMinutes"),
        "sleepScore": upstream_sleep_page_score(db,user_id,date_value)[0],
        "awakeCount": awake_count,
        "deepSleepDuration": deep,
        "lightSleepDuration": light,
        "remSleepDuration": rem,
        "napSleepDuration": nap,
        "awakeDuration": awake,
        "sleepStartTime": start_time,
        "sleepEndTime": end_time,
        "trend7d": trend_7d,
        "algorithm": {},
    })


@router.get("/family/alert/list")
def family_alert_list(memberId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    member = family.require_member(db, int(user["id"]), memberId)
    family.require_permission(member, "alerts")
    dashboard = family_member_dashboard_payload(db, member)
    return success(dashboard["alerts"])


@router.get("/family/ai/dailySummary")
def family_ai_daily_summary(memberId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    member = family.require_member(db, int(user["id"]), memberId)
    family.require_permission(member, "aiSummary")
    dashboard = family_member_dashboard_payload(db, member)
    return success(dashboard["aiSummary"])


@router.get("/family/ai/weeklyReport")
def family_ai_weekly_report(memberId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.require_member(db, int(user["id"]), memberId)
        return success(family.weekly_ai_report(db, member))
    except ValueError as exc:
        return error(str(exc))


@router.get("/family/ai/monthlyReport")
def family_ai_monthly_report(memberId: int, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        member = family.require_member(db, int(user["id"]), memberId)
        return success(family.monthly_ai_report(db, member))
    except ValueError as exc:
        return error(str(exc))


@router.get("/ota/package/check")
def ota_check(currentVersion: str, deviceModel: str | None = None, db: Session = Depends(get_db)):
    params = {"prefix": (currentVersion or "")[:4] + "%"}
    sql = "select * from ota_package where del_flag=0 and version_code like :prefix"
    if deviceModel:
        # Model keys historically contain inconsistent casing (for example
        # QKeeRingL19/QkeeRingL19). Treat them as the same model.
        sql += " and lower(trim(device_model))=lower(trim(:device_model))"
        params["device_model"] = deviceModel.strip()

    # Do not pick a package by create/update time: imported legacy rows can
    # have timestamps while newly created rows have NULL timestamps. Select
    # the greatest actual firmware version instead.
    rows = db.execute(text(sql), params).all()
    latest = None
    for row in rows:
        data = get_row(db, "ota_package", row._mapping["id"])
        if not data or compare_version(data.get("versionCode"), currentVersion) <= 0:
            continue
        if latest is None or compare_version(data.get("versionCode"), latest.get("versionCode")) > 0:
            latest = data
    if latest:
        return success(latest, "new version available")
    return success(None, "already latest")


@router.put("/ota/package/updateCallback")
def ota_update_callback(packageId: int, mac: str, versionKind: str | None = None, db: Session = Depends(get_db)):
    ota = get_row(db, "ota_package", packageId)
    if ota:
        ensure_device_version_schema(db)
        db.execute(
            text(
                f"""
                update device set software_version=:version
                where {DEVICE_MAC_NORM_SQL}=:mac_norm and del_flag=0
                """
            ),
            {"version": ota.get("versionCode"), "mac_norm": normalize_device_mac_norm(mac)},
        )
        db.commit()
    return success(True)


@router.post("/upload/image")
async def upload_image(file: UploadFile, _: dict = Depends(app_user)):
    suffix = Path(file.filename or "").suffix.lower() or ".png"
    upload_dir = Path("uploads/app")
    upload_dir.mkdir(parents=True, exist_ok=True)
    target = upload_dir / f"{uuid4().hex}{suffix}"
    content = await file.read()
    target.write_bytes(content)
    url = f"/app/files/{target.name}"
    data = success()
    data.update({"url": url, "fileName": url, "newFileName": url, "originalFilename": file.filename, "fileSize": len(content)})
    return data


@router.post(
    "/ring-size/recognize",
    description=(
        "Measure a hand photo without retaining the source image on this server. "
        f"Recognition release: {ring_size_recognition.RING_SIZE_RECOGNITION_RELEASE}."
    ),
)
async def recognize_ring_size(
    file: UploadFile,
    finger: str = Form(...),
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
):
    """Measure a hand photo without retaining the source image on this server."""
    def save_personal_measurement(result: dict[str, Any]) -> None:
        """Keep the successful numeric result in the owner's history, never the uploaded photo."""
        try:
            record_id = ring_size_records.store_record(
                db,
                user_id=user.get("id"),
                result=result,
                image_file_size=0,
                elapsed_ms=0,
            )
            if record_id:
                result["referenceRecordId"] = record_id
        except Exception as exc:
            db.rollback()
            logger.exception("ring-size personal measurement storage failed: %s", exc)

    try:
        content = await file.read()
        result = ring_size_recognition.recognize(content, file.content_type, file.filename, finger)
        result["recognitionRelease"] = ring_size_recognition.RING_SIZE_RECOGNITION_RELEASE
        save_personal_measurement(result)
        return success(result)
    except ring_size_recognition.RingSizeRecognitionError as exc:
        result = {
            "status": "error",
            "message": str(exc),
            "provider": "dashscope",
            "model": settings.ring_size_vision_model,
            "recognitionRelease": ring_size_recognition.RING_SIZE_RECOGNITION_RELEASE,
            "targetFinger": finger,
        }
        return success(result)
    except Exception as exc:
        logger.exception("ring-size recognition failed: %s", exc)
        result = {
            "status": "error",
            "message": "自动识别服务异常，请稍后重试。",
            "provider": "dashscope",
            "model": settings.ring_size_vision_model,
            "recognitionRelease": ring_size_recognition.RING_SIZE_RECOGNITION_RELEASE,
            "targetFinger": finger,
        }
        return success(result)


@router.post("/ring-size/records/{record_id}/correction")
async def submit_ring_size_correction(
    record_id: int,
    request: Request,
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
):
    """Mark one personal measurement as a user-confirmed reference sample."""
    try:
        payload = await request.json()
        result = ring_size_records.submit_correction(
            db,
            record_id=record_id,
            user_id=user.get("id"),
            corrected_ring_size=payload.get("correctedRingSize"),
            correction_note=payload.get("correctionNote"),
        )
        return success(result)
    except ValueError as exc:
        db.rollback()
        return error(str(exc))


FEEDBACK_CATEGORIES = {
    "connect_failed": "连接不上",
    "sync_failed": "数据同步失败",
    "data_abnormal": "数据异常",
    "charge_failed": "设备充不上电",
    "bind_failed": "无法绑定",
    "wear_measure": "佩戴/测量问题",
    "account_family": "账号/家人守护",
    "other": "其他问题",
}
FEEDBACK_SCHEMA_READY = False


def ensure_feedback_schema(db: Session) -> None:
    global FEEDBACK_SCHEMA_READY
    if FEEDBACK_SCHEMA_READY:
        return
    db.execute(
        text(
            """
            create table if not exists user_feedback (
              id bigint primary key auto_increment,
              feedback_no varchar(64) not null unique,
              user_id bigint null,
              nickname varchar(100) null,
              phone varchar(64) null,
              category varchar(64) not null,
              category_label varchar(100) not null,
              description text not null,
              images_json text null,
              contact varchar(100) null,
              device_mac varchar(64) null,
              device_name varchar(128) null,
              device_model varchar(128) null,
              firmware_version varchar(128) null,
              app_version varchar(64) null,
              platform varchar(64) null,
              system_info_json text null,
              source_page varchar(128) null,
              source_faq_id varchar(64) null,
              source_faq_title varchar(255) null,
              status varchar(32) not null default 'submitted',
              create_time datetime not null default current_timestamp,
              update_time datetime not null default current_timestamp on update current_timestamp,
              key idx_user_feedback_user_time (user_id, create_time),
              key idx_user_feedback_mac_time (device_mac, create_time),
              key idx_user_feedback_status_time (status, create_time)
            ) engine=InnoDB default charset=utf8mb4
            """
        )
    )
    db.commit()
    FEEDBACK_SCHEMA_READY = True


def _feedback_text(value, max_len: int | None = None) -> str:
    text_value = str(value or "").strip()
    if max_len and len(text_value) > max_len:
        return text_value[:max_len]
    return text_value


def _feedback_user_id(user: dict | None, payload: dict) -> int | None:
    value = None
    if isinstance(user, dict):
        value = user.get("id") or user.get("user_id") or user.get("userId")
    value = value or payload.get("userId") or payload.get("user_id")
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _customer_service_payload() -> dict:
    qr = getattr(settings, "CUSTOMER_SERVICE_QR", "") or getattr(settings, "customer_service_qr", "")
    wechat = getattr(settings, "CUSTOMER_SERVICE_WECHAT", "") or getattr(settings, "customer_service_wechat", "")
    tips = getattr(settings, "CUSTOMER_SERVICE_TIPS", "") or getattr(
        settings,
        "customer_service_tips",
        "长按识别二维码，添加客服",
    )
    return {
        "customerServiceQr": qr,
        "customerServiceWechat": wechat,
        "qrUrl": qr,
        "wechatId": wechat,
        "tips": tips,
    }


@router.get("/config/customerService")
def customer_service_config(_: dict = Depends(app_user)):
    return success(_customer_service_payload())


@router.get("/feedback/capabilities")
def feedback_capabilities(user: dict = Depends(app_user)):
    return success({"protocol":"feedback-preview-v1","idempotentRequest":True,"imageUploadAfterConfirmation":True})


@router.post("/feedback/submit")
async def submit_feedback(request: Request, db: Session = Depends(get_db), user: dict = Depends(app_user)):
    try:
        payload = await request.json()
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        return error("反馈内容格式错误")

    category = _feedback_text(payload.get("category"), 64)
    if category not in FEEDBACK_CATEGORIES:
        return error("请选择有效的问题类型")

    description = _feedback_text(payload.get("description"))
    if len(description) < 10:
        return error("问题描述至少10个字")
    if len(description) > 500:
        return error("问题描述不能超过500个字")

    contact = _feedback_text(payload.get("contact"), 50)
    images = payload.get("images") or []
    if not isinstance(images, list):
        images = []
    images = [_feedback_text(item, 500) for item in images if _feedback_text(item, 500)][:3]

    user_id = _feedback_user_id(user if isinstance(user, dict) else None, {} if payload.get("operationKey") is not None else payload)
    device = payload.get("device") if isinstance(payload.get("device"), dict) else {}
    source = payload.get("source") if isinstance(payload.get("source"), dict) else {}
    system_info = payload.get("systemInfo") if isinstance(payload.get("systemInfo"), dict) else {}

    ensure_feedback_schema(db)
    from app.services import feedback_request
    operation_key, existing_receipt = feedback_request.begin(db, user_id, payload)
    if existing_receipt is not None:
        return success(existing_receipt)

    feedback_no = f"FB{datetime.now(APP_TIMEZONE).strftime('%Y%m%d%H%M%S')}{random.randint(1000, 9999)}"
    db.execute(
        text(
            """
            insert into user_feedback (
              feedback_no, user_id, nickname, phone, category, category_label,
              description, images_json, contact, device_mac, device_name,
              device_model, firmware_version, app_version, platform,
              system_info_json, source_page, source_faq_id, source_faq_title
            ) values (
              :feedback_no, :user_id, :nickname, :phone, :category, :category_label,
              :description, :images_json, :contact, :device_mac, :device_name,
              :device_model, :firmware_version, :app_version, :platform,
              :system_info_json, :source_page, :source_faq_id, :source_faq_title
            )
            """
        ),
        {
            "feedback_no": feedback_no,
            "user_id": user_id,
            "nickname": _feedback_text(payload.get("nickname"), 100),
            "phone": _feedback_text(payload.get("phone"), 64),
            "category": category,
            "category_label": FEEDBACK_CATEGORIES[category],
            "description": description,
            "images_json": json.dumps(images, ensure_ascii=False),
            "contact": contact,
            "device_mac": _feedback_text(
                payload.get("deviceMac")
                or payload.get("device_mac")
                or device.get("mac")
                or device.get("deviceMac")
                or device.get("device_mac"),
                64,
            ),
            "device_name": _feedback_text(
                payload.get("deviceName")
                or payload.get("device_name")
                or device.get("name")
                or device.get("deviceName")
                or device.get("device_name"),
                128,
            ),
            "device_model": _feedback_text(
                payload.get("deviceModel")
                or payload.get("device_model")
                or device.get("model")
                or device.get("deviceModel")
                or device.get("device_model"),
                128,
            ),
            "firmware_version": _feedback_text(
                payload.get("firmwareVersion")
                or payload.get("firmware_version")
                or device.get("firmwareVersion")
                or device.get("firmware_version"),
                128,
            ),
            "app_version": _feedback_text(payload.get("appVersion") or payload.get("app_version") or system_info.get("appVersion"), 64),
            "platform": _feedback_text(
                payload.get("platform")
                or system_info.get("uniPlatform")
                or system_info.get("platform")
                or system_info.get("system"),
                64,
            ),
            "system_info_json": json.dumps(system_info, ensure_ascii=False, default=str),
            "source_page": _feedback_text(payload.get("sourcePage") or payload.get("source_page") or source.get("page"), 128),
            "source_faq_id": _feedback_text(payload.get("sourceFaqId") or payload.get("source_faq_id") or source.get("faqId") or source.get("faq_id"), 64),
            "source_faq_title": _feedback_text(
                payload.get("sourceFaqTitle")
                or payload.get("source_faq_title")
                or source.get("faqTitle")
                or source.get("faq_title"),
                255,
            ),
        },
    )
    result = {"feedbackId": feedback_no}
    result.update(_customer_service_payload())
    feedback_request.finish(db, user_id, operation_key, payload, result)
    db.commit()
    return success(result)


def parse_sync_record_time(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return normalize_sync_record_time(value)
    if isinstance(value, (int, float)):
        timestamp = float(value)
        if timestamp > 10_000_000_000:
            timestamp = timestamp / 1000
        return datetime.fromtimestamp(timestamp, APP_TIMEZONE).replace(tzinfo=None)
    text_value = str(value).strip()
    if not text_value:
        return None

    iso_value = text_value.replace("/", "-").strip()
    if iso_value.endswith("Z"):
        iso_value = f"{iso_value[:-1]}+00:00"
    try:
        return normalize_sync_record_time(datetime.fromisoformat(iso_value))
    except ValueError:
        pass

    text_value = iso_value.replace("T", " ")
    if "." in text_value:
        text_value = text_value.split(".", 1)[0]
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text_value, pattern)
        except ValueError:
            continue
    parts = re.findall(r"\d+", text_value)
    if len(parts) >= 3:
        nums = [int(part) for part in parts[:6]]
        while len(nums) < 6:
            nums.append(0)
        try:
            return datetime(nums[0], nums[1], nums[2], nums[3], nums[4], nums[5])
        except ValueError:
            return None
    return None


def normalize_sync_record_time(value: datetime):
    if value.tzinfo is None:
        return value.replace(tzinfo=None)
    return value.astimezone(APP_TIMEZONE).replace(tzinfo=None)


def parse_sync_date_ref(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text_value = str(value).strip()
    if not text_value:
        return None
    try:
        return datetime.strptime(text_value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def apply_sync_date_ref(record_time: datetime, date_ref):
    target_date = parse_sync_date_ref(date_ref)
    if not target_date:
        return record_time
    return datetime.combine(target_date, record_time.time())


def first_item_value(item, keys):
    if isinstance(keys, (list, tuple)):
        for key in keys:
            value = item.get(key)
            if value not in (None, ""):
                return value
        return None
    return item.get(keys)


def value_in_range(item, key, min_value, max_value):
    value = first_item_value(item, key)
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < min_value or number > max_value:
        return None
    return int(number) if float(number).is_integer() else number


def rw_current_day_cumulative_step_value(item):
    source = str(first_item_value(item, ("stepCountSource", "step_count_source", "sourceType", "source_type")) or "").strip().lower()
    raw_data_type = str(first_item_value(item, ("rawDataType", "raw_data_type")) or "").strip().lower()
    if source != "rw_current_day_cumulative" and raw_data_type != "ab_activity_current_day_relative_hour":
        return None
    return value_in_range(
        item,
        (
            "rawStepCount",
            "raw_step_count",
            "cumulativeStepCount",
            "cumulative_step_count",
            "deviceStepCount",
            "device_step_count",
        ),
        0,
        2_000_000,
    )


def sync_record_time_for_item(item):
    record_time = parse_sync_record_time(
        item.get("recordTime") or item.get("record_time") or item.get("time") or item.get("timestamp")
    )
    if record_time is None:
        return None
    record_time = apply_sync_date_ref(record_time, item.get("dateRef") or item.get("date_ref"))
    return normalize_sync_record_time_for_storage(record_time)


def previous_step_baseline_for_rw_cumulative(db: Session, table, user_id: int, device_mac: str | None, record_time: datetime):
    day_start = datetime.combine(record_time.date(), datetime.min.time())
    lookback_start = day_start - timedelta(days=2)
    query = (
        select(table.c.step_count)
        .where(table.c.user_id == user_id)
        .where(table.c.record_time >= lookback_start)
        .where(table.c.record_time < day_start)
        .where(table.c.step_count.isnot(None))
    )
    if device_mac is not None:
        query = query.where(table.c.device_mac == device_mac)
    else:
        query = query.where(table.c.device_mac.is_(None))
    order_by = [table.c.record_time.desc()]
    if "id" in table.c:
        order_by.append(table.c.id.desc())
    value = db.execute(query.order_by(*order_by).limit(1)).scalar()
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def apply_rw_cumulative_step_delta(
    db: Session,
    table,
    item,
    user_id: int,
    device_mac: str | None,
    baseline_cache: dict[tuple[str, date], int | None] | None = None,
):
    raw_step = rw_current_day_cumulative_step_value(item)
    if raw_step is None:
        return item

    next_item = dict(item)
    for key in ("stepCount", "step_count", "steps", "step", "totalSteps", "total_steps"):
        next_item.pop(key, None)

    record_time = sync_record_time_for_item(item)
    if record_time is None:
        return next_item

    baseline_cache_key = ((device_mac or "").upper(), record_time.date())
    if baseline_cache is not None and baseline_cache_key in baseline_cache:
        baseline = baseline_cache[baseline_cache_key]
    else:
        baseline = previous_step_baseline_for_rw_cumulative(db, table, user_id, device_mac, record_time)
        if baseline_cache is not None:
            baseline_cache[baseline_cache_key] = baseline
    if baseline is None:
        return next_item

    daily_step = raw_step if raw_step < baseline else raw_step - baseline
    if daily_step < 0 or daily_step > 2_000_000:
        return next_item

    next_item["stepCount"] = daily_step
    return next_item


def sync_temperature_value(item, key):
    value = first_item_value(item, key)
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if 3000 <= number <= 4500:
        number = number / 100.0
    elif 250 <= number <= 450:
        number = number / 10.0
    if number < 25.0 or number > 45.0:
        return None
    return int(number) if float(number).is_integer() else round(number, 2)


RW_FALLBACK_TEMPERATURE_CELSIUS = 36.6


def is_rw_sync_item(item):
    protocol = str(first_item_value(item, ("protocol", "deviceProtocol", "device_protocol")) or "").strip().lower()
    if protocol == "rw":
        return True
    source_type = str(first_item_value(item, ("sourceType", "source_type", "type")) or "").strip().lower()
    raw_data_type = str(first_item_value(item, ("rawDataType", "raw_data_type")) or "").strip().lower()
    return source_type == "rw" or source_type.startswith("rw_") or raw_data_type.startswith("rw_")


def sync_blood_pressure_pair(item):
    paired = first_item_value(
        item,
        (
            "bloodPressure",
            "blood_pressure",
            "bloodPressureValue",
            "blood_pressure_value",
            "bp",
            "bpValue",
            "bp_value",
        ),
    )
    systolic_keys = (
        "systolic",
        "systolicValue",
        "systolic_value",
        "sbp",
        "sp",
        "high",
        "highPressure",
        "high_pressure",
        "bloodPressureHigh",
        "blood_pressure_high",
    )
    diastolic_keys = (
        "diastolic",
        "diastolicValue",
        "diastolic_value",
        "dbp",
        "dp",
        "low",
        "lowPressure",
        "low_pressure",
        "bloodPressureLow",
        "blood_pressure_low",
    )

    if isinstance(paired, dict):
        systolic = value_in_range(paired, systolic_keys, 50, 260)
        diastolic = value_in_range(paired, diastolic_keys, 30, 180)
        return systolic, diastolic

    if isinstance(paired, (list, tuple)) and len(paired) >= 2:
        systolic = value_in_range({"value": paired[0]}, "value", 50, 260)
        diastolic = value_in_range({"value": paired[1]}, "value", 30, 180)
        return systolic, diastolic

    if isinstance(paired, str):
        matched = re.search(r"(\d{2,3})\D+(\d{2,3})", paired)
        if matched:
            systolic = value_in_range({"value": matched.group(1)}, "value", 50, 260)
            diastolic = value_in_range({"value": matched.group(2)}, "value", 30, 180)
            return systolic, diastolic

    return None, None


def ring_sleep_state_value(value):
    if value in (None, ""):
        return None
    if isinstance(value, str):
        text = re.sub(r"[\s_-]+", "", value.strip().lower())
        text_states = {
            "awake": 1,
            "wake": 1,
            "waking": 1,
            "清醒": 1,
            "醒": 1,
            "rem": 2,
            "快速眼动": 2,
            "眼动": 2,
            "light": 3,
            "lightsleep": 3,
            "浅睡": 3,
            "浅睡眠": 3,
            "deep": 4,
            "deepsleep": 4,
            "深睡": 4,
            "深睡眠": 4,
            "nap": 5,
            "小睡": 5,
            "午睡": 5,
        }
        if text in text_states:
            return text_states[text]
    try:
        state = int(value)
    except (TypeError, ValueError):
        return None
    # Java/L19 contract: 0 invalid, 1 awake, 2 REM, 3 light, 4 deep, 5 nap.
    return state if state in {0, 1, 2, 3, 4, 5} else None


def rw_sleep_status_to_l19_state(value):
    if value in (None, ""):
        return None
    if isinstance(value, str) and not re.fullmatch(r"\s*\d+(\.0+)?\s*", value):
        return ring_sleep_state_value(value)
    try:
        status = int(float(value))
    except (TypeError, ValueError):
        return None
    # RW/QKeer V2 status: 1 light, 2 deep, 3 awake, 4 REM. 0/5 are enter/exit markers.
    return {1: 3, 2: 4, 3: 1, 4: 2}.get(status)


def sleep_record_state_value(item):
    explicit_state = ring_sleep_state_value(
        first_item_value(
            item,
            (
                "sleepState",
                "sleep_state",
                "sleepStage",
                "sleep_stage",
                "state",
                "stage",
            ),
        )
    )
    if explicit_state not in (None, 0):
        return explicit_state

    rw_status = rw_sleep_status_to_l19_state(first_item_value(item, ("sleepStatus", "sleep_status", "status")))
    if rw_status is not None:
        return rw_status

    sleep_type = ring_sleep_state_value(first_item_value(item, ("sleepType", "sleep_type")))
    return sleep_type if sleep_type not in (None, 0) else None


def health_raw_sleep_state_value(item):
    explicit_state = ring_sleep_state_value(
        first_item_value(
            item,
            (
                "sleepState",
                "sleep_state",
                "sleepStateValue",
                "sleep_state_value",
                "sleepStage",
                "sleep_stage",
                "sleepStageValue",
                "sleep_stage_value",
            ),
        )
    )
    if explicit_state not in (None, 0):
        return explicit_state

    rw_status = rw_sleep_status_to_l19_state(first_item_value(item, ("sleepStatus", "sleep_status", "sleepStatusValue", "sleep_status_value")))
    if rw_status is not None:
        return rw_status

    sleep_type = ring_sleep_state_value(first_item_value(item, ("sleepType", "sleep_type", "sleepTypeValue", "sleep_type_value", "sleepValue", "sleep_value")))
    return sleep_type if sleep_type not in (None, 0) else None


def java_sync_health_raw_values(table, item, user_id: int, device_mac: str | None):
    record_time = parse_sync_record_time(
        item.get("recordTime") or item.get("record_time") or item.get("time") or item.get("timestamp")
    )
    if record_time is None:
        return None
    record_time = apply_sync_date_ref(record_time, item.get("dateRef") or item.get("date_ref"))
    record_time = normalize_sync_record_time_for_storage(record_time)
    if record_time is None:
        return None

    values = {
        "user_id": user_id,
        "record_time": record_time,
        "device_mac": device_mac or item.get("deviceMac") or item.get("device_mac"),
    }

    ranged_fields = {
        "step_count": (("stepCount", "step_count", "steps", "step", "totalSteps", "total_steps"), 0, 2_000_000),
        "heart_rate": (("heartRate", "heart_rate", "heartrate", "hr", "heartRateValue", "heart_rate_value"), 30, 220),
        "hrv": (
            (
                "hrv",
                "hrvValue",
                "hrv_value",
                "heartRateVariability",
                "heart_rate_variability",
                "heartRateVariabilityValue",
                "heart_rate_variability_value",
                "rmssd",
            ),
            1,
            300,
        ),
        "spo2": (
            (
                "spo2",
                "spO2",
                "SPO2",
                "bloodOxygen",
                "blood_oxygen",
                "bloodOxygenSaturation",
                "blood_oxygen_saturation",
                "bloodOxy",
                "oxygen",
                "oxygenSaturation",
                "oxygen_saturation",
                "bo",
            ),
            70,
            100,
        ),
        "stress": (
            (
                "stress",
                "stressValue",
                "stress_value",
                "stressIndex",
                "stress_index",
                "avgStress",
                "avg_stress",
                "avgStressValue",
                "avg_stress_value",
                "pressure",
                "pressureValue",
                "pressure_value",
            ),
            0,
            100,
        ),
        "temperature": (
            (
                "temperature",
                "temperatureValue",
                "temperature_value",
                "temp",
                "bodyTemperature",
                "body_temperature",
                "bodyTemperatureValue",
                "body_temperature_value",
                "bodyTemp",
                "body_temp",
                "bodyTempValue",
                "body_temp_value",
                "skinTemperature",
                "skin_temperature",
                "skinTemperatureValue",
                "skin_temperature_value",
                "skinTemp",
                "skin_temp",
            ),
            25.0,
            45.0,
        ),
        "blood_sugar": (("bloodSugar", "blood_sugar", "bloodSugarValue", "blood_sugar_value", "glucose", "sugar"), 1.0, 33.3),
        "systolic": (
            ("systolic", "systolicValue", "systolic_value", "sbp", "sp", "high", "highPressure", "high_pressure", "bloodPressureHigh", "blood_pressure_high"),
            50,
            260,
        ),
        "diastolic": (
            ("diastolic", "diastolicValue", "diastolic_value", "dbp", "dp", "low", "lowPressure", "low_pressure", "bloodPressureLow", "blood_pressure_low"),
            30,
            180,
        ),
        "motion_intensity": (("motionIntensity", "motion_intensity", "intensity", "intensityLevel", "intensity_level"), 0, 255),
        "perfusion_index": (("perfusionIndex", "perfusion_index", "pi"), 0, 20),
    }
    for column, (key, min_value, max_value) in ranged_fields.items():
        value = sync_temperature_value(item, key) if column == "temperature" else value_in_range(item, key, min_value, max_value)
        if value is not None:
            values[column] = value
    if "step_count" in values:
        values["step_count_source"] = (
            "rw_device_hour_increment"
            if item.get("stepCountSource") == "rw_device_hour_increment"
            and item.get("rawDataType") == "ab_activity_jl2_device_hour"
            else "cumulative"
        )
    if "temperature" not in values and is_rw_sync_item(item):
        values["temperature"] = RW_FALLBACK_TEMPERATURE_CELSIUS

    paired_systolic, paired_diastolic = sync_blood_pressure_pair(item)
    if "systolic" not in values and paired_systolic is not None:
        values["systolic"] = paired_systolic
    if "diastolic" not in values and paired_diastolic is not None:
        values["diastolic"] = paired_diastolic

    mapped_sleep_state = health_raw_sleep_state_value(item)
    if mapped_sleep_state is not None:
        values["sleep_state"] = mapped_sleep_state

    rr_intervals = item.get("rrIntervals") if item.get("rrIntervals") is not None else item.get("rr_intervals")
    if rr_intervals not in (None, ""):
        values["rr_intervals"] = rr_intervals

    if "create_time" in table.c:
        values["create_time"] = datetime.now()
    return {key: value for key, value in values.items() if key in table.c and value is not None}


def has_sync_sleep_boundary_value(item, aliases):
    value = first_item_value(item, aliases)
    return value not in (None, "")


def is_sync_sleep_segment_item(item) -> bool:
    source_type = str(first_item_value(item, ("sourceType", "source_type")) or "").strip().lower()
    raw_data_type = str(first_item_value(item, ("rawDataType", "raw_data_type")) or "").strip().lower()
    if "sleep_segment" in source_type or "sleep_segment" in raw_data_type:
        return True
    if source_type.startswith("rw_sleep") or raw_data_type.startswith("rw_sleep"):
        return True

    has_start = has_sync_sleep_boundary_value(
        item,
        (
            "startTime",
            "start_time",
            "beginTime",
            "begin_time",
            "sleepStartTime",
            "sleep_start_time",
        ),
    )
    has_end = has_sync_sleep_boundary_value(
        item,
        (
            "endTime",
            "end_time",
            "stopTime",
            "stop_time",
            "finishTime",
            "finish_time",
            "sleepEndTime",
            "sleep_end_time",
        ),
    )
    return has_start and has_end


def java_sync_sleep_record_values(table, item, user_id: int):
    if not is_sync_sleep_segment_item(item):
        return None

    sleep_type = sleep_record_state_value(item)
    duration_value = first_item_value(
        item,
        (
            "sleepDuration",
            "sleep_duration",
            "durationMinutes",
            "duration_minutes",
            "sleepDurationMinutes",
            "sleep_duration_minutes",
            "sleepTotalMinutes",
            "sleep_total_minutes",
            "totalSleepMinutes",
            "total_sleep_minutes",
            "sleepMinutes",
            "sleep_minutes",
            "totalSleepTime",
            "total_sleep_time",
            "sleepTime",
            "sleep_time",
            "minutes",
            "minute",
            "duration",
            "sleepLen",
            "sleep_len",
        ),
    )
    try:
        sleep_minutes = int(float(duration_value))
    except (TypeError, ValueError):
        return None
    if sleep_type is None or sleep_minutes <= 0 or sleep_minutes > 1440:
        return None

    start_time = parse_sync_record_time(
        item.get("startTime")
        or item.get("start_time")
        or item.get("recordTime")
        or item.get("record_time")
        or item.get("time")
        or item.get("timestamp")
    )
    if start_time is None:
        return None
    end_time = parse_sync_record_time(item.get("endTime") or item.get("end_time"))
    if end_time is None or end_time <= start_time:
        end_time = start_time + timedelta(minutes=sleep_minutes)

    explicit_date_ref = parse_sync_date_ref(item.get("dateRef") or item.get("date_ref"))
    date_ref = explicit_date_ref or (end_time.date() if end_time.date() > start_time.date() else start_time.date())

    values = {
        "user_id": user_id,
        "date_ref": date_ref,
        "type": sleep_type,
        "start_time": start_time,
        "end_time": end_time,
        "sleep_time": sleep_minutes,
    }
    return {key: value for key, value in values.items() if key in table.c and value is not None}


def is_sync_sleep_nap_type(value) -> bool:
    try:
        return int(float(value)) == 5
    except (TypeError, ValueError):
        return str(value or "").strip().upper() == "NAP"


def sync_sleep_type_sort_value(value) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 5 if str(value or "").strip().upper() == "NAP" else 0


def sync_sleep_record_dedupe_key(values: dict):
    return (
        values.get("user_id"),
        values.get("date_ref"),
        values.get("type"),
        values.get("start_time"),
        values.get("end_time"),
        values.get("sleep_time"),
    )


def dedupe_sync_sleep_records(records: list[dict]) -> list[dict]:
    keyed_records = {}
    for values in records:
        keyed_records[sync_sleep_record_dedupe_key(values)] = values
    return sorted(
        keyed_records.values(),
        key=lambda item: (
            str(item.get("date_ref") or ""),
            item.get("start_time") or datetime.min,
            item.get("end_time") or datetime.min,
            sync_sleep_type_sort_value(item.get("type")),
        ),
    )


def sync_l19_sleep_target_date(record_time: datetime) -> date:
    try:
        sleep_start_hour = int(getattr(health, "L19_SLEEP_WINDOW_START_HOUR", 21))
    except (TypeError, ValueError):
        sleep_start_hour = 21
    if record_time.hour >= sleep_start_hour:
        return record_time.date() + timedelta(days=1)
    return record_time.date()


def build_sync_sleep_records_from_health_raw_sleep_states(
    sleep_table,
    health_raw_values: list[dict],
    user_id: int,
) -> list[dict]:
    grouped_items: dict[date, list[dict]] = {}
    for values in health_raw_values:
        record_time = values.get("record_time")
        sleep_state = values.get("sleep_state")
        if not isinstance(record_time, datetime) or sleep_state is None:
            continue
        target_date = sync_l19_sleep_target_date(record_time)
        grouped_items.setdefault(target_date, []).append(
            {
                "recordTime": record_time.strftime("%Y-%m-%d %H:%M:%S"),
                "sleepState": sleep_state,
                "sleepType": sleep_state,
                "sourceType": "l19_sleep_state_sync_derived",
                "rawDataType": "sleep_state",
            }
        )

    derived_records: list[dict] = []
    for target_date, items in sorted(grouped_items.items(), key=lambda pair: pair[0]):
        for segment in health.build_l19_sleep_segment_records(items, target_date):
            values = java_sync_sleep_record_values(sleep_table, segment, user_id)
            if values:
                derived_records.append(values)
    return derived_records


def delete_overlapping_sync_sleep_records(db: Session, table, values: dict) -> int:
    start_time = values.get("start_time")
    end_time = values.get("end_time")
    user_id = values.get("user_id")
    if user_id is None or start_time is None or end_time is None or end_time <= start_time:
        return 0
    if "start_time" not in table.c or "end_time" not in table.c:
        return 0

    query = (
        table.delete()
        .where(table.c.user_id == user_id)
        .where(table.c.start_time < end_time)
        .where(table.c.end_time > start_time)
    )
    if "date_ref" in table.c and values.get("date_ref") is not None:
        query = query.where(table.c.date_ref == values["date_ref"])
    if "type" in table.c and not is_sync_sleep_nap_type(values.get("type")):
        # 设备主睡眠分段重复上报时，只替换主睡眠分段，避免误删用户手动小睡。
        query = query.where(table.c.type != 5)

    result = db.execute(query)
    return int(result.rowcount or 0)


def upsert_sync_sleep_records(db: Session, table, records: list[dict]) -> dict:
    deduped_records = dedupe_sync_sleep_records(records)
    deleted_overlap_count = 0
    inserted_count = 0
    updated_count = 0
    for values in deduped_records:
        deleted_overlap_count += delete_overlapping_sync_sleep_records(db, table, values)
        existing_id = db.execute(
            select(table.c.id)
            .where(table.c.user_id == values["user_id"])
            .where(table.c.type == values["type"])
            .where(table.c.start_time == values["start_time"])
            .order_by(table.c.id)
            .limit(1)
        ).scalar()
        if existing_id:
            db.execute(table.update().where(table.c.id == existing_id).values(**values))
            updated_count += 1
        else:
            db.execute(table.insert().values(**values))
            inserted_count += 1
    if deduped_records:
        db.commit()
    return {
        "inputCount": len(records),
        "dedupedCount": len(deduped_records),
        "duplicateInputCount": max(len(records) - len(deduped_records), 0),
        "deletedOverlapCount": deleted_overlap_count,
        "insertedCount": inserted_count,
        "updatedCount": updated_count,
    }


def sync_health_raw_device_key(value) -> str | None:
    text_value = str(value or "").strip().upper()
    return text_value or None


def sync_health_raw_identity_key(values: dict) -> tuple[int, datetime, str | None]:
    return (
        int(values["user_id"]),
        values["record_time"],
        sync_health_raw_device_key(values.get("device_mac")),
    )


def dedupe_sync_health_raw_records(records: list[dict]) -> list[dict]:
    keyed_records: dict[tuple[int, datetime, str | None], dict] = {}
    for values in records:
        key = sync_health_raw_identity_key(values)
        if key not in keyed_records:
            keyed_records[key] = dict(values)
            continue
        merged = keyed_records[key]
        for field, value in values.items():
            if value is None:
                continue
            if field == "create_time" and merged.get("create_time") is not None:
                continue
            merged[field] = value
    return sorted(
        keyed_records.values(),
        key=lambda item: (
            int(item.get("user_id") or 0),
            item.get("record_time") or datetime.min,
            sync_health_raw_device_key(item.get("device_mac")) or "",
        ),
    )


def prefetch_sync_health_raw_ids(db: Session, table, records: list[dict]) -> dict[tuple[int, datetime, str | None], int]:
    if not records:
        return {}
    user_ids = sorted({int(item["user_id"]) for item in records if item.get("user_id") is not None})
    record_times = [item.get("record_time") for item in records if item.get("record_time") is not None]
    if not user_ids or not record_times:
        return {}
    query = (
        select(table.c.id, table.c.user_id, table.c.record_time, table.c.device_mac)
        .where(table.c.user_id.in_(user_ids))
        .where(table.c.record_time >= min(record_times))
        .where(table.c.record_time <= max(record_times))
        .order_by(table.c.id)
    )
    existing_ids: dict[tuple[int, datetime, str | None], int] = {}
    for row in db.execute(query).mappings().all():
        key = (
            int(row["user_id"]),
            row["record_time"],
            sync_health_raw_device_key(row.get("device_mac")),
        )
        existing_ids.setdefault(key, int(row["id"]))
    return existing_ids


def insert_sync_health_raw_record(db: Session, table, values: dict):
    columns = [key for key in values.keys() if key in table.c]
    if not columns:
        return
    update_columns = [key for key in columns if key not in {"id", "create_time"}]
    if not update_columns:
        db.execute(table.insert().values(**values))
        return
    insert_columns = ", ".join(f"`{column}`" for column in columns)
    insert_values = ", ".join(f":{column}" for column in columns)
    update_values = ", ".join(f"`{column}`=values(`{column}`)" for column in update_columns)
    db.execute(
        text(
            f"""
            insert into `{table.name}` ({insert_columns})
            values ({insert_values})
            on duplicate key update {update_values}
            """
        ),
        {key: values[key] for key in columns},
    )


def upsert_sync_health_raw_records(db: Session, table, records: list[dict]) -> dict:
    deduped_records = dedupe_sync_health_raw_records(records)
    sleep_state_count = sum(1 for values in deduped_records if values.get("sleep_state") is not None)
    existing_ids = prefetch_sync_health_raw_ids(db, table, deduped_records)
    inserted_count = sum(
        1 for values in deduped_records if sync_health_raw_identity_key(values) not in existing_ids
    )
    updated_count = len(deduped_records) - inserted_count
    grouped_inserts: dict[tuple[str, ...], list[dict]] = {}
    grouped_updates: dict[tuple[str, ...], list[dict]] = {}
    for values in deduped_records:
        columns = tuple(sorted(key for key in values.keys() if key in table.c and key != "id"))
        if not columns:
            continue
        existing_id = existing_ids.get(sync_health_raw_identity_key(values))
        payload = {key: values.get(key) for key in columns}
        if existing_id:
            update_columns = tuple(key for key in columns if key != "create_time")
            if update_columns:
                grouped_updates.setdefault(update_columns, []).append(
                    {**{key: values.get(key) for key in update_columns}, "_row_id": existing_id}
                )
        else:
            grouped_inserts.setdefault(columns, []).append(payload)
    for columns, payloads in grouped_updates.items():
        assignments = ", ".join(f"`{column}`=:{column}" for column in columns)
        db.execute(
            text(f"update `{table.name}` set {assignments} where `id`=:_row_id"),
            payloads,
        )
    for columns, payloads in grouped_inserts.items():
        update_columns = [key for key in columns if key != "create_time"]
        insert_columns = ", ".join(f"`{column}`" for column in columns)
        insert_values = ", ".join(f":{column}" for column in columns)
        if update_columns:
            update_values = ", ".join(f"`{column}`=values(`{column}`)" for column in update_columns)
            statement = text(
                f"insert into `{table.name}` ({insert_columns}) values ({insert_values}) "
                f"on duplicate key update {update_values}"
            )
        else:
            statement = text(f"insert into `{table.name}` ({insert_columns}) values ({insert_values})")
        # Passing a list lets SQLAlchemy/driver use executemany instead of one
        # database round trip per health point.
        db.execute(statement, payloads)
    if deduped_records:
        db.commit()
    return {
        "inputCount": len(records),
        "dedupedCount": len(deduped_records),
        "duplicateInputCount": max(len(records) - len(deduped_records), 0),
        "insertedCount": inserted_count,
        "updatedCount": updated_count,
        "sleepStateCount": sleep_state_count,
    }


def upsert_sync_health_raw_record(db: Session, table, values: dict):
    identity_query = (
        select(table.c.id)
        .where(table.c.user_id == values["user_id"])
        .where(table.c.record_time == values["record_time"])
    )
    device_mac = values.get("device_mac")
    identity_query = identity_query.where(table.c.device_mac == device_mac) if device_mac is not None else identity_query.where(table.c.device_mac.is_(None))
    existing_id = db.execute(identity_query.order_by(table.c.id).limit(1)).scalar()
    if existing_id:
        update_values = {key: value for key, value in values.items() if key != "create_time"}
        db.execute(table.update().where(table.c.id == existing_id).values(**update_values))
        return "updated"

    try:
        db.execute(table.insert().values(**values))
        return "inserted"
    except IntegrityError:
        db.rollback()
        existing_id = db.execute(identity_query.order_by(table.c.id).limit(1)).scalar()
        if not existing_id:
            raise
        update_values = {key: value for key, value in values.items() if key != "create_time"}
        db.execute(table.update().where(table.c.id == existing_id).values(**update_values))
        return "updated"


def update_device_sync(db: Session, user_id: int, device_mac: str | None, battery):
    if not device_mac:
        return
    params = {"user_id": user_id, "mac": device_mac, "battery": battery}
    db.execute(
        text(
            """
            update device
            set battery=coalesce(:battery, battery),
                last_sync_address='',
                last_sync_time=now(),
                update_time=now()
            where user_id=:user_id and mac=:mac and del_flag=0
            """
        ),
        params,
    )
    db.commit()


def sync_ring_data_records(
    db: Session,
    user_id: int,
    records: list,
    device_mac: str | None = None,
    battery=None,
    calculate_summary: bool = True,
    phase_logger: Callable[..., None] | None = None,
) -> dict:
    started_at = perf_counter()

    def emit_phase(event: str, phase_started_at: float | None = None, **data) -> None:
        if not phase_logger:
            return
        try:
            phase_logger(event, phase_started_at, **data)
        except Exception:
            pass

    table = get_table("health_raw")
    sleep_table = get_table("sleep_record")
    fail_count = 0
    touched_dates = set()
    sleep_record_values = []
    health_raw_values = []
    health_sleep_state_input_count = 0
    derived_sleep_record_values = []
    step_baseline_cache: dict[tuple[str, date], int | None] = {}
    parse_started_at = perf_counter()
    emit_phase("data_sync_records_parse_start", input_count=len(records))
    for item in records:
        normalized_item = apply_rw_cumulative_step_delta(db, table, item, user_id, device_mac, step_baseline_cache)
        values = java_sync_health_raw_values(table, normalized_item, user_id, device_mac)
        sleep_values = java_sync_sleep_record_values(sleep_table, normalized_item, user_id)
        if sleep_values:
            sleep_record_values.append(sleep_values)
            date_ref = sleep_values.get("date_ref")
            if date_ref:
                touched_dates.add(date_ref.isoformat() if hasattr(date_ref, "isoformat") else str(date_ref))
        if not values:
            if not sleep_values:
                fail_count += 1
            continue
        health_raw_values.append(values)
        if values.get("sleep_state") is not None:
            health_sleep_state_input_count += 1
        touched_dates.add(values["record_time"].date().isoformat())
    if not sleep_record_values and health_sleep_state_input_count > 0:
        derive_started_at = perf_counter()
        derived_sleep_record_values = build_sync_sleep_records_from_health_raw_sleep_states(
            sleep_table,
            health_raw_values,
            user_id,
        )
        sleep_record_values.extend(derived_sleep_record_values)
        for values in derived_sleep_record_values:
            date_ref = values.get("date_ref")
            if date_ref:
                touched_dates.add(date_ref.isoformat() if hasattr(date_ref, "isoformat") else str(date_ref))
        emit_phase(
            "data_sync_sleep_state_derive_result",
            derive_started_at,
            health_sleep_state_input_count=health_sleep_state_input_count,
            derived_sleep_input_count=len(derived_sleep_record_values),
            touched_dates=sorted(touched_dates),
        )
    emit_phase(
        "data_sync_records_parse_result",
        parse_started_at,
        health_input_count=len(health_raw_values),
        sleep_input_count=len(sleep_record_values),
        health_sleep_state_input_count=health_sleep_state_input_count,
        derived_sleep_input_count=len(derived_sleep_record_values),
        fail_count=fail_count,
        touched_dates=sorted(touched_dates),
    )
    health_write_started_at = perf_counter()
    emit_phase("data_sync_health_write_start", health_input_count=len(health_raw_values))
    health_write_result = upsert_sync_health_raw_records(db, table, health_raw_values)
    health_count = int(health_write_result.get("dedupedCount") or 0)
    health_write_ms = round((perf_counter() - health_write_started_at) * 1000)
    emit_phase(
        "data_sync_health_write_result",
        health_write_started_at,
        health_input_count=health_write_result.get("inputCount", len(health_raw_values)),
        health_deduped_count=health_write_result.get("dedupedCount"),
        health_duplicate_input_count=health_write_result.get("duplicateInputCount"),
        health_inserted_count=health_write_result.get("insertedCount"),
        health_updated_count=health_write_result.get("updatedCount"),
        health_sleep_state_count=health_write_result.get("sleepStateCount"),
    )
    sleep_write_started_at = perf_counter()
    emit_phase(
        "data_sync_sleep_write_start",
        sleep_input_count=len(sleep_record_values),
        derived_sleep_input_count=len(derived_sleep_record_values),
    )
    sleep_write_result = upsert_sync_sleep_records(db, sleep_table, sleep_record_values)
    sleep_write_ms = round((perf_counter() - sleep_write_started_at) * 1000)
    emit_phase(
        "data_sync_sleep_write_result",
        sleep_write_started_at,
        sleep_input_count=sleep_write_result.get("inputCount", len(sleep_record_values)),
        sleep_deduped_count=sleep_write_result.get("dedupedCount"),
        sleep_duplicate_input_count=sleep_write_result.get("duplicateInputCount"),
        sleep_overlap_deleted_count=sleep_write_result.get("deletedOverlapCount"),
        sleep_inserted_count=sleep_write_result.get("insertedCount"),
        sleep_updated_count=sleep_write_result.get("updatedCount"),
        derived_sleep_input_count=len(derived_sleep_record_values),
    )
    device_update_started_at = perf_counter()
    emit_phase("data_sync_device_update_start", battery=battery)
    update_device_sync(db, user_id, device_mac, battery)
    device_update_ms = round((perf_counter() - device_update_started_at) * 1000)
    emit_phase("data_sync_device_update_result", device_update_started_at, battery=battery)
    summary_ms = 0
    summary_dates = []
    if calculate_summary:
        summary_all_started_at = perf_counter()
        emit_phase("data_sync_summary_start", touched_dates=sorted(touched_dates))
        for item_date in touched_dates:
            if item_date:
                summary_started_at = perf_counter()
                summary = health.calculate_daily_summary(db, user_id, item_date)
                item_summary_ms = round((perf_counter() - summary_started_at) * 1000)
                summary_ms += item_summary_ms
                summary_dates.append({
                    "date": item_date,
                    "elapsedMs": item_summary_ms,
                    "hasSummary": bool(summary),
                })
        emit_phase("data_sync_summary_result", summary_all_started_at, summary_dates=summary_dates)
    sleep_count = int(sleep_write_result.get("dedupedCount") or 0)
    health_sleep_state_count = int(health_write_result.get("sleepStateCount") or 0)
    sleep_accepted_count = sleep_count + health_sleep_state_count
    total_count = health_count + sleep_count
    return {
        "success": total_count > 0,
        "count": total_count,
        "healthCount": health_count,
        "healthInputCount": health_write_result.get("inputCount", len(health_raw_values)),
        "healthDuplicateInputCount": health_write_result.get("duplicateInputCount", 0),
        "healthInsertedCount": health_write_result.get("insertedCount", 0),
        "healthUpdatedCount": health_write_result.get("updatedCount", 0),
        "sleepCount": sleep_count,
        "sleepRawCount": health_sleep_state_count,
        "sleepStateCount": health_sleep_state_count,
        "healthSleepStateCount": health_sleep_state_count,
        "derivedSleepInputCount": len(derived_sleep_record_values),
        "sleepAcceptedCount": sleep_accepted_count,
        "sleepInputCount": sleep_write_result.get("inputCount", len(sleep_record_values)),
        "sleepDuplicateInputCount": sleep_write_result.get("duplicateInputCount", 0),
        "sleepOverlapDeletedCount": sleep_write_result.get("deletedOverlapCount", 0),
        "sleepInsertedCount": sleep_write_result.get("insertedCount", 0),
        "sleepUpdatedCount": sleep_write_result.get("updatedCount", 0),
        "failCount": fail_count,
        "touchedDates": sorted(touched_dates),
        "syncElapsedMs": round((perf_counter() - started_at) * 1000),
        "healthWriteMs": health_write_ms,
        "sleepWriteMs": sleep_write_ms,
        "deviceUpdateMs": device_update_ms,
        "summaryMs": summary_ms,
        "summaryDates": summary_dates,
        "summarySkipped": not calculate_summary,
    }


def repair_l19_raw_history_data(
    db: Session,
    user_id: int,
    device_mac: str,
    record_date: str | date | datetime | None = None,
    clear_existing: bool = True,
    battery=None,
) -> dict:
    started_at = perf_counter()
    normalized_device_mac = health.normalize_ring_history_device_mac(device_mac)
    target_date = health.raw_history_repair_date(record_date)
    if not normalized_device_mac:
        return {
            "success": False,
            "message": "缺少设备 MAC，无法重解析",
            "recordDate": target_date.isoformat(),
            "elapsedMs": round((perf_counter() - started_at) * 1000),
        }
    prepared = health.prepare_l19_raw_history_repair_records(db, user_id, normalized_device_mac, target_date)
    if not prepared.get("frames"):
        return {
            "success": False,
            "message": "没有找到可重解析的原始数据",
            "recordDate": target_date.isoformat(),
            "deviceMac": normalized_device_mac,
            "frameCount": 0,
            "elapsedMs": round((perf_counter() - started_at) * 1000),
        }
    records = prepared.get("records") or []
    if not records:
        health.mark_l19_raw_history_repair_result(
            db,
            user_id,
            normalized_device_mac,
            prepared.get("rawHashes") or [],
            False,
            0,
            "原始帧未解析出有效记录",
        )
        return {
            "success": False,
            "message": "原始帧未解析出有效记录",
            "recordDate": target_date.isoformat(),
            "deviceMac": normalized_device_mac,
            "frameCount": prepared.get("frameCount", 0),
            "parsedPointCount": prepared.get("parsedPointCount", 0),
            "sleepSegmentCount": prepared.get("sleepSegmentCount", 0),
            "elapsedMs": round((perf_counter() - started_at) * 1000),
        }

    clear_result = health.clear_l19_raw_history_repair_window(db, user_id, normalized_device_mac, target_date) if clear_existing else {}
    sync_result = sync_ring_data_records(db, user_id, records, normalized_device_mac, battery, calculate_summary=False)
    summary_dates = sorted(set((sync_result.get("touchedDates") or []) + [target_date.isoformat()]))
    success_flag = bool(sync_result.get("success"))
    health.mark_l19_raw_history_repair_result(
        db,
        user_id,
        normalized_device_mac,
        prepared.get("rawHashes") or [],
        success_flag,
        sync_result.get("count") or 0,
        None if success_flag else "解析记录写入失败",
    )
    elapsed_ms = round((perf_counter() - started_at) * 1000)
    result = {
        "success": success_flag,
        "recordDate": target_date.isoformat(),
        "deviceMac": normalized_device_mac,
        "frameCount": prepared.get("frameCount", 0),
        "parsedPointCount": prepared.get("parsedPointCount", 0),
        "sleepSegmentCount": prepared.get("sleepSegmentCount", 0),
        "inputCount": len(records),
        "clearExisting": bool(clear_existing),
        "clearResult": clear_result,
        "syncResult": sync_result,
        "summaryDates": summary_dates,
        "sleepWindowStart": prepared.get("sleepWindowStart"),
        "sleepWindowEnd": prepared.get("sleepWindowEnd"),
        "elapsedMs": elapsed_ms,
    }
    return result


@router.post("/data/rawHistory/enqueue")
async def data_raw_history_enqueue(
    request: Request,
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
):
    started_at = perf_counter()
    payload = await request.json()
    frames = payload.get("frames") or payload.get("rawFrames") or payload.get("raw_frames") or []
    if isinstance(frames, dict):
        frames = [frames]
    if not isinstance(frames, list):
        frames = []
    device_mac = payload.get("deviceMac") or payload.get("device_mac")
    upload_session_id = str(payload.get("uploadSessionId") or payload.get("upload_session_id") or uuid4())
    operator_user_id = int(user["id"])
    protocol = payload.get("protocol") or (frames[0].get("protocol") if frames and isinstance(frames[0], dict) else None)
    binding = resolve_active_upload_binding(db, operator_user_id, device_mac)
    if not binding.get("ok"):
        result = {
            "uploadSessionId": upload_session_id,
            "rawStatus": "failed",
            "reasonCode": binding.get("reasonCode"),
            "message": binding.get("message"),
            "inputFrameCount": len(frames),
            "canDeleteDeviceBlocks": False,
            "elapsedMs": round((perf_counter() - started_at) * 1000),
        }
        write_health_upload_exception(
            db,
            upload_session_id=upload_session_id,
            operator_user_id=operator_user_id,
            data_user_id=binding.get("dataUserId"),
            device_mac=device_mac,
            reason_code=binding.get("reasonCode") or "UPLOAD_BINDING_INVALID",
            message=binding.get("message") or "上传设备绑定无效",
            payload={"frameCount": len(frames), "deviceMac": device_mac, "rawMode": "enqueue"},
        )
        upsert_device_upload_session(
            db,
            upload_session_id=upload_session_id,
            operator_user_id=operator_user_id,
            data_user_id=binding.get("dataUserId"),
            binding_id=payload.get("bindingId") or payload.get("binding_id"),
            binding_version=payload.get("bindingVersion") or payload.get("binding_version"),
            device_mac=device_mac,
            protocol=protocol,
            status="raw_failed",
            raw_status="failed",
            raw_frame_count=len(frames),
            can_delete_device_blocks=False,
            reason_code=binding.get("reasonCode"),
            last_error=binding.get("message"),
            request_snapshot={"frameCount": len(frames), "deviceMac": device_mac, "rawMode": "enqueue"},
            response_snapshot=result,
        )
        return error(result.get("message") or "上传设备绑定无效", code=409, data=result)
    target_user_id = int(binding["dataUserId"])
    resolved_device_mac = binding.get("deviceMac") or device_mac or ""
    result = health.enqueue_ring_history_raw_upload_job(
        db,
        target_user_id,
        resolved_device_mac,
        frames,
        upload_session_id,
        upload_user_id=operator_user_id,
        binding_id=binding.get("bindingId"),
        binding_version=binding.get("bindingVersion"),
        protocol=protocol,
    )
    result["deviceMacNorm"] = binding.get("deviceMacNorm") or result.get("deviceMacNorm")
    result["bindingId"] = binding.get("bindingId")
    result["bindingVersion"] = binding.get("bindingVersion")
    result["canDeleteDeviceBlocks"] = False
    result["inputFrameCount"] = len(frames)
    result["elapsedMs"] = round((perf_counter() - started_at) * 1000)
    upsert_device_upload_session(
        db,
        upload_session_id=upload_session_id,
        operator_user_id=operator_user_id,
        data_user_id=target_user_id,
        binding_id=binding.get("bindingId"),
        binding_version=binding.get("bindingVersion"),
        device_mac=resolved_device_mac,
        protocol=protocol,
        status="raw_queued" if result.get("rawStatus") != "success" else "raw_done",
        raw_status="queued" if result.get("rawStatus") != "success" else "done",
        raw_frame_count=result.get("rawFrameCount"),
        can_delete_device_blocks=False,
        request_snapshot={"frameCount": len(frames), "deviceMac": resolved_device_mac, "rawMode": "enqueue"},
        response_snapshot=result,
    )
    write_algorithm_log(
        "data_raw_history_enqueue",
        user_id=target_user_id,
        device_mac=resolved_device_mac,
        upload_session_id=upload_session_id,
        input_frame_count=len(frames),
        job_id=result.get("jobId"),
        payload_hash=result.get("payloadHash"),
        raw_status=result.get("rawStatus"),
        elapsed_ms=result["elapsedMs"],
    )
    return success(result, f"原始数据已进入后台队列 {result.get('rawFrameCount', 0)} 帧")


@router.post("/data/rawHistory/upload")
async def data_raw_history_upload(
    request: Request,
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
):
    started_at = perf_counter()
    payload = await request.json()
    frames = payload.get("frames") or payload.get("rawFrames") or payload.get("raw_frames") or []
    if isinstance(frames, dict):
        frames = [frames]
    if not isinstance(frames, list):
        frames = []
    device_mac = payload.get("deviceMac") or payload.get("device_mac")
    upload_session_id = str(payload.get("uploadSessionId") or payload.get("upload_session_id") or uuid4())
    operator_user_id = int(user["id"])
    binding = resolve_active_upload_binding(db, operator_user_id, device_mac)
    if not binding.get("ok"):
        result = {
            "uploadSessionId": upload_session_id,
            "rawStatus": "failed",
            "reasonCode": binding.get("reasonCode"),
            "message": binding.get("message"),
            "inputFrameCount": len(frames),
            "canDeleteDeviceBlocks": False,
            "elapsedMs": round((perf_counter() - started_at) * 1000),
        }
        write_health_upload_exception(
            db,
            upload_session_id=upload_session_id,
            operator_user_id=operator_user_id,
            data_user_id=binding.get("dataUserId"),
            device_mac=device_mac,
            reason_code=binding.get("reasonCode") or "UPLOAD_BINDING_INVALID",
            message=binding.get("message") or "上传设备绑定无效",
            payload={"frameCount": len(frames), "deviceMac": device_mac},
        )
        upsert_device_upload_session(
            db,
            upload_session_id=upload_session_id,
            operator_user_id=operator_user_id,
            data_user_id=binding.get("dataUserId"),
            binding_id=payload.get("bindingId") or payload.get("binding_id"),
            binding_version=payload.get("bindingVersion") or payload.get("binding_version"),
            device_mac=device_mac,
            protocol=payload.get("protocol"),
            status="raw_failed",
            raw_status="failed",
            raw_frame_count=len(frames),
            can_delete_device_blocks=False,
            reason_code=binding.get("reasonCode"),
            last_error=binding.get("message"),
            request_snapshot={"frameCount": len(frames), "deviceMac": device_mac},
            response_snapshot=result,
        )
        return error(result.get("message") or "上传设备绑定无效", code=409, data=result)
    target_user_id = int(binding["dataUserId"])
    resolved_device_mac = binding.get("deviceMac") or device_mac or ""
    result = health.store_ring_history_raw_frames(db, target_user_id, resolved_device_mac, frames, upload_user_id=operator_user_id)
    result["uploadSessionId"] = upload_session_id
    result["dataUserId"] = target_user_id
    result["deviceMac"] = resolved_device_mac
    result["deviceMacNorm"] = binding.get("deviceMacNorm")
    result["bindingId"] = binding.get("bindingId")
    result["bindingVersion"] = binding.get("bindingVersion")
    result["rawStatus"] = "done" if result.get("rawStored") or not frames else "partial"
    result["canDeleteDeviceBlocks"] = False
    result["inputFrameCount"] = len(frames)
    result["elapsedMs"] = round((perf_counter() - started_at) * 1000)
    upsert_device_upload_session(
        db,
        upload_session_id=upload_session_id,
        operator_user_id=operator_user_id,
        data_user_id=target_user_id,
        binding_id=binding.get("bindingId"),
        binding_version=binding.get("bindingVersion"),
        device_mac=resolved_device_mac,
        protocol=payload.get("protocol") or (frames[0].get("protocol") if frames and isinstance(frames[0], dict) else None),
        status="raw_done" if result.get("rawStatus") == "done" else "raw_partial",
        raw_status=result.get("rawStatus"),
        raw_frame_count=result.get("rawFrameCount"),
        can_delete_device_blocks=False,
        request_snapshot={"frameCount": len(frames), "deviceMac": resolved_device_mac},
        response_snapshot=result,
    )
    write_algorithm_log(
        "data_raw_history_upload",
        user_id=target_user_id,
        device_mac=resolved_device_mac,
        upload_session_id=upload_session_id,
        input_frame_count=len(frames),
        stored_count=result.get("storedCount"),
        updated_count=result.get("updatedCount"),
        skipped_count=result.get("skippedCount"),
        elapsed_ms=result["elapsedMs"],
    )
    return success(result, f"原始数据保存 {result.get('rawFrameCount', 0)} 帧")


@router.post("/data/rawHistory/repairToday")
async def data_raw_history_repair_today(
    request: Request,
    background_tasks: BackgroundTasks,
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
):
    payload = await request.json()
    device_mac = payload.get("deviceMac") or payload.get("device_mac")
    record_date = payload.get("date") or payload.get("recordDate") or payload.get("record_date")
    clear_existing = str(payload.get("clearExisting", payload.get("clear_existing", "true"))).strip().lower() not in {"0", "false", "no", "off"}
    target_user_id = family.resolve_sync_user_id(db, int(user["id"]), device_mac)
    def run_repair_in_thread() -> dict:
        repair_db = SessionLocal()
        try:
            return repair_l19_raw_history_data(
                repair_db,
                target_user_id,
                device_mac or "",
                record_date,
                clear_existing,
                payload.get("battery"),
            )
        finally:
            repair_db.close()

    result = await asyncio.to_thread(run_repair_in_thread)
    summary_dates = result.get("summaryDates") or []
    if summary_dates:
        background_tasks.add_task(recalculate_sync_summaries_background, target_user_id, summary_dates)
    write_algorithm_log(
        "data_raw_history_repair",
        user_id=target_user_id,
        device_mac=device_mac,
        record_date=result.get("recordDate"),
        success=result.get("success"),
        frame_count=result.get("frameCount"),
        parsed_point_count=result.get("parsedPointCount"),
        sleep_segment_count=result.get("sleepSegmentCount"),
        input_count=result.get("inputCount"),
        elapsed_ms=result.get("elapsedMs"),
    )
    return success(result, "原始数据重新解析完成" if result.get("success") else result.get("message") or "没有可解析原始数据")


def history_coverage_timestamp(value) -> int:
    if not value:
        return 0
    if isinstance(value, datetime):
        dt = value
    else:
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except Exception:
            return 0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=APP_TIMEZONE)
    return int(dt.timestamp())


@router.get("/data/historyCoverage")
def data_history_coverage(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    started_at = perf_counter()
    user_id = int(user["id"])
    query = request.query_params
    device_mac = str(query.get("deviceMac") or query.get("device_mac") or query.get("mac") or "").strip()
    mac_norm = normalize_device_mac_norm(device_mac)
    date_text = str(query.get("date") or query.get("recordDate") or query.get("record_date") or "").strip()
    try:
        record_date = date.fromisoformat(date_text[:10]) if date_text else datetime.now(APP_TIMEZONE).date()
    except Exception:
        record_date = datetime.now(APP_TIMEZONE).date()
    try:
        fresh_window_seconds = int(query.get("freshWindowSeconds") or 600)
    except Exception:
        fresh_window_seconds = 600
    fresh_window_seconds = max(60, min(fresh_window_seconds, 3600))

    day_start = datetime.combine(record_date, datetime.min.time()).replace(tzinfo=APP_TIMEZONE)
    day_end = day_start + timedelta(days=1)
    clauses = ["user_id=:user_id", "record_time>=:day_start", "record_time<:day_end"]
    params: dict[str, object] = {
        "user_id": user_id,
        "day_start": day_start.replace(tzinfo=None),
        "day_end": day_end.replace(tzinfo=None),
    }
    if mac_norm:
        clauses.append("lower(replace(replace(coalesce(device_mac,''), ':', ''), '-', ''))=:mac_norm")
        params["mac_norm"] = mac_norm

    row = db.execute(
        text(
            f"""
            select count(*) as record_count,
                   min(record_time) as earliest_record_time,
                   max(record_time) as latest_record_time
            from health_raw
            where {' and '.join(clauses)}
            """
        ),
        params,
    ).mappings().first() or {}

    record_count = int(row.get("record_count") or 0)
    earliest_record_time = row.get("earliest_record_time")
    latest_record_time = row.get("latest_record_time")
    earliest_timestamp = history_coverage_timestamp(earliest_record_time)
    latest_timestamp = history_coverage_timestamp(latest_record_time)
    now_timestamp = int(datetime.now(APP_TIMEZONE).timestamp())
    age_seconds = max(0, now_timestamp - latest_timestamp) if latest_timestamp > 0 else None
    has_data = record_count > 0 and latest_timestamp > 0
    is_fresh = bool(has_data and age_seconds is not None and age_seconds <= fresh_window_seconds)

    return success(
        {
            "userId": user_id,
            "deviceMac": device_mac,
            "macNorm": mac_norm,
            "date": record_date.isoformat(),
            "recordCount": record_count,
            "hasData": has_data,
            "earliestRecordTime": str(earliest_record_time) if earliest_record_time else None,
            "latestRecordTime": str(latest_record_time) if latest_record_time else None,
            "earliestTimestamp": earliest_timestamp,
            "latestTimestamp": latest_timestamp,
            "ageSeconds": age_seconds,
            "freshWindowSeconds": fresh_window_seconds,
            "coverageStatus": "fresh" if is_fresh else ("stale" if has_data else "missing"),
            "shouldSkipBle": is_fresh,
            "elapsedMs": round((perf_counter() - started_at) * 1000),
        }
    )


@router.post("/data/sync")
async def data_sync(
    request: Request,
    background_tasks: BackgroundTasks,
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
):
    started_at = perf_counter()
    operator_user_id = int(user["id"])
    request_meta = {
        "content_length": request.headers.get("content-length"),
        "user_agent": request.headers.get("user-agent"),
        "client_host": request.client.host if request.client else None,
        "path": str(request.url.path),
    }
    payload_parse_started_at = perf_counter()
    try:
        payload = await request.json()
    except Exception as exc:
        upload_session_id = str(uuid4())
        elapsed_ms = round((perf_counter() - started_at) * 1000)
        details = {
            "upload_session_id": upload_session_id,
            "operator_user_id": operator_user_id,
            "elapsed_ms": elapsed_ms,
            "phase_elapsed_ms": round((perf_counter() - payload_parse_started_at) * 1000),
            "error_type": type(exc).__name__,
            "last_error": str(exc),
            "traceback": traceback.format_exc(limit=8),
            **request_meta,
        }
        write_algorithm_log("data_sync_payload_parse_failed", **details)
        write_backend_diagnostic_log(
            "data_sync_payload_parse_failed",
            user_id=operator_user_id,
            session_id=upload_session_id,
            details=details,
        )
        raise
    payload_parse_ms = round((perf_counter() - payload_parse_started_at) * 1000)
    upload_session_id = str(payload.get("uploadSessionId") or payload.get("upload_session_id") or uuid4())
    batch_id = str(payload.get("batchId") or payload.get("batch_id") or "").strip()
    if len(batch_id) > 191:
        return error("batchId 长度不能超过 191 个字符")
    batch_request_hash = build_device_upload_batch_request_hash(payload) if batch_id else ""
    if batch_id:
        try:
            cached_batch_result = get_device_upload_batch_receipt(
                db,
                operator_user_id=operator_user_id,
                batch_id=batch_id,
                request_hash=batch_request_hash,
            )
        except ValueError as exc:
            return error(str(exc))
        if cached_batch_result is not None:
            write_algorithm_log(
                "data_sync_batch_idempotent_replay",
                user_id=operator_user_id,
                upload_session_id=upload_session_id,
                batch_id=batch_id,
            )
            return success(cached_batch_result, "批次已接收")
    records = payload.get("dataList") or payload.get("records") or payload.get("data") or payload.get("list") or []
    if isinstance(records, dict):
        records = [records]
    raw_frames = payload.get("rawFrames") or payload.get("raw_frames") or payload.get("frames") or []
    if isinstance(raw_frames, dict):
        raw_frames = [raw_frames]
    if not isinstance(raw_frames, list):
        raw_frames = []
    device_mac = payload.get("deviceMac") or payload.get("device_mac")
    protocol = payload.get("protocol")
    upload_status = payload.get("uploadStatus") if isinstance(payload.get("uploadStatus"), dict) else {}

    def payload_bool(*keys, default: bool = False) -> bool:
        for key in keys:
            source = upload_status if str(key).startswith("uploadStatus.") else payload
            field = str(key).split(".", 1)[1] if str(key).startswith("uploadStatus.") else key
            if not isinstance(source, dict) or field not in source:
                continue
            value = source.get(field)
            if isinstance(value, bool):
                return value
            if value is None:
                continue
            text = str(value).strip().lower()
            if text in {"1", "true", "yes", "y", "on", "done", "complete", "completed"}:
                return True
            if text in {"0", "false", "no", "n", "off", "partial", "missing", "incomplete"}:
                return False
        return default

    requested_coverage_status = str(
        payload.get("coverageStatus")
        or payload.get("coverage_status")
        or upload_status.get("coverageStatus")
        or upload_status.get("coverage_status")
        or ""
    ).strip().lower()
    device_read_done = payload_bool("deviceReadDone", "device_read_done", "uploadStatus.deviceReadDone", "uploadStatus.device_read_done", default=True)
    history_completed = payload_bool("historyCompleted", "history_completed", "uploadStatus.historyCompleted", "uploadStatus.history_completed", default=device_read_done)
    defer_summary_finalize = payload_bool(
        "deferSummaryFinalize",
        "defer_summary_finalize",
        "uploadStatus.deferSummaryFinalize",
        "uploadStatus.defer_summary_finalize",
        default=False,
    )
    partial_upload = (
        payload_bool("partialUpload", "partial_upload", "uploadStatus.partialUpload", "uploadStatus.partial_upload", default=False)
        or not device_read_done
        or not history_completed
        or requested_coverage_status == "partial"
    )

    def log_data_sync_phase(event: str, phase_started_at: float | None = None, **data) -> None:
        phase_payload = {
            "upload_session_id": upload_session_id,
            "operator_user_id": operator_user_id,
            "device_mac": device_mac,
            "protocol": protocol,
            "input_count": len(records),
            "raw_frame_count": len(raw_frames),
            "device_read_done": device_read_done,
            "history_completed": history_completed,
            "defer_summary_finalize": defer_summary_finalize,
            "partial_upload": partial_upload,
            "coverage_status": requested_coverage_status or None,
            "elapsed_ms": round((perf_counter() - started_at) * 1000),
        }
        if phase_started_at is not None:
            phase_payload["phase_elapsed_ms"] = round((perf_counter() - phase_started_at) * 1000)
            phase_payload["slow_phase"] = phase_payload["phase_elapsed_ms"] >= DATA_SYNC_SLOW_PHASE_MS
        phase_payload["slow_request"] = phase_payload["elapsed_ms"] >= DATA_SYNC_SLOW_REQUEST_MS
        phase_payload.update(data)
        write_algorithm_log(event, **phase_payload)
        write_backend_diagnostic_log(
            event,
            user_id=int(data.get("data_user_id") or operator_user_id),
            device_id=str(data.get("resolved_device_mac") or device_mac or ""),
            session_id=upload_session_id,
            details=phase_payload,
        )

    log_data_sync_phase(
        "data_sync_start",
        payload_parse_ms=payload_parse_ms,
        payload_keys=sorted(list(payload.keys()))[:40],
        **request_meta,
    )
    if not records:
        result = {
            "uploadSessionId": upload_session_id,
            "batchId": batch_id or None,
            "success": False,
            "dataStatus": "empty",
            "coverageStatus": "missing",
            "inputCount": 0,
            "count": 0,
            "healthCount": 0,
            "sleepCount": 0,
            "failCount": 0,
            "acceptedCount": 0,
            "duplicateCount": 0,
            "acceptedThrough": None,
            "hasGap": False,
            "canDeleteDeviceBlocks": False,
            "elapsedMs": round((perf_counter() - started_at) * 1000),
        }
        upsert_device_upload_session(
            db,
            upload_session_id=upload_session_id,
            operator_user_id=operator_user_id,
            data_status="empty",
            status="empty",
            data_count=0,
            raw_local_status=payload.get("rawLocalStatus") or payload.get("raw_local_status"),
            raw_frame_count=payload.get("rawFrameCount") or payload.get("raw_frame_count"),
            can_delete_device_blocks=False,
            request_snapshot={"inputCount": 0},
            response_snapshot=result,
        )
        if batch_id:
            result = save_device_upload_batch_receipt(
                db,
                operator_user_id=operator_user_id,
                batch_id=batch_id,
                request_hash=batch_request_hash,
                upload_session_id=upload_session_id,
                device_mac=device_mac,
                response_snapshot=result,
            )
        log_data_sync_phase("data_sync_empty", data_status="empty")
        return success(result, "没有可同步数据")

    binding_started_at = perf_counter()
    binding = resolve_active_upload_binding(db, operator_user_id, device_mac)
    log_data_sync_phase(
        "data_sync_binding_result",
        binding_started_at,
        ok=bool(binding.get("ok")),
        reason_code=binding.get("reasonCode"),
        data_user_id=binding.get("dataUserId"),
        binding_id=binding.get("bindingId"),
        binding_version=binding.get("bindingVersion"),
    )
    if not binding.get("ok"):
        result = {
            "uploadSessionId": upload_session_id,
            "success": False,
            "dataStatus": "failed",
            "coverageStatus": "missing",
            "reasonCode": binding.get("reasonCode"),
            "message": binding.get("message"),
            "inputCount": len(records),
            "count": 0,
            "healthCount": 0,
            "sleepCount": 0,
            "failCount": len(records),
            "canDeleteDeviceBlocks": False,
            "elapsedMs": round((perf_counter() - started_at) * 1000),
        }
        write_health_upload_exception(
            db,
            upload_session_id=upload_session_id,
            operator_user_id=operator_user_id,
            data_user_id=binding.get("dataUserId"),
            device_mac=device_mac,
            reason_code=binding.get("reasonCode") or "UPLOAD_BINDING_INVALID",
            message=binding.get("message") or "上传设备绑定无效",
            payload={"inputCount": len(records), "deviceMac": device_mac},
        )
        upsert_device_upload_session(
            db,
            upload_session_id=upload_session_id,
            operator_user_id=operator_user_id,
            data_user_id=binding.get("dataUserId"),
            binding_id=payload.get("bindingId") or payload.get("binding_id"),
            binding_version=payload.get("bindingVersion") or payload.get("binding_version"),
            device_mac=device_mac,
            protocol=payload.get("protocol"),
            status="data_failed",
            data_status="failed",
            raw_local_status=payload.get("rawLocalStatus") or payload.get("raw_local_status"),
            raw_frame_count=payload.get("rawFrameCount") or payload.get("raw_frame_count"),
            data_count=0,
            can_delete_device_blocks=False,
            reason_code=binding.get("reasonCode"),
            last_error=binding.get("message"),
            request_snapshot={"inputCount": len(records), "deviceMac": device_mac},
            response_snapshot=result,
        )
        log_data_sync_phase(
            "data_sync_binding_failed",
            reason_code=binding.get("reasonCode"),
            last_error=binding.get("message"),
            data_status="failed",
        )
        return error(result.get("message") or "上传设备绑定无效", code=409, data=result)
    target_user_id = int(binding["dataUserId"])
    resolved_device_mac = binding.get("deviceMac") or device_mac
    from app.services import sleep_publication
    def publication_baseline():
        rows=[dict(r) for r in db.execute(text('SELECT * FROM sleep_record WHERE user_id=:owner AND start_time>=:since'),{'owner':target_user_id,'since':datetime.now()-timedelta(days=30)}).mappings()]
        raw=[dict(r) for r in db.execute(text('SELECT id,device_mac,record_time,sleep_state,hrv,spo2 FROM health_raw WHERE user_id=:owner AND record_time>=:since'),{'owner':target_user_id,'since':datetime.now()-timedelta(days=30)}).mappings()]
        return rows,raw
    sleep_publication.begin(db,target_user_id,upload_session_id,publication_baseline)
    battery = payload.get("battery")
    raw_store_result = None
    if raw_frames:
        raw_started_at = perf_counter()
        log_data_sync_phase(
            "data_sync_raw_queue_start",
            data_user_id=target_user_id,
            resolved_device_mac=resolved_device_mac,
        )
        try:
            raw_store_result = health.enqueue_ring_history_raw_upload_job(
                db,
                target_user_id,
                resolved_device_mac,
                raw_frames,
                upload_session_id=upload_session_id,
                upload_user_id=operator_user_id,
                binding_id=binding.get("bindingId"),
                binding_version=str(binding.get("bindingVersion") or ""),
                protocol=payload.get("protocol") or binding.get("protocol"),
            )
            log_data_sync_phase(
                "data_sync_raw_queue_result",
                raw_started_at,
                data_user_id=target_user_id,
                resolved_device_mac=resolved_device_mac,
                raw_queued=bool(raw_store_result.get("rawQueued")),
                raw_job_id=raw_store_result.get("jobId"),
                raw_status=raw_store_result.get("rawStatus"),
                raw_frame_count=raw_store_result.get("rawFrameCount"),
                payload_hash=raw_store_result.get("payloadHash"),
            )
        except Exception as exc:
            db.rollback()
            raw_store_result = {
                "rawQueued": False,
                "rawFrameCount": len(raw_frames),
                "error": str(exc),
            }
            log_data_sync_phase(
                "data_sync_raw_queue_failed",
                raw_started_at,
                data_user_id=target_user_id,
                resolved_device_mac=resolved_device_mac,
                error_type=type(exc).__name__,
                last_error=str(exc),
                traceback=traceback.format_exc(limit=8),
            )

    records_started_at = perf_counter()
    log_data_sync_phase(
        "data_sync_records_start",
        data_user_id=target_user_id,
        resolved_device_mac=resolved_device_mac,
    )
    try:
        result = sync_ring_data_records(
            db,
            target_user_id,
            records,
            resolved_device_mac,
            battery,
            calculate_summary=False,
            phase_logger=log_data_sync_phase,
        )
    except Exception as exc:
        db.rollback()
        log_data_sync_phase(
            "data_sync_records_failed",
            records_started_at,
            data_user_id=target_user_id,
            resolved_device_mac=resolved_device_mac,
            error_type=type(exc).__name__,
            last_error=str(exc),
            traceback=traceback.format_exc(limit=8),
        )
        raise
    log_data_sync_phase(
        "data_sync_records_result",
        records_started_at,
        data_user_id=target_user_id,
        resolved_device_mac=resolved_device_mac,
        count=result.get("count"),
        health_count=result.get("healthCount"),
        sleep_count=result.get("sleepCount"),
        fail_count=result.get("failCount"),
        touched_dates=result.get("touchedDates"),
        sync_elapsed_ms=result.get("syncElapsedMs"),
        health_write_ms=result.get("healthWriteMs"),
        sleep_write_ms=result.get("sleepWriteMs"),
        device_update_ms=result.get("deviceUpdateMs"),
    )
    summary_dates = result.get("touchedDates") or []
    should_schedule_batch_summary = (
        bool(summary_dates)
        and not partial_upload
        and device_read_done
        and history_completed
        and not defer_summary_finalize
    )
    summary_inline = False
    if should_schedule_batch_summary:
        background_tasks.add_task(recalculate_sync_summaries_background, target_user_id, summary_dates)
    log_data_sync_phase(
        "data_sync_summary_scheduled",
        data_user_id=target_user_id,
        resolved_device_mac=resolved_device_mac,
        summary_dates=summary_dates,
        summary_inline=summary_inline,
        summary_scheduled=should_schedule_batch_summary,
        summary_skip_reason=(
            None
            if should_schedule_batch_summary
            else (
                "explicit-summary-finalize"
                if defer_summary_finalize
                else "partial-upload-await-final-batch"
            )
        ),
    )
    result["inputCount"] = len(records)
    result["summaryScheduled"] = should_schedule_batch_summary and not summary_inline
    result["summaryInline"] = summary_inline
    result["summarySkipped"] = not should_schedule_batch_summary
    success_count = int(result.get("count") or 0)
    fail_count = int(result.get("failCount") or 0)
    accepted_count = max(0, len(records) - fail_count)
    record_timestamps: list[int] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        parsed_record_time = parse_sync_record_time(
            record.get("recordTime")
            or record.get("record_time")
            or record.get("time")
            or record.get("timestamp")
        )
        if parsed_record_time:
            record_timestamps.append(int(parsed_record_time.timestamp()))
    has_gap = fail_count > 0 or accepted_count != len(records) or len(record_timestamps) != len(records)
    accepted_through = max(record_timestamps) if record_timestamps and not has_gap else None
    duplicate_count = int(result.get("healthDuplicateInputCount") or 0) + int(result.get("sleepDuplicateInputCount") or 0)
    duplicate_count += int(result.get("healthUpdatedCount") or 0) + int(result.get("sleepUpdatedCount") or 0)
    data_status = "done" if success_count > 0 and fail_count == 0 else ("partial" if success_count > 0 else "failed")
    if partial_upload and data_status == "done":
        data_status = "partial"
    coverage_status = requested_coverage_status or ("complete" if data_status == "done" else ("partial" if data_status == "partial" else "missing"))
    raw_local_status = str(payload.get("rawLocalStatus") or payload.get("raw_local_status") or "").strip().lower()
    if raw_local_status not in {"done", "none", "failed"}:
        raw_local_status = "none"
    try:
        raw_frame_count = int(
            (raw_store_result or {}).get("rawFrameCount")
            or payload.get("rawFrameCount")
            or payload.get("raw_frame_count")
            or 0
        )
    except (TypeError, ValueError):
        raw_frame_count = 0
    if raw_store_result:
        raw_durable = bool(raw_store_result.get("rawStored") or raw_store_result.get("rawQueued"))
        result["rawStored"] = bool(raw_store_result.get("rawStored"))
        result["rawQueued"] = bool(raw_store_result.get("rawQueued"))
        result["rawStatus"] = raw_store_result.get("rawStatus") or ("queued" if raw_store_result.get("rawQueued") else ("done" if raw_store_result.get("rawStored") else "failed"))
        result["rawJobId"] = raw_store_result.get("jobId")
        result["rawPayloadHash"] = raw_store_result.get("payloadHash")
        result["rawStoredCount"] = int(raw_store_result.get("rawStoredCount") or raw_store_result.get("storedCount") or 0)
        result["rawUpdatedCount"] = int(raw_store_result.get("rawUpdatedCount") or raw_store_result.get("updatedCount") or 0)
        result["rawSkippedCount"] = int(raw_store_result.get("rawSkippedCount") or raw_store_result.get("skippedCount") or 0)
        result["rawStoreError"] = raw_store_result.get("error")
        raw_local_status = "done" if raw_durable else "failed"
    can_delete_device_blocks = (not partial_upload) and device_read_done and history_completed and data_status == "done" and raw_local_status == "done"
    result["uploadSessionId"] = upload_session_id
    result["batchId"] = batch_id or None
    result["acceptedCount"] = accepted_count
    result["duplicateCount"] = max(0, duplicate_count)
    result["acceptedThrough"] = accepted_through
    result["hasGap"] = has_gap
    result["dataUserId"] = target_user_id
    result["deviceMac"] = resolved_device_mac
    result["deviceMacNorm"] = binding.get("deviceMacNorm")
    result["bindingId"] = binding.get("bindingId")
    result["bindingVersion"] = binding.get("bindingVersion")
    result["dataStatus"] = data_status
    result["coverageStatus"] = coverage_status
    result["deviceReadDone"] = device_read_done
    result["historyCompleted"] = history_completed
    result["partialUpload"] = partial_upload
    result["rawLocalStatus"] = raw_local_status
    result["rawFrameCount"] = raw_frame_count
    result["canDeleteDeviceBlocks"] = can_delete_device_blocks
    result["elapsedMs"] = round((perf_counter() - started_at) * 1000)
    try:
        publication_count=int(payload.get('publicationBatchCount') or 0)
        publication_index=int(payload.get('publicationBatchIndex',-1))
    except (ValueError,TypeError):publication_count,publication_index=0,-1
    # Older single-request clients have no batch manifest; explicit completion
    # flags permit one batch only when they are not deferring a later finalize.
    if not publication_count and history_completed and device_read_done and not partial_upload and not defer_summary_finalize:
        publication_count,publication_index=1,0
    sleep_publication.acknowledge(db,target_user_id,upload_session_id,publication_index,publication_count,
        history_completed and device_read_done and not partial_upload,not has_gap)
    if batch_id:
        result = save_device_upload_batch_receipt(
            db,
            operator_user_id=operator_user_id,
            batch_id=batch_id,
            request_hash=batch_request_hash,
            upload_session_id=upload_session_id,
            device_mac=resolved_device_mac,
            response_snapshot=result,
        )
    session_started_at = perf_counter()
    log_data_sync_phase(
        "data_sync_session_upsert_start",
        data_user_id=target_user_id,
        resolved_device_mac=resolved_device_mac,
        data_status=data_status,
        raw_local_status=raw_local_status,
        device_read_done=device_read_done,
        history_completed=history_completed,
        partial_upload=partial_upload,
        can_delete_device_blocks=can_delete_device_blocks,
    )
    try:
        upsert_device_upload_session(
            db,
            upload_session_id=upload_session_id,
            operator_user_id=operator_user_id,
            data_user_id=target_user_id,
            binding_id=binding.get("bindingId"),
            binding_version=binding.get("bindingVersion"),
            device_mac=resolved_device_mac,
            protocol=payload.get("protocol") or binding.get("protocol"),
            status="data_done" if data_status == "done" else f"data_{data_status}",
            data_status=data_status,
            raw_local_status=raw_local_status,
            raw_status=result.get("rawStatus") or payload.get("rawStatus") or payload.get("raw_status"),
            data_count=success_count,
            raw_frame_count=raw_frame_count,
            can_delete_device_blocks=can_delete_device_blocks,
            request_snapshot={
                "inputCount": len(records),
                "deviceMac": resolved_device_mac,
                "rawFrameCount": raw_frame_count,
                "rawLocalStatus": raw_local_status,
                "inlineRawFrameCount": len(raw_frames),
                "deviceReadDone": device_read_done,
                "historyCompleted": history_completed,
                "partialUpload": partial_upload,
                "coverageStatus": coverage_status,
                "batchId": batch_id or None,
            },
            response_snapshot=result,
        )
    except Exception as exc:
        db.rollback()
        log_data_sync_phase(
            "data_sync_session_upsert_failed",
            session_started_at,
            data_user_id=target_user_id,
            resolved_device_mac=resolved_device_mac,
            data_status=data_status,
            raw_local_status=raw_local_status,
            error_type=type(exc).__name__,
            last_error=str(exc),
            traceback=traceback.format_exc(limit=8),
        )
        raise
    log_data_sync_phase(
        "data_sync_session_upsert_result",
        session_started_at,
        data_user_id=target_user_id,
        resolved_device_mac=resolved_device_mac,
        data_status=data_status,
        raw_local_status=raw_local_status,
        device_read_done=device_read_done,
        history_completed=history_completed,
        partial_upload=partial_upload,
        can_delete_device_blocks=can_delete_device_blocks,
    )
    write_algorithm_log(
        "data_sync",
        user_id=target_user_id,
        device_mac=resolved_device_mac,
        upload_session_id=upload_session_id,
        input_count=len(records),
        elapsed_ms=result["elapsedMs"],
        count=result.get("count"),
        health_count=result.get("healthCount"),
        sleep_count=result.get("sleepCount"),
        fail_count=result.get("failCount"),
        touched_dates=result.get("touchedDates"),
        sync_elapsed_ms=result.get("syncElapsedMs"),
        health_write_ms=result.get("healthWriteMs"),
        sleep_write_ms=result.get("sleepWriteMs"),
        device_update_ms=result.get("deviceUpdateMs"),
        summary_ms=result.get("summaryMs"),
        summary_dates=result.get("summaryDates"),
        data_status=data_status,
        coverage_status=coverage_status,
        raw_local_status=raw_local_status,
        raw_frame_count=raw_frame_count,
        inline_raw_frame_count=len(raw_frames),
        device_read_done=device_read_done,
        history_completed=history_completed,
        partial_upload=partial_upload,
        raw_status=result.get("rawStatus"),
        raw_stored=result.get("rawStored"),
        raw_stored_count=result.get("rawStoredCount"),
        raw_updated_count=result.get("rawUpdatedCount"),
        raw_skipped_count=result.get("rawSkippedCount"),
        can_delete_device_blocks=can_delete_device_blocks,
    )
    log_data_sync_phase(
        "data_sync_finish",
        data_user_id=target_user_id,
        resolved_device_mac=resolved_device_mac,
        data_status=data_status,
        coverage_status=coverage_status,
        raw_local_status=raw_local_status,
        count=result.get("count"),
        health_count=result.get("healthCount"),
        sleep_count=result.get("sleepCount"),
        fail_count=result.get("failCount"),
        touched_dates=result.get("touchedDates"),
        sync_elapsed_ms=result.get("syncElapsedMs"),
        health_write_ms=result.get("healthWriteMs"),
        sleep_write_ms=result.get("sleepWriteMs"),
        device_update_ms=result.get("deviceUpdateMs"),
        summary_scheduled=result.get("summaryScheduled"),
        can_delete_device_blocks=can_delete_device_blocks,
    )
    return success(
        result,
        f"同步成功 {result['count']} 条，健康 {result['healthCount']} 条，睡眠 {result['sleepCount']} 条，失败 {result['failCount']} 条",
    )


@router.post("/data/sync/summary/finalize")
async def data_sync_summary_finalize(
    request: Request,
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
):
    started_at = perf_counter()
    operator_user_id = int(user["id"])
    payload = await request.json()
    requested_dates = payload.get("dates") or payload.get("summaryDates") or payload.get("summary_dates") or []
    if isinstance(requested_dates, str):
        requested_dates = [requested_dates]
    if not isinstance(requested_dates, list):
        requested_dates = []
    summary_dates: list[str] = []
    for value in requested_dates[:14]:
        try:
            parsed_date = date.fromisoformat(str(value).strip()[:10])
        except (TypeError, ValueError):
            continue
        normalized_date = parsed_date.isoformat()
        if normalized_date not in summary_dates:
            summary_dates.append(normalized_date)
    if not summary_dates:
        return error("缺少有效的汇总日期")

    device_mac = payload.get("deviceMac") or payload.get("device_mac")
    binding = resolve_active_upload_binding(db, operator_user_id, device_mac) if device_mac else {"ok": True, "dataUserId": operator_user_id}
    if not binding.get("ok"):
        return error(binding.get("message") or "上传设备绑定无效")
    target_user_id = int(binding.get("dataUserId") or operator_user_id)
    summary_results = await asyncio.to_thread(recalculate_sync_summaries, target_user_id, summary_dates)
    failed_dates = [item for item in summary_results if item.get("error")]
    summary_ready = not failed_dates and len(summary_results) == len(summary_dates)
    result = {
        "uploadSessionId": payload.get("uploadSessionId") or payload.get("upload_session_id"),
        "summaryReady": summary_ready,
        "summaryDates": summary_dates,
        "summaryResults": summary_results,
        "elapsedMs": round((perf_counter() - started_at) * 1000),
    }
    write_algorithm_log(
        "data_sync_summary_finalize",
        operator_user_id=operator_user_id,
        data_user_id=target_user_id,
        device_mac=device_mac,
        summary_ready=summary_ready,
        summary_dates=summary_dates,
        elapsed_ms=result["elapsedMs"],
    )
    return success(result, "汇总完成" if summary_ready else "部分汇总失败")


@router.get("/data/vitalSign")
def data_vital_sign(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    return localized_success(build_vital_sign_payload(db, user_id, date_from_request(request)))


@router.get("/data/balanceScore")
def data_balance_score(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    date_value = date_from_request(request)
    summary = daily_summary(db, user_id, date_value) or {}
    records = sleep_records(db, user_id, date_value)
    sleep_score = upstream_sleep_page_score(db,user_id,date_value)[0]
    activity_score = summary.get("motionScore")
    relax_score = summary.get("stressScore")
    vital_scores = [summary.get("heartRateScore"), summary.get("spo2Score"), summary.get("temperatureScore"), summary.get("hrvScore")]
    vital_scores = [item for item in vital_scores if item is not None]
    vital_score = round(sum(vital_scores) / len(vital_scores)) if vital_scores else None
    score_parts = [item for item in (sleep_score, activity_score, relax_score, vital_score) if item is not None]
    return localized_success({
        "overallScore": round(sum(score_parts) / len(score_parts)) if score_parts else summary.get("healthScore"),
        "activityScore": round(activity_score) if activity_score is not None else None,
        "relaxScore": round(relax_score) if relax_score is not None else None,
        "vitalSignScore": round(vital_score) if vital_score is not None else None,
        "healthScore": summary.get("healthScore"),
        "healthLevel": summary.get("healthLevel"),
        "motionScore": summary.get("motionScore"),
        "sleepScore": sleep_score,
        "heartRateScore": summary.get("heartRateScore"),
        "spo2Score": summary.get("spo2Score"),
        "stressScore": summary.get("stressScore"),
        "algorithm": {},
        "summary": summary,
    })


@router.get("/health/index")
def health_index(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return localized_success(health_index_payload(db, int(user["id"])))


@router.get("/health/report")
def health_report(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return localized_success(health_report_payload(db, user, request))


def l3_clamp_score(value: float | int | None, fallback: int = 68) -> int:
    if value is None:
        return fallback
    try:
        return max(0, min(100, round(float(value))))
    except (TypeError, ValueError):
        return fallback


def l3_summary_value(summary: dict, *keys: str, default: float | int | None = None):
    for key in keys:
        value = summary.get(key)
        if value is not None:
            return value
    return default


def l3_score_spo2(value) -> int | None:
    if not value:
        return None
    return l3_clamp_score((float(value) - 90) * 10)


def l3_score_heart_rate(value) -> int | None:
    if not value:
        return None
    return l3_clamp_score(100 - abs(float(value) - 72) * 1.4)


def l3_score_hrv(value) -> int | None:
    if not value:
        return None
    return l3_clamp_score(float(value) * 1.4)


def l3_score_stress(value) -> int | None:
    if not value:
        return None
    return l3_clamp_score(100 - float(value))


def l3_avg(values: list[int | None], fallback: int) -> int:
    valid = [value for value in values if value is not None and value > 0]
    return l3_clamp_score(sum(valid) / len(valid), fallback) if valid else fallback


def growth_girlfriend_context_payload(db: Session, user_id: int) -> dict:
    summary = daily_summary(db, user_id, date.today().isoformat()) or {}
    health_score = l3_clamp_score(l3_summary_value(summary, "healthScore", "health_score"), 68)
    heart_rate = l3_summary_value(summary, "heartRateAvg", "heart_rate_avg")
    spo2 = l3_summary_value(summary, "spo2Avg", "spo2_avg")
    hrv = l3_summary_value(summary, "hrvAvg", "hrv_avg")
    stress = l3_summary_value(summary, "stressAvg", "stress_avg")
    steps = l3_summary_value(summary, "stepCount", "steps", "step_count", default=0)
    sleep_minutes = l3_summary_value(summary, "sleepTotalTime", "sleepTotalMinutes", "sleep_total_time", default=0)
    motion_score = l3_summary_value(summary, "motionScore", "motion_score")

    fallback_health = l3_avg([
        l3_score_heart_rate(heart_rate),
        l3_score_spo2(spo2),
        l3_score_hrv(hrv),
        l3_score_stress(stress),
    ], 68)
    beauty_score = l3_clamp_score(82 - float(stress or 0) * 0.35 + min(float(hrv or 0), 80) * 0.12, 74) if stress or hrv else 74
    step_score = min(100, float(steps or 0) / 80)
    sleep_score = min(100, float(sleep_minutes or 0) / 4.8) if sleep_minutes else 60
    growth_score = l3_clamp_score((float(motion_score) if motion_score else step_score * 0.65 + sleep_score * 0.35), 61)

    return {
        "scores": {
            "health": health_score or fallback_health,
            "beauty": beauty_score,
            "growth": growth_score,
        },
        "metrics": {
            "heartRate": rounded_metric(heart_rate) or 0,
            "spo2": rounded_metric(spo2) or 0,
            "hrv": rounded_metric(hrv) or 0,
            "stress": stress,
            "steps": steps,
            "sleepMinutes": sleep_minutes,
        },
        "pet": {
            "name": "小轻",
            "mood": "温柔提醒中",
            "fixed": True,
        },
        "answer": {
            "text": "你今天适合先轻一点：上午处理低压力任务，出门前简单提气色；如果下午恢复感变好，再进入重点准备。",
            "basis": ["今日健康数据", "压力/HRV", "久坐与运动"],
            "confidence": "medium",
        },
        "model": {
            "provider": "volcengine_doubao",
            "status": "pending_key",
        },
        "conversation": ai_growth.recent_messages(db, user_id),
    }


@router.get("/health/growthGirlfriend/context")
def growth_girlfriend_context(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(growth_girlfriend_context_payload(db, int(user["id"])))


@router.post("/health/growthGirlfriend/chat")
async def growth_girlfriend_chat(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    question = str(payload.get("question") or payload.get("text") or "").strip()
    context = growth_girlfriend_context_payload(db, int(user["id"]))
    if not question:
        return success(context["answer"])
    try:
        ai_result = ai_growth.chat(question, context)
    except ai_growth.GrowthAIError as exc:
        ai_result = {
            "text": "今天先别硬撑，优先完成低压力任务；状态回升后再处理重点事项。",
            "provider": "fallback",
            "model": "local-rule",
            "status": "provider_error",
            "error": str(exc),
        }
    ai_growth.save_message(
        db,
        int(user["id"]),
        question,
        ai_result["text"],
        ai_result.get("provider"),
        ai_result.get("model"),
        ai_result.get("status"),
    )
    return success({
        "text": ai_result["text"],
        "basis": context["answer"]["basis"],
        "confidence": context["answer"]["confidence"],
        "provider": ai_result.get("provider"),
        "model": ai_result.get("model"),
        "modelStatus": ai_result.get("status"),
        "usage": ai_result.get("rawUsage"),
        "error": ai_result.get("error"),
    })


@router.post("/health/growthGirlfriend/asr")
async def growth_girlfriend_asr(request: Request, file: UploadFile, _user: dict = Depends(app_user)):
    content = b""
    file_url = ""
    try:
        content = await file.read()
        suffix = Path(file.filename or "audio.mp3").suffix or ".mp3"
        audio_dir = Path("uploads/app/growth-girlfriend/asr")
        audio_dir.mkdir(parents=True, exist_ok=True)
        audio_path = audio_dir / f"{uuid4().hex}{suffix}"
        audio_path.write_bytes(content)
        public_base = (settings.app_public_base_url.strip() or str(request.base_url)).rstrip("/")
        file_url = f"{public_base}/app/files/growth-girlfriend/asr/{audio_path.name}"
        write_algorithm_log("growth_girlfriend_asr_uploaded", file_size=len(content), file_url=file_url)
        started_at = perf_counter()
        result = ai_growth.transcribe_audio_file(audio_path.resolve())
        write_algorithm_log(
            "growth_girlfriend_asr_result",
            elapsed_ms=int((perf_counter() - started_at) * 1000),
            file_size=len(content),
            file_url=file_url,
            status=result.get("status"),
            message=result.get("message"),
            text_length=len(result.get("text") or ""),
        )
        result["fileUrl"] = file_url
        result["fileSize"] = len(content)
        return success(result)
    except ai_growth.GrowthAIError as exc:
        return success({
            "text": "",
            "provider": "aliyun-dashscope",
            "model": settings.ali_asr_model,
            "status": "error",
            "message": str(exc),
            "fileUrl": file_url,
            "fileSize": len(content),
        })
    except Exception as exc:
        write_algorithm_log("growth_girlfriend_asr_error", file_size=len(content), file_url=file_url, error=str(exc))
        return success({
            "text": "",
            "provider": "aliyun-dashscope",
            "model": settings.ali_asr_model,
            "status": "error",
            "message": f"ASR 服务异常: {str(exc)[:300]}",
            "fileUrl": file_url,
            "fileSize": len(content),
        })


@router.get("/health/growthGirlfriend/asr/ping")
def growth_girlfriend_asr_ping():
    return success({
        "status": "ok",
        "provider": "aliyun-dashscope",
        "model": settings.ali_asr_model,
        "appPublicBaseUrl": settings.app_public_base_url,
    })


@router.post("/health/growthGirlfriend/tts")
async def growth_girlfriend_tts(request: Request, _user: dict = Depends(app_user)):
    payload = await request.json()
    text_value = str(payload.get("text") or "").strip()
    if not text_value:
        return success({"audioBase64": "", "status": "empty_text"})
    try:
        return success(ai_growth.synthesize_speech(text_value))
    except ai_growth.GrowthAIError as exc:
        return success({
            "audioBase64": "",
            "audioUrl": "",
            "provider": "aliyun-dashscope",
            "model": settings.ali_tts_model,
            "status": "error",
            "message": str(exc),
        })


@router.get("/health/sleep/preparation")
def health_sleep_preparation(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    current_start, current_end, current, previous = weekly_context(db, user_id)
    current_score = avg_value(current, "sleepScore")
    prev_score = avg_value(previous, "sleepScore")
    return localized_success({
        "overview": overview_payload(current_score, prev_score, current_start, current_end),
        "trendChart": weekly_trend(db, user_id, lambda items: int(round(avg_value(items, "sleepScore") or 0)) if avg_value(items, "sleepScore") is not None else None),
        "heartRateChange": {"currentValue": int(round(avg_value(current, "heartRateAvg") or 0)), "currentDirection": "保持不变", "avgValue": int(round(avg_value(previous, "heartRateAvg") or 0)), "avgDirection": "保持不变"},
        "hrvChange": {"currentValue": int(round(avg_value(current, "hrvAvg") or 0)), "currentDirection": "保持不变", "avgValue": int(round(avg_value(previous, "hrvAvg") or 0)), "avgDirection": "保持不变"},
    })
    summaries = recent_summaries(db, int(user["id"]))
    current = (summaries[0] if summaries else {}).get("sleepScore")
    return localized_success({
        "overview": overview_payload(current),
        "trendChart": trend_chart(summaries, "sleepScore"),
        "heartRateChange": {"currentValue": 0, "currentDirection": "保持不变", "avgValue": 0, "avgDirection": "保持不变"},
        "hrvChange": {"currentValue": 0, "currentDirection": "保持不变", "avgValue": 0, "avgDirection": "保持不变"},
    })


@router.get("/health/sleep/rhythm")
def health_sleep_rhythm(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    current_start, current_end, _current, _previous = weekly_context(db, user_id)
    current_score = sleep_rhythm_score(sleep_records_between(db, user_id, current_start, current_end, require_start=True))
    prev_score = sleep_rhythm_score(sleep_records_between(db, user_id, current_start - timedelta(weeks=4), current_start - timedelta(days=1), require_start=True))
    trend_items = []
    regularity_chart = []
    for start, end in week_ranges(current_start):
        records = sleep_records_between(db, user_id, start, end, require_start=True)
        score = sleep_rhythm_score(records)
        starts = [item.get("startTime") for item in records if sleep_type_key(item.get("type")) not in {"INVALID", "AWAKE", "NAP"} and isinstance(item.get("startTime"), datetime)]
        avg_minutes = int(sum(item.hour * 60 + item.minute for item in starts) / len(starts)) if starts else 0
        trend_items.append({"weekLabel": week_label(start), "score": score, "value": score, "level": score_level(score or 0)})
        regularity_chart.append({"weekLabel": week_label(start), "avgSleepTime": avg_minutes})
    return localized_success({
        "overview": overview_payload(current_score, prev_score, current_start, current_end),
        "trendChart": trend_items,
        "regularityChart": regularity_chart,
    })
    summaries = recent_summaries(db, int(user["id"]))
    current = (summaries[0] if summaries else {}).get("sleepScore")
    return localized_success({
        "overview": overview_payload(current),
        "trendChart": trend_chart(summaries, "sleepScore"),
        "regularityChart": [{"weekLabel": item["weekLabel"], "avgSleepTime": 0} for item in trend_chart(summaries, "sleepScore")],
    })


@router.get("/health/sleep/recovery")
def health_sleep_recovery(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    current_start, current_end, current, previous = weekly_context(db, user_id)
    current_score = recovery_score(current)
    prev_score = recovery_score(previous)
    avg_minutes = int(round(avg_value(current, "sleepTotalTime") or 0))
    return localized_success({
        "overview": overview_payload(current_score, prev_score, current_start, current_end),
        "trendChart": weekly_trend(db, user_id, recovery_score),
        "durationChart": [{"weekLabel": week_label(start), "hours": round((avg_value(summaries_between(db, user_id, start, end), "sleepTotalTime") or 0) / 60, 1)} for start, end in week_ranges(current_start)],
        "avgDuration": duration_text(avg_minutes),
        "durationLevel": duration_level(avg_minutes),
        "recoveryRatio": recovery_ratio(current) or 0,
    })
    summaries = recent_summaries(db, int(user["id"]))
    current_item = summaries[0] if summaries else {}
    current = current_item.get("sleepScore")
    minutes = int(current_item.get("sleepTotalTime") or 0)
    return localized_success({
        "overview": overview_payload(current),
        "trendChart": trend_chart(summaries, "sleepScore"),
        "durationChart": [{"weekLabel": str(item.get("recordDate") or "")[5:10], "hours": round((item.get("sleepTotalTime") or 0) / 60, 1)} for item in reversed(summaries)],
        "avgDuration": f"{minutes // 60}小时{minutes % 60}分钟",
        "durationLevel": "充足" if minutes >= 420 else "不足",
        "recoveryRatio": 0,
    })


@router.get("/health/sleep/activation")
def health_sleep_activation(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    current_start, current_end, current, previous = weekly_context(db, user_id)
    current_score = avg_value(current, "sleepScore")
    prev_score = avg_value(previous, "sleepScore")
    return localized_success({
        "overview": overview_payload(current_score, prev_score, current_start, current_end),
        "trendChart": weekly_trend(db, user_id, lambda items: int(round(avg_value(items, "sleepScore") or 0)) if avg_value(items, "sleepScore") is not None else None),
        "activation": current_score,
        "level": score_level(int(current_score or 0)),
    })
    summaries = recent_summaries(db, int(user["id"]))
    current = (summaries[0] if summaries else {}).get("sleepScore")
    return localized_success({
        "overview": overview_payload(current),
        "trendChart": trend_chart(summaries, "sleepScore"),
    })


@router.get("/health/activity/sedentary")
def health_activity_sedentary(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    current_start, current_end, current, previous = weekly_context(db, user_id)
    current_score = sedentary_score(current)
    prev_score = sedentary_score(previous)
    avg_steps = int(round(avg_value(current, "totalSteps") or 0))
    avg_active = avg_value(current, "activeTime") or 0
    activity_level = round(1.2 + min(avg_steps / 10000, 0.5) + min(avg_active / 60, 0.7), 1) if current else 0
    return localized_success({
        "overview": overview_payload(current_score, prev_score, current_start, current_end),
        "trendChart": weekly_trend(db, user_id, sedentary_score),
        "stepChart": [{"weekLabel": week_label(start), "steps": int(round(avg_value(summaries_between(db, user_id, start, end), "totalSteps") or 0))} for start, end in week_ranges(current_start)],
        "avgSteps": avg_steps,
        "stepsLevel": "充足" if avg_steps >= 10000 else ("正常" if avg_steps >= 6000 else "不足"),
        "activityLevel": activity_level,
        "activeMinutes": int(round(avg_active)),
        "standingHours": 0,
        "riskScore": 100 - current_score if current_score is not None else None,
        "riskLevel": score_level(int(current_score or 0)),
        "avgDailySedentaryHours": 0,
        "maxConsecutiveHours": 0,
    })
    summaries = recent_summaries(db, int(user["id"]))
    current_item = summaries[0] if summaries else {}
    current = int(current_item.get("motionScore") or 0)
    return localized_success({
        "overview": overview_payload(current),
        "trendChart": trend_chart(summaries, "motionScore"),
        "stepChart": [{"weekLabel": str(item.get("recordDate") or "")[5:10], "steps": int(item.get("totalSteps") or 0)} for item in reversed(summaries)],
        "avgSteps": int(sum(int(item.get("totalSteps") or 0) for item in summaries) / len(summaries)) if summaries else 0,
        "stepsLevel": "充足" if int(current_item.get("totalSteps") or 0) >= 8000 else "不足",
        "activityLevel": 0,
        "activeMinutes": int(current_item.get("activeTime") or 0),
        "standingHours": 0,
    })


@router.get("/health/activity/intensity")
def health_activity_intensity(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    current_start, current_end, current, previous = weekly_context(db, user_id)
    current_score = intensity_score(current)
    prev_score = intensity_score(previous)
    total_minutes = sum(int(item.get("activeTime") or 0) for item in current)
    expected = max(len(current), 1) * 30
    if total_minutes >= expected * 1.5:
        intensity_level = "偏高"
    elif total_minutes >= expected * 0.8:
        intensity_level = "正常"
    else:
        intensity_level = "偏低"
    return localized_success({
        "overview": overview_payload(current_score, prev_score, current_start, current_end),
        "trendChart": weekly_trend(db, user_id, intensity_score),
        "durationChart": [{"weekLabel": week_label(start), "minutes": sum(int(item.get("activeTime") or 0) for item in summaries_between(db, user_id, start, end))} for start, end in week_ranges(current_start)],
        "totalMinutes": total_minutes,
        "intensityLevel": intensity_level,
        "riskScore": 100 - current_score if current_score is not None else None,
        "riskLevel": score_level(int(current_score or 0)),
        "riskType": intensity_level,
        "avgDailySteps": avg_value(current, "totalSteps"),
        "highIntensityDays": sum(1 for item in current if int(item.get("activeTime") or 0) >= 30),
        "lowActivityDays": sum(1 for item in current if int(item.get("activeTime") or 0) < 15),
    })
    summaries = recent_summaries(db, int(user["id"]))
    current_item = summaries[0] if summaries else {}
    current = int(current_item.get("motionScore") or 0)
    total_minutes = int(current_item.get("activeTime") or 0)
    return localized_success({
        "overview": overview_payload(current),
        "trendChart": trend_chart(summaries, "motionScore"),
        "durationChart": [{"weekLabel": str(item.get("recordDate") or "")[5:10], "minutes": int(item.get("activeTime") or 0)} for item in reversed(summaries)],
        "totalMinutes": total_minutes,
        "intensityLevel": "正常负荷" if total_minutes >= 30 else "轻度负荷",
    })


@router.get("/health/activity/regularity")
def health_activity_regularity(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    current_start, current_end, current, previous = weekly_context(db, user_id)
    current_score = regularity_score(current)
    prev_score = regularity_score(previous)
    avg_active = avg_value(current, "activeTime", positive=False)
    balance_index = round(max(0, min(2, (avg_active or 0) / 30)), 2) if avg_active is not None else 0
    if balance_index >= 1.2:
        balance_level = "偏高"
    elif balance_index >= 0.7:
        balance_level = "正常"
    else:
        balance_level = "偏低"
    five_week = summaries_between(db, user_id, current_start - timedelta(weeks=4), current_end)
    return localized_success({
        "overview": overview_payload(current_score, prev_score, current_start, current_end),
        "trendChart": weekly_trend(db, user_id, regularity_score),
        "balanceChart": [{"weekLabel": week_label(start), "index": round(max(0, min(2, (avg_value(summaries_between(db, user_id, start, end), "activeTime", positive=False) or 0) / 30)), 2)} for start, end in week_ranges(current_start)],
        "balanceIndex": balance_index,
        "balanceLevel": balance_level,
        "midHighDays": sum(1 for item in five_week if int(item.get("activeTime") or 0) >= 30),
        "regularityScore": current_score,
        "regularityLevel": score_level(int(current_score or 0)),
        "avgWeeklyFrequency": sum(1 for item in five_week if int(item.get("activeTime") or 0) >= 30),
        "avgWeeklyDuration": avg_active or 0,
    })
    summaries = recent_summaries(db, int(user["id"]))
    current = int((summaries[0] if summaries else {}).get("motionScore") or 0)
    return localized_success({
        "overview": overview_payload(current),
        "trendChart": trend_chart(summaries, "motionScore"),
        "balanceChart": [{"weekLabel": str(item.get("recordDate") or "")[5:10], "index": int(item.get("motionScore") or 0)} for item in reversed(summaries)],
        "balanceIndex": current,
        "balanceLevel": "正常负荷" if current >= 60 else "轻度负荷",
        "midHighDays": sum(1 for item in summaries if int(item.get("activeTime") or 0) >= 30),
    })


@router.get("/data/heartRate/heartRateDetail")
@router.get("/data/sleep/heartRateDetail")
def heart_rate_detail(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    if "/data/sleep/" in str(request.url.path):
        return localized_success(sleep_metric_detail_response(db, int(user["id"]), date_from_request(request), "heart_rate", "heartRateScore", "heartRateAvg"))
    return localized_success(data_detail_response(db, int(user["id"]), date_from_request(request), "heart_rate", "heartRateScore", "heartRateAvg", period_type=request.query_params.get("type") or "day"))


@router.get("/data/hrv/hrvDetail")
@router.get("/data/sleep/hrvDetail")
def hrv_detail(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    if "/data/sleep/" in str(request.url.path):
        return localized_success(sleep_metric_detail_response(db, int(user["id"]), date_from_request(request), "hrv", "hrvScore", "hrvAvg"))
    return localized_success(data_detail_response(db, int(user["id"]), date_from_request(request), "hrv", "hrvScore", "hrvAvg", period_type=request.query_params.get("type") or "day"))


@router.get("/data/bloodOxygen/bloodOxygenDetail")
@router.get("/data/sleep/bloodOxygenDetail")
def blood_oxygen_detail(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    if "/data/sleep/" in str(request.url.path):
        return localized_success(sleep_metric_detail_response(db, int(user["id"]), date_from_request(request), "spo2", "spo2Score", "spo2Avg"))
    return localized_success(data_detail_response(db, int(user["id"]), date_from_request(request), "spo2", "spo2Score", "spo2Avg", period_type=request.query_params.get("type") or "day"))


@router.get("/data/bodyTemperature/bodyTemperatureDetail")
def body_temperature_detail(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return localized_success(data_detail_response(db, int(user["id"]), date_from_request(request), "temperature", "temperatureScore", "temperatureAvg", period_type=request.query_params.get("type") or "day"))


@router.get("/data/stress/stressDetail")
def stress_detail(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    date_value = date_from_request(request)
    rows = stress_records(db, user_id, date_value, include_hrv_only=True)
    values = [value for row in rows for value in [stress_value_from_row(row)] if value is not None]
    hrv_values = [int(row_mapping(row).get("hrv") or 0) for row in rows if row_mapping(row).get("hrv")]
    hrv_display = (
        hrv_real_display_meta()
        if hrv_values
        else build_hrv_proxy_display(
            db,
            user_id,
            date_value,
            context="day",
            allow_sparse_pressure=True,
        )
    )
    if not hrv_values and hrv_display.get("displayMode") != "proxy":
        summary = daily_summary(db, user_id, date_value) or {}
        summary_bpm = valid_range(
            summary.get("heartRateAvg") or summary.get("heart_rate_avg") or summary.get("heartRate"),
            40,
            180,
        )
        if summary_bpm is not None:
            if summary_bpm >= 90:
                status_text = "波动较大"
            elif summary_bpm >= 78:
                status_text = "略有波动"
            else:
                status_text = "平稳"
            hrv_display = {
                "displayMode": "proxy",
                "hrvSource": "daily_heart_rate_pressure_proxy",
                "proxyMs": None,
                "proxyQuality": 20,
                "statusText": status_text,
                "tips": "基于平均心率趋势估算，仅供参考",
                "emptyReason": "",
                "algorithmVersion": f"{HRV_PROXY_ALGORITHM_VERSION}_average_pressure_v1",
                "validBpmCount": 1,
                "proxyWindowCount": 0,
                "averageBpm": int(round(summary_bpm)),
                "sparseEstimate": True,
            }
    proxy_rows = pressure_proxy_records(db, user_id, date_value) if not values else []
    display_rows = rows if values else proxy_rows
    display_values = values or [
        value for row in proxy_rows for value in [stress_value_from_row(row)] if value is not None
    ]
    display_hrv_values = hrv_values or [
        int(row_mapping(row).get("hrv") or 0) for row in proxy_rows if row_mapping(row).get("hrv")
    ]
    proxy_pressure_display = bool(proxy_rows) and not values
    avg_value = int(round(sum(display_values) / len(display_values))) if display_values else 0
    algorithm = (
        stress_algorithm_response(rows, {"source": "stressDetail", "userId": user_id, "date": date_value})
        if values
        else {}
    )
    stress_emotion = stress_emotion_from_algorithm(algorithm) if values else ""
    return localized_success({
        "stressValue": avg_value,
        "stressLevel": stress_level(avg_value) if display_values else "",
        "stressEmotion": stress_emotion,
        "emotion": stress_emotion,
        "stressChart": stress_chart(display_rows),
        "stressRange": f"{min(display_values)}-{max(display_values)}" if display_values else "0-0",
        "avgStressValue": avg_value,
        "latestHrvValue": display_hrv_values[-1] if display_hrv_values else 0,
        "dailyAvgHrvValue": int(sum(display_hrv_values) / len(display_hrv_values)) if display_hrv_values else 0,
        "stressRatio": score_from_result(algorithm, "stressRatio", "avgStressLevel"),
        "highStressRatio": score_from_result(algorithm, "highStressRatio"),
        "highStressDays": score_from_result(algorithm, "highStressDays"),
        "algorithm": algorithm,
        "hrvDisplay": hrv_display,
        "pressureDisplayMode": "proxy" if proxy_pressure_display else ("real" if values else "empty"),
        "pressureStatusText": hrv_display.get("statusText", "") if proxy_pressure_display else "",
        "pressureTips": hrv_display.get("tips", "") if proxy_pressure_display else "",
        "pressureSource": hrv_display.get("hrvSource", "none") if proxy_pressure_display else ("stress" if values else "none"),
        "proxyQuality": hrv_display.get("proxyQuality", 0) if proxy_pressure_display else 0,
    })


@router.get("/data/stress/stressProportion")
def stress_proportion(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    date_value = date_from_request(request)
    rows = stress_records(db, user_id, date_value, include_hrv_only=True)
    values = [value for row in rows for value in [stress_value_from_row(row)] if value is not None]
    proxy_rows = pressure_proxy_records(db, user_id, date_value) if not values else []
    display_rows = rows if values else proxy_rows
    if not display_rows:
        return localized_success({"stressDuration": [], "stressProportionChart": []})
    counts = stress_counts(display_rows)
    total = sum(counts.values())
    labels = ["放松", "正常", "中等", "偏高"]
    return localized_success({
        "stressDuration": [{"time": label, "value": str(counts[label])} for label in labels],
        "stressProportionChart": [
            {"time": label, "value": str(round((counts[label] / total) * 100) if total else 0)}
            for label in labels
        ],
        "pressureDisplayMode": "proxy" if proxy_rows else "real",
    })


@router.get("/data/stress/stressSummary")
def stress_summary(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    date_value = date_from_request(request)
    today_rows = stress_records(db, user_id, date_value, include_hrv_only=True)
    week_rows = stress_records(db, user_id, date_value, days=7, include_hrv_only=True)
    today_values = [value for row in today_rows for value in [stress_value_from_row(row)] if value is not None]
    week_values = [value for row in week_rows for value in [stress_value_from_row(row)] if value is not None]
    today_proxy_rows = pressure_proxy_records(db, user_id, date_value) if not today_values else []
    week_proxy_rows = pressure_proxy_records(db, user_id, date_value, days=7) if not week_values else []
    today_display_rows = today_rows if today_values else today_proxy_rows
    if week_values:
        week_display_rows = list(week_rows) + list(today_proxy_rows)
    else:
        week_display_rows = week_proxy_rows
    today_display_values = today_values or [
        value for row in today_proxy_rows for value in [stress_value_from_row(row)] if value is not None
    ]
    week_display_values = [
        value for row in week_display_rows for value in [stress_value_from_row(row)] if value is not None
    ]
    counts = stress_counts(today_display_rows)
    algorithm = (
        stress_algorithm_response(today_rows, {"source": "stressSummary", "userId": user_id, "date": date_value})
        if today_values
        else {}
    )
    stress_emotion = stress_emotion_from_algorithm(algorithm) if today_values else ""
    return localized_success({
        "todayStressChart": stress_chart(today_display_rows),
        "weekStressChart": stress_chart(week_display_rows, "%m-%d"),
        "todayStressScore": int(sum(today_display_values) / len(today_display_values)) if today_display_values else 0,
        "weekAvgStressScore": int(sum(week_display_values) / len(week_display_values)) if week_display_values else 0,
        "relaxDuration": counts["放松"],
        "normalDuration": counts["正常"],
        "moderateStressDuration": counts["中等"],
        "highStressDuration": counts["偏高"],
        "stressEmotion": stress_emotion,
        "emotion": stress_emotion,
        "algorithm": algorithm,
        "pressureDisplayMode": "proxy" if today_proxy_rows else ("real" if today_values else "empty"),
    })


@router.get("/data/motion/motionOverview")
def motion_overview(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    date_value = date_from_request(request)
    summary = daily_summary(db, user_id, date_value) or {}
    targets = user_goal_targets(db, user_id)
    activity = health.daily_activity_steps(db, user_id, date_value)
    return success({
        "step": summary_steps_or_raw(db, user_id, date_value, summary),
        "calorie": round(activity["total"] * 0.04) if activity["has_rw"] else round(float(summary.get("totalCalorie") or 0)),
        "calorieUnit": CALORIE_UNIT,
        "motionTime": int(summary.get("activeTime") or 0),
        **targets,
    })


@router.get("/data/motion/motionCalorie")
def motion_calorie(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    date_value = date_from_request(request)
    summary = daily_summary(db, user_id, date_value) or {}
    total_calorie = round(float(summary.get("totalCalorie") or 0))
    activity = health.daily_activity_steps(db, user_id, date_value)
    if activity["has_rw"]:
        total_calorie = round(activity["total"] * 0.04)
    targets = user_goal_targets(db, user_id)
    return success({
        "totalCalorie": total_calorie,
        "calorieUnit": CALORIE_UNIT,
        "targetCalorie": targets["targetCalorie"],
        "motionCalorie": total_calorie,
        "basalCalorie": 0,
        "motionCalorieChart": activity["calories"],
        "motionCalorieSource": "steps_estimate",
        "basalCalorieChart": [],
    })


@router.get("/data/motion/motionIntensity")
def motion_intensity(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    owner=int(user['id']);day=request_date_or_today(request).isoformat()
    from app.services.activity_signal import native_activity_points
    native=native_activity_points(db,owner,day)
    timeline=native  # Only provenance-verified sleep-cycle activity counters.
    raw_scale=True
    counts=motion_intensity_counts(db,owner,day) if not raw_scale else dict(inactive=0,low=0,moderate=0,high=0)
    total = sum(counts.values())
    labels = [
        ("inactive", "静息"),
        ("low", "低强度"),
        ("moderate", "中等强度"),
        ("high", "高强度"),
    ]
    return success({
        "motionChart": [{"time": coerce_datetime(row.get('recordTime')).strftime('%H:%M'),
                         "value": float(row['value']) if raw_scale else round(min(3,max(0,float(row['value'])))*100/3,2)}
                        for row in timeline if coerce_datetime(row.get('recordTime')) is not None],
        "motionChartType": "time_series",
        "motionIntensityScale": 255 if raw_scale else 100,
        "motionValueMode": "device_raw" if raw_scale else "classified",
        "motionClassificationAvailable": not raw_scale,
        "motionSource": "native_history_frame" if native else "health_raw",
        "motionRatioChart": [
            {"time": label, "value": str(round((counts[key] / total) * 100) if total else 0)}
            for key, label in labels
        ] if not raw_scale else [],
        "inactiveDuration": counts["inactive"],
        "lowIntensityDuration": counts["low"],
        "moderateIntensityDuration": counts["moderate"],
        "highIntensityDuration": counts["high"],
    })


@router.get("/data/motion/motionDetail")
def motion_detail(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    date_value = date_from_request(request)
    summary = daily_summary(db, user_id, date_value) or {}
    step = summary_steps_or_raw(db, user_id, date_value, summary)
    calorie = round(float(summary.get("totalCalorie") or 0))
    distance = float(summary.get("totalDistance") or 0)
    step_chart = raw_points(db, user_id, date_value, "step_count")
    targets = user_goal_targets(db, user_id)
    return success({
        "calorie": calorie,
        "calorieUnit": CALORIE_UNIT,
        "targetCalorie": targets["targetCalorie"],
        "calorieChart": step_chart,
        "step": step,
        "targetStep": targets["targetStep"],
        "stepChart": step_chart,
        "distance": str(round(distance, 2)),
        "distanceChart": step_chart,
    })


@router.get("/data/motion/motionSummary")
def motion_summary(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    date_value = date_from_request(request)
    summary = daily_summary(db, user_id, date_value) or {}
    yesterday_value = None
    if date_value:
        try:
            yesterday_value = (datetime.strptime(date_value, "%Y-%m-%d").date() - timedelta(days=1)).isoformat()
        except ValueError:
            yesterday_value = None
    yesterday_summary = daily_summary(db, user_id, yesterday_value) or {}
    motion_minutes = health.motion_minutes_from_steps(db, user_id, date_value) if date_value else {"mid_high_minutes": 0}
    return localized_success({
        "todayStep": summary_steps_or_raw(db, user_id, date_value, summary),
        "todayStepChart": raw_points(db, user_id, date_value, "step_count"),
        "yesterdayStep": summary_steps_or_raw(db, user_id, yesterday_value, yesterday_summary),
        "yesterdayStepChart": raw_points(db, user_id, yesterday_value, "step_count") if yesterday_value else [],
        "motionCalorie": round(float(summary.get("totalCalorie") or 0)),
        "calorieUnit": CALORIE_UNIT,
        "motionTime": int(summary.get("activeTime") or 0),
        "midHighTime": motion_minutes["mid_high_minutes"],
        "motionScore": summary.get("motionScore"),
        "algorithm": {},
    })


@router.get("/data/sleep/temperatureDetail")
def sleep_temperature_detail(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    # Use the actual overnight window, not a whole-calendar-day temperature average.
    payload = sleep_metric_detail_response(db, int(user["id"]), date_from_request(request), "temperature")
    return localized_success(payload)


def upstream_sleep_page_score(db, user_id, date_value, start_time=None, end_time=None):
    from app.services.sleep_algorithm_score import resolve_score
    return resolve_score(db,user_id,date_value)


def _uncached_upstream_sleep_score(db, user_id, date_value, start_time, end_time):
    from app.services.sleep_algorithm_score import score_result,metric_streams
    records=[];rows=[]
    if date_value:
        window_start,window_end=health.l19_sleep_window_for_date(date_value)
        rows=db.execute(text("""select record_time,hrv,spo2,motion_intensity,sleep_state from health_raw
            where user_id=:owner and record_time>=:start and record_time<:end order by record_time"""),
            {'owner':user_id,'start':window_start,'end':window_end}).mappings().all()
        for row in rows:
            key=sleep_type_key(row['sleep_state'])
            stage={'AWAKE':0,'LIGHT':1,'DEEP':2,'REM':3}.get(key)
            stamp=epoch_seconds(row['record_time'])
            if stage is None or not stamp:continue
            record={'ts':stamp,'sleepType':stage}
            hrv=valid_range(row['hrv'],1,200)
            if hrv is not None:record['hrv']=hrv
            activity=row['motion_intensity']
            if activity is not None:record['activity']=float(activity)
            records.append(record)
    # Use real start/end intervals only; never expand change points or fill gaps.
    segments=[]
    for row in sleep_records(db,user_id,date_value):
        item=dict(row._mapping)
        stage={'AWAKE':0,'LIGHT':1,'DEEP':2,'REM':3}.get(sleep_type_key(item.get('type')))
        start=epoch_seconds(item.get('start_time'));end=epoch_seconds(item.get('end_time'))
        if stage is not None and start and end and end>start:
            segments.append({'startTs':start,'endTs':end,'sleepType':stage})
    segments=list({(r['startTs'],r['endTs'],r['sleepType']):r for r in segments}.values())
    metrics=metric_streams(rows,epoch_seconds)
    if not segments:
        return None,{'source':'upstream','status':'insufficient_data','reason':'real_sleep_segments_required'}
    context={'source':'sleepOverview','userId':user_id,'date':date_value}
    return score_result(dedupe_records(records),lambda payload:call_algorithm('/physicalHealth/sleepScore',payload,context=context,timeout=8),bool(settings.sleep_score_base_url),metrics,False,segments=segments)


@router.get("/data/sleep/sleepOverview")
def sleep_overview(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    from app.api.sleep_insight import canonical_payload
    day = date.fromisoformat(date_from_request(request) or date.today().isoformat())
    return localized_success(canonical_payload(db, int(user["id"]), day, "overview"))


@router.get("/data/sleep/sleepDetail")
def sleep_detail(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    from app.api.sleep_insight import canonical_payload
    day = date.fromisoformat(date_from_request(request) or date.today().isoformat())
    return localized_success(canonical_payload(db, int(user["id"]), day, "detail"))


@router.get("/data/sleep/sleepSegment")
def sleep_segment(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    from app.api.sleep_insight import canonical_payload
    day = date.fromisoformat(date_from_request(request) or date.today().isoformat())
    return localized_success(canonical_payload(db, int(user["id"]), day, "segment"))


@router.get("/data/sleep/sleepSummary")
def sleep_summary(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    from app.api.sleep_insight import canonical_payload
    day = date.fromisoformat(date_from_request(request) or date.today().isoformat())
    return localized_success(canonical_payload(db, int(user["id"]), day, "summary"))


@router.get("/data/sleep/raw")
def sleep_raw(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    date_value = date_from_request(request)
    records = sleep_records(db, int(user["id"]), date_value)
    return success({"summary": daily_summary(db, int(user["id"]), date_value) or {}, "list": [camelize_dict(dict(row._mapping)) for row in records]})


@router.get("/data/sleep/napList")
def nap_list(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    owner=int(user['id']);day=request_date_or_today(request)
    rows=sleep_records(db,owner,day.isoformat())
    naps=[camelize_dict(dict(row._mapping)) for row in rows if sleep_type_key(dict(row._mapping).get('type'))=='NAP']
    from app.api.sleep_insight import confirmed_nap_records
    # Keep manual entries; avoid showing the exact same interval twice.
    intervals={(coerce_datetime(v.get('startTime')),coerce_datetime(v.get('endTime'))) for v in naps}
    for nap in confirmed_nap_records(db,owner,day):
        key=(coerce_datetime(nap['startTime']),coerce_datetime(nap['endTime']))
        if key not in intervals:naps.append(nap);intervals.add(key)
    return success(sorted(naps,key=lambda v:coerce_datetime(v.get('startTime')) or datetime.min,reverse=True))


@router.post("/data/sleep/addNap")
async def add_nap(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    payload = payload if isinstance(payload, dict) else {}
    table = get_table("sleep_record")
    normalized_payload = dict(payload)
    if normalized_payload.get("date") and not normalized_payload.get("dateRef"):
        normalized_payload["dateRef"] = normalized_payload.get("date")
    values = clean_payload(table, normalized_payload)
    values["user_id"] = user["id"]
    if "type" in table.c:
        values["type"] = sleep_type_value("NAP")

    date_ref = values.get("date_ref") or normalized_payload.get("dateRef") or normalized_payload.get("date") or date.today().isoformat()
    date_text = str(date_ref)[:10]
    if "date_ref" in table.c:
        values["date_ref"] = date_text

    def normalize_nap_datetime(value):
        text_value = str(value or "").strip()
        if not text_value:
            return None
        if re.match(r"^\d{1,2}:\d{2}$", text_value):
            return f"{date_text} {text_value.zfill(5)}:00"
        if re.match(r"^\d{1,2}:\d{2}:\d{2}$", text_value):
            return f"{date_text} {text_value.zfill(8)}"
        return text_value

    start_value = normalize_nap_datetime(normalized_payload.get("startTime") or normalized_payload.get("start_time") or values.get("start_time"))
    end_value = normalize_nap_datetime(normalized_payload.get("endTime") or normalized_payload.get("end_time") or values.get("end_time"))
    if "start_time" in table.c and start_value:
        values["start_time"] = start_value
    if "end_time" in table.c and end_value:
        values["end_time"] = end_value

    start_dt = coerce_datetime(start_value)
    end_dt = coerce_datetime(end_value)
    if not start_dt or not end_dt:
        return error("小睡开始和结束时间不能为空")
    if end_dt <= start_dt:
        return error("小睡结束时间必须晚于开始时间")

    nap_window_start_minute = 11 * 60
    nap_window_end_minute = 20 * 60
    start_minute = start_dt.hour * 60 + start_dt.minute
    end_minute = end_dt.hour * 60 + end_dt.minute
    if start_minute < nap_window_start_minute or end_minute > nap_window_end_minute:
        return error("小睡时间需在 11:00-20:00 之间")

    duration_minutes = max(1, int(round((end_dt - start_dt).total_seconds() / 60)))
    if "sleep_time" in table.c:
        values["sleep_time"] = duration_minutes

    now = datetime.now()
    if "create_time" in table.c and not values.get("create_time"):
        values["create_time"] = now
    if "update_time" in table.c and not values.get("update_time"):
        values["update_time"] = now

    db.execute(table.insert().values(**values))
    db.commit()
    return success(True)


@router.delete("/data/sleep/deleteNap")
def delete_nap(id: str, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    if id.startswith('confirmed:'):
        from app.api.sleep_insight import revoke_confirmed_nap
        return success(revoke_confirmed_nap(db,int(user['id']),id[len('confirmed:'):]))
    result = db.execute(text("delete from sleep_record where id=:id and user_id=:user_id"), {"id": id, "user_id": user["id"]})
    db.commit()
    return success((result.rowcount or 0) > 0)


@router.post("/girlHealth/addGirlHealth")
async def add_girl_health(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    health.upsert_girl_health(db, int(user["id"]), await request.json(), create=True)
    return success(True)


@router.post("/girlHealth/updateGirlHealth")
async def update_girl_health(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    health.upsert_girl_health(db, int(user["id"]), await request.json(), create=False)
    return success(True)


@router.get("/girlHealth/getGirlHealth")
def get_girl_health(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(health.get_girl_health(db, int(user["id"])))


@router.get("/girlHealth/getHealthTempStats")
def get_health_temp_stats(newDate: str | None = None, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    newDate = newDate or __import__("datetime").date.today().isoformat()
    rows = db.execute(
        text(
            """
            select record_time, temperature
            from health_raw
            where user_id=:user_id and record_time >= :new_date and temperature is not null
            order by record_time asc
            """
        ),
        {"user_id": user["id"], "new_date": newDate},
    ).all()
    return success([camelize_dict(dict(row._mapping)) for row in rows])


@router.get("/girlHealth/getUserGirlHealthAll")
def get_user_girl_health_all(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    girl = health.get_girl_health(db, int(user["id"]))
    if not girl:
        return success("无女性健康基础信息")
    records = db.execute(
        text(
            """
            select record_date, temperature_avg, heart_rate_avg
            from health_daily_summary
            where user_id=:user_id and temperature_avg is not null and heart_rate_avg is not null
            order by record_date desc limit 62
            """
        ),
        {"user_id": user["id"]},
    ).all()
    last_period_time = str(girl.get("lastPeriodTime") or "")
    dates = [item for item in last_period_time.split(",") if item]
    last_start = girl.get("lastPeriodTimePoint") or (min(dates) if dates else None)
    profile = {
        "id": girl.get("id"),
        "userId": girl.get("userId") or user["id"],
        "user_id": girl.get("userId") or user["id"],
        "birthday": girl.get("birthDay"),
        "birthDay": girl.get("birthDay"),
        "cycleDay": girl.get("periodCycle"),
        "periodCycle": girl.get("periodCycle"),
        "cycleLength": girl.get("periodCycle"),
        "menstruationDay": girl.get("periodRuntime"),
        "periodRuntime": girl.get("periodRuntime"),
        "menstrualLength": girl.get("periodRuntime"),
        "lastMenstruationDate": last_start,
        "lastMenstrualStartDate": last_start,
        "lastPeriodTimePoint": last_start,
        "lastPeriodTime": dates or last_period_time,
        "cycleRegularity": girl.get("isRuleType"),
        "isRuleType": girl.get("isRuleType"),
        "healthConditions": girl.get("otherUnhealth"),
        "otherUnhealth": girl.get("otherUnhealth"),
    }
    payload = {
        "lastMenstrualStartDate": last_start,
        "cycleLength": girl.get("periodCycle"),
        "cycleDay": girl.get("periodCycle"),
        "menstruationDay": girl.get("periodRuntime"),
        "periodRuntime": girl.get("periodRuntime"),
        "lastMenstruationDate": last_start,
        "lastPeriodTimePoint": last_start,
        "lastPeriodTime": dates or last_period_time,
        "profile": profile,
        "records": [
            {
                "ts": epoch_seconds(row._mapping["record_date"]),
                "temp": float(row._mapping["temperature_avg"] or 0),
                "hr": int(float(row._mapping["heart_rate_avg"] or 0)),
            }
            for row in reversed(records)
        ],
    }
    if not settings.other_api_base_url:
        return success(payload)

    cycle_length = int_value(girl.get("periodCycle"))
    if cycle_length <= 0:
        write_algorithm_log(
            "ovulation_prediction_skipped_missing_profile",
            context={"source": "getUserGirlHealthAll", "userId": int(user["id"]), "userName": user.get("nickName")},
            reason="cycleLength-missing-or-invalid",
        )
        return success(payload)

    response = call_algorithm(
        "/physicalHealth/ovulationPrediction",
        payload,
        payload,
        context={"source": "getUserGirlHealthAll", "userId": int(user["id"]), "userName": user.get("nickName")},
    )
    result = response if isinstance(response, dict) else {}
    result = {**payload, **result}
    response_profile = result.get("profile")
    result["profile"] = {
        **profile,
        **(response_profile if isinstance(response_profile, dict) else {}),
    }
    predicted_cycle = result.get("predictedCycle") if isinstance(result, dict) else None
    luteal = predicted_cycle.get("luteal") if isinstance(predicted_cycle, dict) else None
    luteal_end = luteal.get("end") if isinstance(luteal, dict) else None
    if luteal_end and girl.get("id"):
        try:
            next_day = date.fromisoformat(str(luteal_end)) + timedelta(days=1)
            db.execute(
                text("update user_girl_health set last_time_over=:last_time_over where id=:id"),
                {"last_time_over": next_day.isoformat(), "id": girl["id"]},
            )
            db.commit()
        except ValueError:
            pass
    return success(result)


@router.get("/system/dict/data/type/{dict_type}")
def dict_data_by_type(dict_type: str, db: Session = Depends(get_db)):
    rows, _ = list_rows(db, "sys_dict_data", {"dictType": dict_type}, 1, 500, set())
    return success(rows)


@router.get("/system/dict/data/list")
def app_dict_data_list(request: Request, db: Session = Depends(get_db)):
    query = dict(request.query_params)
    page_num = int(query.pop("pageNum", 1) or 1)
    page_size = int(query.pop("pageSize", 500) or 500)
    rows, total = list_rows(db, "sys_dict_data", query, page_num, page_size, {"dictLabel", "dictType"})
    return table(rows, total)


@router.post("/system/dict/data/export")
def app_dict_data_export(request: Request, _: dict = Depends(app_user), db: Session = Depends(get_db)):
    query = dict(request.query_params)
    rows, _ = list_rows(db, "sys_dict_data", query, 1, 100000, {"dictLabel", "dictType"})
    output = io.StringIO()
    writer = csv.writer(output)
    headers = list(rows[0].keys()) if rows else []
    writer.writerow(headers)
    for row in rows:
        writer.writerow([row.get(header, "") for header in headers])
    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=app_dict_data.csv", "download-filename": "app_dict_data.csv"},
    )


@router.get("/system/dict/data/{dict_code}")
def app_dict_data_detail(dict_code: str, db: Session = Depends(get_db)):
    return success(get_row(db, "sys_dict_data", dict_code))


@router.post("/system/dict/data")
async def app_dict_data_create(request: Request, _: dict = Depends(app_user), db: Session = Depends(get_db)):
    from app.services.crud import create_row

    return success() if create_row(db, "sys_dict_data", await request.json()) > 0 else error()


@router.put("/system/dict/data")
async def app_dict_data_update(request: Request, _: dict = Depends(app_user), db: Session = Depends(get_db)):
    from app.services.crud import update_row

    return success() if update_row(db, "sys_dict_data", await request.json()) > 0 else error()


@router.delete("/system/dict/data/{dict_codes}")
def app_dict_data_delete(dict_codes: str, _: dict = Depends(app_user), db: Session = Depends(get_db)):
    from app.services.crud import delete_rows

    return success() if delete_rows(db, "sys_dict_data", dict_codes) > 0 else error()


@router.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
async def app_pending(path: str):
    return not_migrated(f"/app/{path}")
