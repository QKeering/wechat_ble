from __future__ import annotations

import io
import re
import zipfile
from datetime import date, datetime, timedelta
from typing import Any
from xml.etree import ElementTree

from sqlalchemy import text
from sqlalchemy.orm import Session


L19_INVENTORY_TABLE = "l19_inventory_device"
_SCHEMA_READY = False
_SPREADSHEET_NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
_MAC_RE = re.compile(r"^[0-9a-f]{12}$")


def normalize_mac(value: Any) -> str:
    """Return the stable 12-hex-character form used for joins."""
    normalized = re.sub(r"[^0-9a-fA-F]", "", str(value or "")).lower()
    return normalized if _MAC_RE.fullmatch(normalized) else ""


def format_mac(value: Any) -> str:
    normalized = normalize_mac(value)
    if not normalized:
        return ""
    return ":".join(normalized[index : index + 2].upper() for index in range(0, 12, 2))


def ensure_schema(db: Session) -> None:
    """Create the roster table lazily, so existing deployments need no manual SQL."""
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    db.execute(
        text(
            f"""
            create table if not exists {L19_INVENTORY_TABLE} (
              id bigint primary key auto_increment,
              mac varchar(32) not null,
              mac_norm char(12) not null,
              product varchar(64) null,
              device_name varchar(128) null,
              color varchar(64) null,
              ring_size varchar(32) null,
              firmware_version varchar(128) null,
              hardware_version varchar(128) null,
              import_batch varchar(64) not null,
              source_file varchar(255) null,
              active tinyint(1) not null default 1,
              imported_at datetime not null,
              update_time datetime not null,
              unique key uk_l19_inventory_mac (mac_norm),
              key idx_l19_inventory_active (active),
              key idx_l19_inventory_batch (import_batch)
            ) engine=InnoDB default charset=utf8mb4
            """
        )
    )
    db.commit()
    _SCHEMA_READY = True


def _column_index(reference: str) -> int:
    letters = re.match(r"[A-Z]+", reference.upper())
    result = 0
    for character in letters.group(0) if letters else "A":
        result = result * 26 + ord(character) - ord("A") + 1
    return result - 1


def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = ElementTree.fromstring(archive.read("xl/sharedStrings.xml"))
    return ["".join(node.text or "" for node in item.iterfind(".//x:t", _SPREADSHEET_NS)) for item in root.findall("x:si", _SPREADSHEET_NS)]


def _read_cell(cell: ElementTree.Element, shared: list[str]) -> str:
    value_node = cell.find("x:v", _SPREADSHEET_NS)
    inline_node = cell.find("x:is/x:t", _SPREADSHEET_NS)
    value = inline_node.text if inline_node is not None else value_node.text if value_node is not None else ""
    if cell.attrib.get("t") == "s" and value not in (None, ""):
        try:
            return shared[int(value)]
        except (IndexError, ValueError):
            return ""
    return str(value or "")


def _normalize_header(value: Any) -> str:
    return re.sub(r"[\s_\-：:]", "", str(value or "")).lower()


def _field_index(headers: list[str], *keywords: str) -> int | None:
    normalized_keywords = tuple(_normalize_header(keyword) for keyword in keywords)
    for index, header in enumerate(headers):
        normalized_header = _normalize_header(header)
        if any(keyword in normalized_header for keyword in normalized_keywords):
            return index
    return None


def _cell(row: list[str], index: int | None) -> str:
    return str(row[index] or "").strip() if index is not None and index < len(row) else ""


