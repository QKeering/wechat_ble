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
    formula = (raw.get("status") == "simulated" and raw.get("result_kind") == "formula_simulation" and
               raw.get("is_simulated") is True and raw.get("calculation_mode") == "ppg_formula_simulation" and
               raw.get("clinical_validation") is False and raw.get("consumer_model_released") is False and
               isinstance(raw.get("display_notice"), str) and bool(raw["display_notice"].strip()))
    reference = (raw.get("result_kind") == "public_reference_ppg" and
                 raw.get("calculation_mode") == "public_reference_ppg" and
                 raw.get("clinical_validation") is False and
                 raw.get("is_simulated") is (data_kind == "synthetic") and
                 bool(raw.get("display_notice")))
    reference_order = ("fasting_plasma_glucose", *TARGET_ORDER[1:], "systolic_bp", "diastolic_bp", "ppg_vascular_age")
    targets: list[dict[str, Any]] = []
    for key in reference_order if raw.get("result_kind") == "public_reference_ppg" else TARGET_ORDER:
        if raw.get("assessment_group") and key not in source_targets:
            continue
        if formula and key == "interstitial_glucose":
            continue
        item = source_targets.get(key) if isinstance(source_targets.get(key), dict) else {}
        measurement = item.get("last_measurement") if isinstance(item.get("last_measurement"), dict) else {}
        estimate = item.get("estimate") if isinstance(item.get("estimate"), dict) else {}
        estimate_status = str(estimate.get("status") or "model_not_ready")
        estimate_value = _number(estimate.get("value"))
        # The 2026-10-17 contract only releases numeric estimates for synthetic
        # integration. Real model_not_ready values must remain empty.
        estimate_displayable = data_kind == "synthetic" and estimate_status == "simulated" and estimate_value is not None and estimate.get("training_data_kind", "synthetic") == "synthetic"
        if raw.get("calculation_mode") == "ppg_formula_simulation":
            estimate_displayable = bool(formula and estimate_status == "simulated" and estimate.get("value_kind") == "formula_simulation" and
                estimate.get("display_label") == "公式模拟值" and estimate_value is not None and estimate.get("interval") is None and
                (item.get("risk") or {}).get("probability") is None and
                estimate.get("unit") == ("umol/L" if key == "uric_acid" else "mmol/L"))
        if raw.get("result_kind") == "public_reference_ppg":
            ppg_target = key in {"systolic_bp", "diastolic_bp", "ppg_vascular_age"}
            expected_unit = "years" if key == "ppg_vascular_age" else "mmHg" if ppg_target else "umol/L" if key == "uric_acid" else "mmol/L"
            estimate_displayable = bool(reference and estimate_value is not None and
                estimate.get("clinical_validation") is False and estimate.get("unit") == expected_unit and
                estimate.get("status") in ({"research_estimate", "synthetic_example"} if ppg_target and data_kind == "synthetic" else {"research_estimate"} if ppg_target else {"population_reference"}) and
                estimate.get("value_kind") == ("unvalidated_ppg_related_age_estimate" if key == "ppg_vascular_age" else "unvalidated_ppg_blood_pressure_estimate" if ppg_target else "population_reference"))
            if key == "ppg_vascular_age" and data_kind == "real":
                estimate_displayable = bool(reference and estimate_value is not None and 0 <= estimate_value <= 120 and
                    estimate.get("unit") == "years" and estimate.get("clinical_validation") is False and
                    estimate_status == "real_estimate_unvalidated" and estimate.get("release_status") == "experimental_real_output" and
                    estimate.get("value_kind") == "unvalidated_ppg_related_age_estimate" and estimate.get("real_output_enabled") is True)
        diagnostics = estimate.get('diagnostics') if isinstance(estimate.get('diagnostics'), dict) else {}
        if key == 'ppg_vascular_age' and reference:
            available = diagnostics.get('result_available')
            estimate_displayable = estimate_value is not None and estimate.get('unit') == 'years' and (available is not False)
            if type(available) is not bool and 'result_available' in diagnostics:
                estimate_displayable = False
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
                "unit": "μmol/L" if estimate.get("unit") == "umol/L" else str(estimate.get("unit") or ""),
                "valueKind": estimate.get("value_kind"),
                "displayLabel": estimate.get("display_label"),
                "status": estimate_status,
                "statusLabel": estimate.get("status_label"),
                "releaseStatus": estimate.get("release_status"),
                "realOutputEnabled": estimate.get("real_output_enabled"),
                "displayWarning": estimate.get("display_warning"),
                "reasonCodes": estimate.get("reason_codes") if isinstance(estimate.get("reason_codes"), list) else [],
                "displayable": estimate_displayable,
                "diagnostics": diagnostics,
                "ageAdjustment": estimate.get("age_adjustment"),
                "measuredAt": (estimate.get("stability") or {}).get("measured_at") if isinstance(estimate.get("stability"),dict) else None,
            },
        })
    return {
        "assessmentGroup": raw.get("assessment_group"),
        "resultKind": raw.get("result_kind"), "calculationMode": raw.get("calculation_mode"),
        "isSimulated": formula or data_kind == "synthetic", "displayNotice": raw.get("display_notice") if formula or reference else None,
        "clinicalValidation": raw.get("clinical_validation") is True,
        "assessmentId": str(raw.get("assessment_id") or ""),
        "dataKind": data_kind,
        "assessmentAt": raw.get("assessment_at"),
        "computedAt": raw.get("computed_at"),
        "inputSnapshotId": raw.get("input_snapshot_id"),
        "modelId": raw.get("model_id"),
        "modelVersion": raw.get("model_version"),
        "provenance": {"dataKind": data_kind, "trainingDataKind": (raw.get("provenance") if isinstance(raw.get("provenance"), dict) else {}).get("training_data_kind"),
                       **({"source": raw.get("provenance"), "inputDataKind": raw.get("input_data_kind")} if formula or reference else {})},
        "reportVersion": str(raw.get("report_version") or ""),
        "consumerModelReleased": bool(raw.get("consumer_model_released")),
        "canDownloadPdf": data_kind == "synthetic" or settings.metabolic_real_pdf_enabled,
        "pdfUnavailableReason": "" if data_kind == "synthetic" or settings.metabolic_real_pdf_enabled else "真实报告PDF尚未开放",
        "targets": targets,
        "inputAssumptions": raw.get("input_assumptions") if isinstance(raw.get("input_assumptions"), list) else [],
        **({"sourceSnapshot": raw} if reference else {}),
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
            from datetime import datetime
            def assessed_at(item):
                try:
                    from datetime import timezone
                    value = datetime.fromisoformat(str(item.get("assessmentAt") or "").replace("Z", "+00:00"))
                    return value.timestamp() if value.tzinfo else value.replace(tzinfo=timezone.utc).timestamp()
                except (ValueError, TypeError, OverflowError):
                    return float("-inf")
            latest = max(enumerate(([latest] if latest else []) + page["items"]), key=lambda pair: (assessed_at(pair[1]), pair[0]))[1]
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
