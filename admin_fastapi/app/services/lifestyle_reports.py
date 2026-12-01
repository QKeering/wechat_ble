"""Immutable daily lifestyle report snapshots, isolated by authenticated user."""
from __future__ import annotations

import json
import math
import threading
from weakref import WeakSet
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import BigInteger, Column, Integer, MetaData, String, Table, Text, and_, or_, select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.services import ai_growth

metadata = MetaData()
reports = Table(
    "h5_lifestyle_report", metadata,
    Column("report_key", String(100), primary_key=True),
    Column("user_id", BigInteger, nullable=False, index=True),
    Column("report_date", String(10), nullable=False, index=True),
    Column("days", Integer, nullable=False),
    Column("state", String(20), nullable=False),
    Column("lease", String(32)),
    Column("lease_until", String(40)),
    Column("snapshot_json", Text),
    Column("report_json", Text),
)
CHINA = timezone(timedelta(hours=8))
_schema_lock = threading.Lock()
_schema_binds = WeakSet()


def _ensure_schema(db):
    bind = db.get_bind()
    with _schema_lock:
        if bind not in _schema_binds:
            metadata.create_all(bind, checkfirst=True)
            _schema_binds.add(bind)


def _read_retry(db, query):
    """Restart a stale read transaction once; never replay model calls or writes."""
    for attempt in range(2):
        try:
            return query()
        except OperationalError as exc:
            code = exc.orig.args[0] if getattr(exc.orig, "args", None) else None
            if code != 1412 or attempt:
                raise
            db.rollback()


class ReportError(RuntimeError):
    def __init__(self, message, status=503):
        super().__init__(message)
        self.status = status


def today():
    return datetime.now(CHINA).date()


def _number(value):
    try:
        number = float(value) if value is not None and value != "" else None
        return number if number is not None and math.isfinite(number) and number >= 0 else None
    except (ValueError, TypeError):
        return None


METRICS = [
    ("sleepScore", "睡眠评分", "分", "line", "sleepScore"),
    ("sleepHours", "睡眠总时长", "小时", "bar", "sleepTotalTime"),
    ("sleepTiming", "睡眠时间", "时刻", "range", "sleepStartTime"),
    ("sleepHeartRate", "睡眠心率", "次/分钟", "bar", None),
    ("motionScore", "活动评分", "分", "line", "motionScore"),
    ("steps", "步数", "步", "bar", "totalSteps"),
    ("calories", "累计消耗", "千卡", "bar", "totalCalorie"),
    ("standingHours", "站立小时数", "小时", "line", None),
    ("stress", "压力评分", "分", "line", "stressAvg"),
]


def _clock(value):
    try:
        time = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if time.tzinfo is not None:
            time = time.astimezone(CHINA)
        return round(time.hour + time.minute / 60, 2)
    except (ValueError, TypeError):
        return None


def snapshot(items, report_date, days):
    end = report_date - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    def measured(row):
        return any((_number(row.get(field)) or 0) > 0 for field in (
            "sleepTotalTime", "heartRateAvg", "hrvAvg", "totalSteps", "stressAvg"))
    by_date = {str(row.get("recordDate"))[:10]: row for row in items if measured(row)}
    current = [start + timedelta(days=n) for n in range(days)]
    previous = [start - timedelta(days=days) + timedelta(days=n) for n in range(days)]
    metrics = {}
    for key, label, unit, chart, source in METRICS:
        def point(day):
            row = by_date.get(day.isoformat(), {})
            value = _number(row.get(source)) if source and chart != "range" else None
            if key == "sleepHours" and value is not None:
                value = round(value / 60, 2) if value > 0 else None
            if key in {"sleepScore", "motionScore", "stress"} and value is not None and value > 100:
                value = None
            if key in {"sleepScore", "motionScore"} and value == 0:
                value = None
            result = {"date": day.isoformat(), "value": value}
            if chart == "range":
                begin, finish = _clock(row.get("sleepStartTime")), _clock(row.get("sleepEndTime"))
                result.update(start=begin, end=finish)
            return result
        points, old = [point(d) for d in current], [point(d) for d in previous]
        values, old_values = [p["value"] for p in points if p["value"] is not None], [p["value"] for p in old if p["value"] is not None]
        avg = round(sum(values) / len(values), 1) if values else None
        old_avg = round(sum(old_values) / len(old_values), 1) if old_values else None
        delta = round(avg - old_avg, 1) if avg is not None and old_avg is not None else None
        description = f"本期有效数据{len(values)}天，日均{avg:g}{unit}。" if avg is not None else "本期暂无可用数据，不作推断。"
        if delta is not None:
            description += (f"与上期持平；上期有效{len(old_values)}天。" if delta == 0 else f"较上期{'增加' if delta > 0 else '减少'}{abs(delta):g}{unit}；上期有效{len(old_values)}天。")
        if chart == "range":
            count = sum(p.get("start") is not None and p.get("end") is not None for p in points)
            description = f"本期有{count}天可用的入睡和起床时间。" if count else "暂无完整入睡和起床时间。"
        if key == "calories":
            description += "消耗值来自业务汇总估算。"
        if key == "stress":
            description += "压力值反映日常压力趋势，不代表心理疾病诊断。"
        metrics[key] = {"key": key, "label": label, "unit": unit, "chart": chart,
                        "points": points, "average": avg, "previousAverage": old_avg, "delta": delta,
                        "validDays": len(values), "previousValidDays": len(old_values), "description": description}
    bucket_fields = ["stressRelaxedTime", "stressNormalTime", "stressMediumTime", "stressHighTime"]
    buckets = [sum(_number(by_date.get(d.isoformat(), {}).get(field)) or 0 for d in current) for field in bucket_fields]
    total = sum(buckets)
    valid_days = sum(any(metrics[k]["points"][i]["value"] is not None for k in ("sleepScore", "sleepHours", "motionScore", "steps", "stress")) for i in range(days))
    return {"reportDate": report_date.isoformat(), "days": days, "validDays": valid_days,
            "windowStart": start.isoformat(), "windowEnd": end.isoformat(), "metrics": metrics,
            "stressDistribution": [round(v / total * 100, 1) for v in buckets] if total else None,
            "stressPeriods": None, "stressPeriodsNotice": "暂无经过验证的分时压力数据，不用日均压力推算各时段。"}