def parse_l19_inventory_xlsx(content: bytes) -> tuple[list[dict[str, str]], int]:
    """Read just the inventory identifiers and product metadata; recipient data is ignored."""
    if not content:
        raise ValueError("导入文件为空")
    if len(content) > 10 * 1024 * 1024:
        raise ValueError("导入文件不能超过 10MB")
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
        worksheet_names = sorted(name for name in archive.namelist() if name.startswith("xl/worksheets/") and name.endswith(".xml"))
        if not worksheet_names:
            raise ValueError("未找到工作表")
        root = ElementTree.fromstring(archive.read(worksheet_names[0]))
        shared = _shared_strings(archive)
    except (OSError, ValueError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise ValueError("仅支持有效的 .xlsx 清单文件") from exc

    rows: list[list[str]] = []
    for row in root.findall(".//x:sheetData/x:row", _SPREADSHEET_NS):
        cells: dict[int, str] = {}
        for cell in row.findall("x:c", _SPREADSHEET_NS):
            cells[_column_index(cell.attrib.get("r", "A1"))] = _read_cell(cell, shared)
        if cells:
            rows.append([cells.get(index, "") for index in range(max(cells) + 1)])
    if len(rows) < 2:
        raise ValueError("清单中没有可导入的设备")

    headers = rows[0]
    product_index = _field_index(headers, "产品")
    device_name_index = _field_index(headers, "设备名称", "qkeering")
    mac_index = _field_index(headers, "mac地址", "mac")
    color_index = _field_index(headers, "颜色")
    ring_size_index = _field_index(headers, "指圈", "指号")
    firmware_index = _field_index(headers, "固件版本")
    hardware_index = _field_index(headers, "硬件版本")
    if mac_index is None:
        raise ValueError("未找到 MAC 地址列")

    records_by_mac: dict[str, dict[str, str]] = {}
    invalid_rows = 0
    for row in rows[1:]:
        mac = format_mac(_cell(row, mac_index))
        product = _cell(row, product_index)
        device_name = _cell(row, device_name_index)
        is_l19 = product.upper() == "L19" or "L19" in device_name.upper()
        if not is_l19:
            continue
        if not mac:
            invalid_rows += 1
            continue
        records_by_mac[normalize_mac(mac)] = {
            "mac": mac,
            "mac_norm": normalize_mac(mac),
            "product": product[:64] or "L19",
            "device_name": device_name[:128],
            "color": _cell(row, color_index)[:64],
            "ring_size": _cell(row, ring_size_index)[:32],
            "firmware_version": _cell(row, firmware_index)[:128],
            "hardware_version": _cell(row, hardware_index)[:128],
        }
    if not records_by_mac:
        raise ValueError("清单中没有可用的 L19 MAC 地址")
    return list(records_by_mac.values()), invalid_rows


def import_inventory(db: Session, content: bytes, filename: str | None = None) -> dict[str, int | str]:
    ensure_schema(db)
    records, invalid_rows = parse_l19_inventory_xlsx(content)
    batch = datetime.now().strftime("L19-%Y%m%d%H%M%S")
    now = datetime.now()
    source_file = str(filename or "")[:255] or None
    for record in records:
        db.execute(
            text(
                f"""
                insert into {L19_INVENTORY_TABLE} (
                  mac, mac_norm, product, device_name, color, ring_size, firmware_version, hardware_version,
                  import_batch, source_file, active, imported_at, update_time
                ) values (
                  :mac, :mac_norm, :product, :device_name, :color, :ring_size, :firmware_version, :hardware_version,
                  :import_batch, :source_file, 1, :now, :now
                ) on duplicate key update
                  mac=values(mac), product=values(product), device_name=values(device_name), color=values(color),
                  ring_size=values(ring_size), firmware_version=values(firmware_version), hardware_version=values(hardware_version),
                  import_batch=values(import_batch), source_file=values(source_file), active=1, update_time=values(update_time)
                """
            ),
            {**record, "import_batch": batch, "source_file": source_file, "now": now},
        )
    db.commit()
    return {"imported": len(records), "invalid": invalid_rows, "batch": batch}


def _parse_day(value: Any, fallback: date) -> date:
    if value in (None, ""):
        return fallback
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ValueError("日期格式应为 YYYY-MM-DD") from exc


def resolve_range(begin_date: Any, end_date: Any) -> tuple[date, date]:
    today = datetime.now().date()
    end = _parse_day(end_date, today)
    begin = _parse_day(begin_date, end - timedelta(days=29))
    if begin > end:
        raise ValueError("开始日期不能晚于结束日期")
    if (end - begin).days > 365:
        raise ValueError("单次查询最多 366 天")
    return begin, end


def _format_datetime(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%S")
    return str(value) if value else None


def _l19_usage_cte() -> str:
    return f"""
        from {L19_INVENTORY_TABLE} i
        join device_battery_log l on l.device_mac_norm=i.mac_norm
        where i.active=1
    """


def summary(db: Session, selected_date: Any = None) -> dict[str, Any]:
    ensure_schema(db)
    selected = _parse_day(selected_date, datetime.now().date())
    inventory_total = int(db.execute(text(f"select count(*) from {L19_INVENTORY_TABLE} where active=1")).scalar() or 0)
    activated_total = int(
        db.execute(text(f"select count(distinct i.mac_norm) {_l19_usage_cte()}"))
        .scalar()
        or 0
    )
    daily = db.execute(
        text(
            f"""
            select count(distinct i.mac_norm) as active_devices, count(*) as battery_reports
            {_l19_usage_cte()} and l.record_time >= :start_time and l.record_time < :end_time
            """
        ),
        {"start_time": datetime.combine(selected, datetime.min.time()), "end_time": datetime.combine(selected + timedelta(days=1), datetime.min.time())},
    ).mappings().first() or {}
    activated_today = int(
        db.execute(
            text(
                f"""
                select count(*) from (
                  select i.mac_norm, min(l.record_time) as first_seen
                  {_l19_usage_cte()}
                  group by i.mac_norm
                  having min(l.record_time) >= :start_time and min(l.record_time) < :end_time
                ) activation
                """
            ),
            {"start_time": datetime.combine(selected, datetime.min.time()), "end_time": datetime.combine(selected + timedelta(days=1), datetime.min.time())},
        ).scalar()
        or 0
    )
    bound_total = int(
        db.execute(
            text(
                f"""
                select count(distinct i.mac_norm)
                from {L19_INVENTORY_TABLE} i
                join device d on lower(replace(replace(d.mac, ':', ''), '-', ''))=i.mac_norm
                where i.active=1 and d.del_flag=0 and d.user_id is not null
                """
            )
        ).scalar()
        or 0
    )
    return {
        "inventoryTotal": inventory_total,
        "activatedTotal": activated_total,
        "unactivatedTotal": max(inventory_total - activated_total, 0),
        "boundTotal": bound_total,
        "activeToday": int(daily.get("active_devices") or 0),
        "activationToday": activated_today,
        "batteryReportsToday": int(daily.get("battery_reports") or 0),
        "selectedDate": selected.isoformat(),
    }


def daily_usage(db: Session, begin_date: Any = None, end_date: Any = None) -> list[dict[str, Any]]:
    ensure_schema(db)
    begin, end = resolve_range(begin_date, end_date)
    start_time = datetime.combine(begin, datetime.min.time())
    end_time = datetime.combine(end + timedelta(days=1), datetime.min.time())
    usage_rows = db.execute(
        text(
            f"""
            select date(l.record_time) as usage_date, count(distinct i.mac_norm) as active_devices, count(*) as battery_reports
            {_l19_usage_cte()} and l.record_time >= :start_time and l.record_time < :end_time
            group by date(l.record_time)
            """
        ),
        {"start_time": start_time, "end_time": end_time},
    ).mappings().all()
    activation_rows = db.execute(
        text(
            f"""
            select date(activation.first_seen) as activation_date, count(*) as activated_devices
            from (
              select i.mac_norm, min(l.record_time) as first_seen
              {_l19_usage_cte()}
              group by i.mac_norm
            ) activation
            where activation.first_seen >= :start_time and activation.first_seen < :end_time
            group by date(activation.first_seen)
            """
        ),
        {"start_time": start_time, "end_time": end_time},
    ).mappings().all()
    usage_by_day = {str(row["usage_date"]): row for row in usage_rows}
    activation_by_day = {str(row["activation_date"]): row for row in activation_rows}
    result: list[dict[str, Any]] = []
    current = begin
    while current <= end:
        day_text = current.isoformat()
        usage = usage_by_day.get(day_text, {})
        activation = activation_by_day.get(day_text, {})
        result.append(
            {
                "date": day_text,
                "activeDevices": int(usage.get("active_devices") or 0),
                "activatedDevices": int(activation.get("activated_devices") or 0),
                "batteryReports": int(usage.get("battery_reports") or 0),
            }
        )
        current += timedelta(days=1)
    return result


def device_list(db: Session, query: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    ensure_schema(db)
    page_num = max(int(query.get("pageNum", 1) or 1), 1)
    page_size = min(max(int(query.get("pageSize", 20) or 20), 1), 100)
    status = str(query.get("status") or "").strip().lower()
    keyword = str(query.get("keyword") or query.get("deviceMac") or "").strip()
    clauses = ["i.active=1"]
    params: dict[str, Any] = {}
    if keyword:
        clauses.append("(i.mac like :keyword or i.device_name like :keyword)")
        params["keyword"] = f"%{keyword}%"
    if status == "activated":
        clauses.append("battery_usage.first_seen is not null")
    elif status == "bound":
        clauses.append("d.user_id is not null")
    elif status in {"pending", "unactivated"}:
        clauses.append("battery_usage.first_seen is null")

    base_sql = f"""
        from {L19_INVENTORY_TABLE} i
        left join device d on lower(replace(replace(d.mac, ':', ''), '-', ''))=i.mac_norm and d.del_flag=0
        left join app_user u on u.id=d.user_id and u.del_flag=0
        left join (
          select l.device_mac_norm, min(l.record_time) as first_seen, max(l.record_time) as last_seen, count(*) as report_count
          from device_battery_log l
          group by l.device_mac_norm
        ) battery_usage on battery_usage.device_mac_norm=i.mac_norm
        left join (
          select l.device_mac_norm, l.real_battery, l.record_time as latest_battery_time
          from device_battery_log l
          join (
            select device_mac_norm, max(id) as latest_id
            from device_battery_log
            group by device_mac_norm
          ) newest on newest.latest_id=l.id
        ) latest on latest.device_mac_norm=i.mac_norm
        where {' and '.join(clauses)}
    """
    total = int(db.execute(text(f"select count(*) {base_sql}"), params).scalar() or 0)
    rows = db.execute(
        text(
            f"""
            select i.mac, i.device_name, i.color, i.ring_size, i.firmware_version, i.hardware_version,
                   d.user_id as bound_user_id, u.nick_name as bound_nick_name,
                   battery_usage.first_seen, battery_usage.last_seen, battery_usage.report_count,
                   latest.real_battery, latest.latest_battery_time
            {base_sql}
            order by battery_usage.last_seen desc, i.imported_at desc, i.id desc
            limit :limit offset :offset
            """
        ),
        {**params, "limit": page_size, "offset": (page_num - 1) * page_size},
    ).mappings().all()
    result = []
    for row in rows:
        data = dict(row)
        first_seen = data.get("first_seen")
        data["status"] = "activated" if first_seen else "bound" if data.get("bound_user_id") else "pending"
        result.append(
            {
                "mac": data.get("mac"),
                "deviceName": data.get("device_name"),
                "color": data.get("color"),
                "ringSize": data.get("ring_size"),
                "firmwareVersion": data.get("firmware_version"),
                "hardwareVersion": data.get("hardware_version"),
                "boundUserId": data.get("bound_user_id"),
                "boundNickName": data.get("bound_nick_name"),
                "firstSeen": _format_datetime(first_seen),
                "lastSeen": _format_datetime(data.get("last_seen")),
                "reportCount": int(data.get("report_count") or 0),
                "realBattery": data.get("real_battery"),
                "latestBatteryTime": _format_datetime(data.get("latest_battery_time")),
                "status": data["status"],
            }
        )
    return result, total
