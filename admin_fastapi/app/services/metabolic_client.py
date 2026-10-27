"""Read-only adapter for the RingFM metabolic v1 research service."""

from __future__ import annotations

import urllib.parse
import time
from typing import Any
from app.core.config import settings

from app.services import metabolic_gateway


TARGET_ORDER = (
    "interstitial_glucose",
    "total_cholesterol",
    "ldl_cholesterol",
    "hdl_cholesterol",
    "triglycerides",
    "uric_acid",
)


def capabilities() -> dict[str, Any]:
    return metabolic_gateway.json_request("/capabilities")


def _number(value: Any) -> float | None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
        return parsed if parsed == parsed and abs(parsed) != float("inf") else None
    except (TypeError, ValueError):
        return None


def normalize_assessment(raw: dict[str, Any], *, user_id: int) -> dict[str, Any]:
    expected_user = metabolic_gateway.user_key(user_id)
    if str(raw.get("app_user_id") or "") != expected_user:
        raise metabolic_gateway.MetabolicError("代谢报告不属于当前登录用户", status=403, detail="metabolic_ownership_mismatch")
    data_kind = str(raw.get("data_kind") or "")
    source_targets = raw.get("targets") if isinstance(raw.get("targets"), dict) else {}
    targets: list[dict[str, Any]] = []
    for key in TARGET_ORDER:
        item = source_targets.get(key) if isinstance(source_targets.get(key), dict) else {}
        measurement = item.get("last_measurement") if isinstance(item.get("last_measurement"), dict) else {}
        estimate = item.get("estimate") if isinstance(item.get("estimate"), dict) else {}
        estimate_status = str(estimate.get("status") or "model_not_ready")
        estimate_value = _number(estimate.get("value"))
        # The 2026-10-17 contract only releases numeric estimates for synthetic
        # integration. Real model_not_ready values must remain empty.
        estimate_displayable = data_kind == "synthetic" and estimate_status == "simulated" and estimate_value is not None and estimate.get("training_data_kind", "synthetic") == "synthetic"
        targets.append({
            "key": key,
            "label": str(item.get("label") or key),
            "lastMeasurement": {
                "value": _number(measurement.get("value")),
                "unit": str(measurement.get("unit") or ""),
                "sampledAt": measurement.get("sampled_at"),
                "qualifier": str(measurement.get("qualifier") or ""),
                "qcPass": measurement.get("qc_pass"),
                "matrix": str(measurement.get("matrix") or ""),
                "recordId": measurement.get("record_id"),
                "method": measurement.get("method"),
                "ldlMethod": measurement.get("ldl_method"),
                "fasting": measurement.get("fasting") if isinstance(measurement.get("fasting"), bool) else None,
                "source": measurement.get("source"),
            } if measurement else None,
            "estimate": {
                "value": estimate_value if estimate_displayable else None,
                "unit": str(estimate.get("unit") or ""),
                "status": estimate_status,
                "reasonCodes": estimate.get("reason_codes") if isinstance(estimate.get("reason_codes"), list) else [],
                "displayable": estimate_displayable,
            },
        })
    return {
        "assessmentId": str(raw.get("assessment_id") or ""),
        "dataKind": data_kind,
        "assessmentAt": raw.get("assessment_at"),
        "computedAt": raw.get("computed_at"),
        "inputSnapshotId": raw.get("input_snapshot_id"),
        "modelId": raw.get("model_id"),
        "modelVersion": raw.get("model_version"),
        "provenance": {"dataKind": data_kind, "trainingDataKind": (raw.get("provenance") if isinstance(raw.get("provenance"), dict) else {}).get("training_data_kind")},
        "reportVersion": str(raw.get("report_version") or ""),
        "consumerModelReleased": bool(raw.get("consumer_model_released")),
        "canDownloadPdf": data_kind == "synthetic" or settings.metabolic_real_pdf_enabled,
        "pdfUnavailableReason": "" if data_kind == "synthetic" or settings.metabolic_real_pdf_enabled else "真实报告PDF尚未开放",
        "targets": targets,
        "disclaimer": "代谢结果用于研究观察，不是诊断；组织间液葡萄糖不等同于静脉血或指尖血糖。",
    }


def user_path(user_id: int) -> str:
    return "/users/" + urllib.parse.quote(metabolic_gateway.user_key(user_id), safe="")


def history(user_id: int, data_kind: str, offset: int = 0, limit: int = 50) -> dict[str, Any]:
    raw = metabolic_gateway.json_request(user_path(user_id) + "/timeline?" + urllib.parse.urlencode({"data_kind": data_kind, "offset": offset, "limit": limit}))
    items = raw.get("items")
    cursor = raw.get("next_offset")
    if "next_offset" not in raw or not isinstance(items, list) or (cursor is not None and (not isinstance(cursor, int) or isinstance(cursor, bool) or cursor <= offset or cursor > 1000000)):
        raise metabolic_gateway.MetabolicError("代谢分页响应无效", status=502, detail="metabolic_invalid_pagination")
    if any(not isinstance(item, dict) or item.get("data_kind") != data_kind for item in items):
        raise metabolic_gateway.MetabolicError("代谢数据空间不一致", status=502, detail="metabolic_partition_mismatch")
    return {"items": [normalize_assessment(item, user_id=user_id) for item in items], "nextCursor": cursor, "sortOrder": "asc"}


def overview(user_id: int, data_kind: str) -> dict[str, Any]:
    # Scan every page, fail instead of returning a misleading partial latest.
    offset, latest, started = 0, None, time.monotonic()
    for _ in range(1001):
        if time.monotonic() - started > 15:
            raise metabolic_gateway.MetabolicError("历史汇总未完成，请分页查看", status=503, detail="metabolic_history_index_required")
        page = history(user_id, data_kind, offset, 100)
        if page["items"]:
            latest = page["items"][-1]
        if page["nextCursor"] is None:
            return {"state": "ready" if latest else "no_assessment", "report": latest}
        offset = page["nextCursor"]
    raise metabolic_gateway.MetabolicError("历史记录较多，请分页查看", status=503, detail="metabolic_history_index_required")


def assessment(user_id: int, data_kind: str, assessment_id: str) -> dict[str, Any]:
    query = urllib.parse.urlencode({"app_user_id": metabolic_gateway.user_key(user_id), "data_kind": data_kind})
    raw = metabolic_gateway.json_request("/assessments/" + urllib.parse.quote(assessment_id, safe="") + "?" + query)
    if raw.get("assessment_id") != assessment_id or raw.get("data_kind") != data_kind:
        raise metabolic_gateway.MetabolicError("报告快照不一致", status=502, detail="metabolic_snapshot_mismatch")
    return normalize_assessment(raw, user_id=user_id)


def pdf(user_id: int, data_kind: str, assessment_id: str) -> bytes:
    assessment(user_id, data_kind, assessment_id)  # Ownership and snapshot check before bytes.
    query = urllib.parse.urlencode({"app_user_id": metabolic_gateway.user_key(user_id), "data_kind": data_kind})
    content, content_type = metabolic_gateway.request("/assessments/" + urllib.parse.quote(assessment_id, safe="") + "/report.pdf?" + query, pdf=True)
    if "application/pdf" not in content_type.lower() or not content.startswith(b"%PDF-") or b"%%EOF" not in content[-4096:]:
        raise metabolic_gateway.MetabolicError("报告文件格式无效", status=502, detail="metabolic_invalid_pdf")
    return content
