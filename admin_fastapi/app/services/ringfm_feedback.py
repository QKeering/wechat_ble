"""Read-only admin queries for RingFM result feedback."""

from __future__ import annotations

import csv
import io
from typing import Any

from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.services.crud import camelize_dict


TABLE_NAME = "h5_ringfm_result_feedback"


def ensure_schema(db: Session) -> None:
    dialect = db.get_bind().dialect.name
    pk = "integer primary key autoincrement" if dialect == "sqlite" else "bigint primary key auto_increment"
    json_type = "text" if dialect == "sqlite" else "longtext"
    db.execute(text(f"""create table if not exists {TABLE_NAME} (
      id {pk}, feedback_id varchar(64) not null unique, feedback_key varchar(64) not null,
      user_id bigint not null, disease_id varchar(128) not null, disease_name varchar(128) null,
      observation_days integer not null, data_cutoff varchar(64) null,
      research_index varchar(32) null, result_display varchar(128) null,
      feedback_value varchar(16) not null, reason_code varchar(64) null, comment text null,
      result_snapshot_json {json_type} not null, create_time datetime not null, update_time datetime not null,
      unique(user_id, feedback_key)
    )"""))
    columns = {column["name"] for column in inspect(db.get_bind()).get_columns(TABLE_NAME)}
    if "reason_code" not in columns:
        db.execute(text(f"alter table {TABLE_NAME} add column reason_code varchar(64) null"))
    if "comment" not in columns:
        db.execute(text(f"alter table {TABLE_NAME} add column comment text null"))
    db.commit()


def _filters(query: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    clauses = ["1=1"]
    params: dict[str, Any] = {}
    mappings = {
        "userId": "user_id",
        "feedback": "feedback_value",
        "reasonCode": "reason_code",
        "observationDays": "observation_days",
    }
    for request_key, column in mappings.items():
        value = query.get(request_key)
        if value not in (None, ""):
            clauses.append(f"{column}=:{request_key}")
            params[request_key] = value
    keyword = str(query.get("keyword") or "").strip()
    if keyword:
        clauses.append("(disease_id like :keyword or disease_name like :keyword or comment like :keyword)")
        params["keyword"] = f"%{keyword}%"
    begin_time = query.get("beginTime") or query.get("params[beginTime]")
    end_time = query.get("endTime") or query.get("params[endTime]")
    if begin_time:
        clauses.append("update_time >= :beginTime")
        params["beginTime"] = str(begin_time)[:10]
    if end_time:
        clauses.append("update_time < :endTime")
        params["endTime"] = f"{str(end_time)[:10]} 23:59:59.999999"
    return " and ".join(clauses), params


def list_feedback(
    db: Session, query: dict[str, Any], page_num: int, page_size: int,
) -> tuple[list[dict[str, Any]], int]:
    ensure_schema(db)
    where_sql, params = _filters(query)
    page_num = max(1, int(page_num))
    page_size = max(1, min(int(page_size), 200))
    total = int(db.execute(text(f"select count(*) from {TABLE_NAME} where {where_sql}"), params).scalar() or 0)
    rows = db.execute(text(f"""select id,feedback_id,user_id,disease_id,disease_name,
      observation_days,data_cutoff,research_index,result_display,feedback_value,reason_code,
      comment,create_time,update_time from {TABLE_NAME} where {where_sql}
      order by update_time desc,id desc limit :limit offset :offset"""), {
        **params, "limit": page_size, "offset": (page_num - 1) * page_size,
    }).mappings().all()
    return [camelize_dict(dict(row)) for row in rows], total


def export_feedback_csv(db: Session, query: dict[str, Any]) -> io.BytesIO:
    ensure_schema(db)
    where_sql, params = _filters(query)
    records = db.execute(text(f"""select id,feedback_id,user_id,disease_id,disease_name,
      observation_days,data_cutoff,research_index,result_display,feedback_value,reason_code,
      comment,create_time,update_time from {TABLE_NAME} where {where_sql}
      order by update_time desc,id desc"""), params).mappings().all()
    rows = [camelize_dict(dict(row)) for row in records]
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "记录ID", "用户ID", "研究信号ID", "研究信号", "观察周期", "数据截止时间",
        "研究指数", "显示结果", "反馈", "不符合原因", "补充说明", "提交时间", "更新时间",
    ])
    for row in rows:
        writer.writerow([
            row.get("feedbackId"), row.get("userId"), row.get("diseaseId"), row.get("diseaseName"),
            row.get("observationDays"), row.get("dataCutoff"), row.get("researchIndex"),
            row.get("resultDisplay"), row.get("feedbackValue"), row.get("reasonCode"),
            row.get("comment"), row.get("createTime"), row.get("updateTime"),
        ])
    return io.BytesIO(("\ufeff" + output.getvalue()).encode("utf-8"))