def read(db, user_id, report_date, days=7):
    _ensure_schema(db)
    row = _read_retry(db, lambda: db.execute(select(reports.c.report_json).where(
        reports.c.report_key == f"{int(user_id)}:{report_date.isoformat()}:{days}", reports.c.state == "ready")).scalar())
    return dict(json.loads(row), cached=True) if row else None


def history(db, user_id):
    _ensure_schema(db)
    rows = _read_retry(db, lambda: db.execute(select(reports.c.report_date, reports.c.days).where(
        reports.c.user_id == int(user_id), reports.c.state == "ready").order_by(reports.c.report_date.desc()).limit(60)).mappings().all())
    return [{"reportDate": r["report_date"], "days": r["days"]} for r in rows]


def generate(db, user_id, load_data, days=7):
    report_date = today()
    saved = read(db, user_id, report_date, days)
    if saved:
        return saved
    key = f"{int(user_id)}:{report_date.isoformat()}:{days}"
    try:
        db.execute(reports.insert().values(report_key=key, user_id=user_id, report_date=report_date.isoformat(), days=days, state="pending"))
        db.commit()
    except IntegrityError:
        db.rollback()
    now, lease = datetime.now(timezone.utc), uuid4().hex
    claimed = db.execute(reports.update().where(reports.c.report_key == key, or_(
        reports.c.state.in_(["pending", "failed"]), and_(reports.c.state == "generating", reports.c.lease_until < now.isoformat())
    )).values(state="generating", lease=lease, lease_until=(now + timedelta(minutes=5)).isoformat())).rowcount
    db.commit()
    if not claimed:
        saved = read(db, user_id, report_date, days)
        if saved:
            return saved
        raise ReportError("报告正在生成，请稍后查看。", 409)
    try:
        raw_snapshot = db.execute(select(reports.c.snapshot_json).where(reports.c.report_key == key)).scalar()
        data = json.loads(raw_snapshot) if raw_snapshot else snapshot(load_data(report_date - timedelta(days=days * 2), report_date - timedelta(days=1)), report_date, days)
        if not data["validDays"]:
            raise ReportError("近7天暂无足够真实数据，请同步戒指后再试。", 422)
        db.execute(reports.update().where(reports.c.report_key == key, reports.c.lease == lease).values(snapshot_json=json.dumps(data)))
        db.commit()
        insights = ai_growth.lifestyle_insights(data)
        result = dict(data, insights=insights["insights"], model=insights["model"], provider="qwen", modelStatus="ok",
                      generatedAt=datetime.now(CHINA).isoformat(), cached=False,
                      text="睡眠、活动与压力的周期报告。", disclaimer="仅作生活方式趋势参考，不替代医疗诊断或治疗。")
        changed = db.execute(reports.update().where(reports.c.report_key == key, reports.c.lease == lease, reports.c.state == "generating").values(
            state="ready", report_json=json.dumps(result, ensure_ascii=False))).rowcount
        db.commit()
        if not changed:
            raise ReportError("报告生成已由另一请求接续，请稍后查看。", 409)
        return result
    except Exception:
        db.rollback()
        db.execute(reports.update().where(reports.c.report_key == key, reports.c.lease == lease, reports.c.state == "generating").values(state="failed"))
        db.commit()
        raise
