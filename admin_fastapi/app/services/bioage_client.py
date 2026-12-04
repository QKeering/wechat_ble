"""Server-side adapter for the app-bioage-v1 research service.

The H5 never receives Basic credentials or an upstream user key.  Every call
uses the business ID from the authenticated QKeer user and validates
object ownership again on the returned assessment.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.core.config import settings


logger = logging.getLogger("qkeer.bioage")


class BioageError(RuntimeError):
    def __init__(self, message: str, *, status: int = 503, detail: str = "upstream_unavailable", request_id: str | None = None):
        super().__init__(message)
        self.status = status
        self.detail = detail
        self.request_id = request_id


def is_configured() -> bool:
    return bool(
        settings.bioage_basic_username
        and settings.bioage_basic_password
    )


def app_user_key(user_id: int) -> str:
    # Upstream now keys profiles and reports by the authenticated business ID.
    # Never accept an owner supplied by the client or reuse legacy qk_ aliases.
    return str(int(user_id))


def data_kind_for_user(user_id: int) -> str:
    """Production UI always reads the real-data partition.

    Synthetic fixtures are seeded and queried only by the explicit release-test
    scripts. They must never redirect a signed-in user's live PPG result.
    """
    return "real"


def _request(path: str, *, method: str = "GET", payload: dict[str, Any] | None = None, accept: str = "application/json") -> tuple[bytes, str]:
    if not is_configured():
        raise BioageError("生物年龄服务尚未完成服务端配置", detail="bioage_not_configured")
    base = settings.bioage_base_url.rstrip("/")
    token = base64.b64encode(f"{settings.bioage_basic_username}:{settings.bioage_basic_password}".encode("utf-8")).decode("ascii")
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        f"{base}{path}", data=body, method=method,
        headers={"Authorization": f"Basic {token}", "Accept": accept, **({"Content-Type": "application/json"} if body else {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=settings.bioage_timeout_seconds) as response:
            return response.read(), str(response.headers.get("content-type") or "")
    except urllib.error.HTTPError as exc:
        request_id = exc.headers.get("X-Request-ID") if exc.headers else None
        raw = exc.read().decode("utf-8", errors="ignore")
        try:
            error_payload = json.loads(raw)
            request_id = str(error_payload.get("request_id") or request_id or "") or None
            detail = str(
                error_payload.get("detail")
                or error_payload.get("code")
                or error_payload.get("error")
                or "upstream_error"
            )
        except (json.JSONDecodeError, AttributeError):
            detail = "upstream_error"
        logger.warning("BioAge upstream HTTP error status=%s path=%s detail=%s", exc.code, path, detail)
        if exc.code == 401:
            raise BioageError("生物年龄服务鉴权失败，请检查服务账号配置", status=502, detail="bioage_upstream_auth_failed", request_id=request_id) from exc
        if exc.code == 403 and detail == "app_user_not_available":
            raise BioageError("当前用户尚未建立 PPG 评估档案", status=404, detail=detail, request_id=request_id) from exc
        if exc.code == 403:
            raise BioageError("当前用户的 PPG 授权或数据暂不可用", status=403, detail=detail, request_id=request_id) from exc
        if detail == "report_user_id_not_found":
            raise BioageError("用户身份尚未正确建立，请联系支持核对建档。", status=422,
                              detail=detail, request_id=request_id) from exc
        # Keep validation/collection responses distinguishable from gateway
        # failures so H5 can render a normal "waiting for data" state.
        mapped = exc.code if exc.code in {404, 409, 413, 422, 429, 503} else 502
        raise BioageError("生物年龄服务返回错误", status=mapped, detail=detail, request_id=request_id) from exc
    except urllib.error.URLError as exc:
        raise BioageError("暂时无法连接生物年龄服务", detail="bioage_connection_failed") from exc


def _json(path: str, *, method: str = "GET", payload: dict[str, Any] | None = None) -> dict[str, Any]:
    raw, _ = _request(path, method=method, payload=payload)
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BioageError("生物年龄服务返回格式错误", detail="invalid_upstream_json") from exc
    if not isinstance(result, dict):
        raise BioageError("生物年龄服务返回格式错误", detail="invalid_upstream_contract")
    return result


def _number(value: Any) -> float | None:
    try:
        parsed = float(value)
        return parsed if parsed == parsed and abs(parsed) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _actual_age(raw: Any) -> float | None:
    if isinstance(raw, dict):
        for key in ("value", "years", "age"):
            value = _number(raw.get(key))
            if value is not None:
                return value
        return None
    return _number(raw)


def assert_owner(assessment: dict[str, Any], user_id: int) -> None:
    if str(assessment.get("app_user_id") or "") != app_user_key(user_id):
        raise BioageError("报告不属于当前登录用户", status=403, detail="report_ownership_mismatch")


def normalize_assessment(raw: dict[str, Any], *, user_id: int) -> dict[str, Any]:
    assert_owner(raw, user_id)
    ppg = raw.get("ppg_age") if isinstance(raw.get("ppg_age"), dict) else {}
    ppg_value = _number(ppg.get("value"))
    ppg_status = str(ppg.get("status") or "unknown")
    release_status = str(ppg.get("release_status") or "")
    data_kind = str(raw.get("data_kind") or "")
    # APP_PPG_REAL_OUTPUT_V1.md 明确要求：
    #   "APP 只从 value 取展示数值，不回退到 research_value"
    # value 为 null 时显示提示，不取 research_value 替代。
    released_for_display = release_status in {"released", "production", "consumer_released"}
    experimental_real_output = (
        data_kind == "real"
        and release_status == "experimental_real_output"
        and ppg_status == "real_estimate_unvalidated"
    )
    synthetic_fixture = data_kind == "synthetic" and ppg_status == "synthetic_example"
    # 1.5 permits the explicitly labelled, unvalidated real output. The client
    # still reads value only and never substitutes research_value.
    safe_to_display = ppg_value is not None and (released_for_display or experimental_real_output or synthetic_fixture)
    diagnostics=ppg.get('diagnostics') if isinstance(ppg.get('diagnostics'),dict) else {}
    if type(diagnostics.get('result_available')) is bool:
        safe_to_display = diagnostics['result_available'] and ppg_value is not None
    display_ppg_value = ppg_value if safe_to_display else None
    method = str(ppg.get("method") or "")
    actual_age = _actual_age(raw.get("actual_age"))
    daily = raw.get("daily") if isinstance(raw.get("daily"), dict) else {}
    selection = ppg.get("selection") if isinstance(ppg.get("selection"), dict) else {}
    selected_group = selection.get("selected_group") if isinstance(selection.get("selected_group"), dict) else {}
    sampled_at = selected_group.get("latest_window_end") or daily.get("end") or raw.get("assessment_at")
    diagnostic_keys = {
        "record_id", "event_at", "sensor_channel", "wavelength_nm", "sampling_hz", "sample_count",
        "window_start", "window_end", "missing_fields", "selected", "valid_beats", "candidate_beats",
        "consistent_fraction", "clipped_fraction", "group_fingerprint", "reason_codes",
    }
    quality = [{key: value for key, value in item.items() if key in diagnostic_keys}
               for item in (ppg.get("quality") or []) if isinstance(item, dict)]
    ppg_history = []
    points = raw.get("ppg_age_points") if isinstance(raw.get("ppg_age_points"), list) else []
    for point in points:
        if not isinstance(point, dict):
            continue
        point_value = _number(point.get("value"))
        point_date = point.get("assessment_at") or point.get("assessment_local_date")
        if point_value is not None and point_date and (released_for_display or experimental_real_output or synthetic_fixture):
            ppg_history.append({
                "sampledAt": str(point_date),
                "value": point_value,
                "version": str(ppg.get("model_id") or ""),
                "anchorId": str(point.get("anchor_id") or ""),
            })
    return {
        "assessmentId": str(raw.get("assessment_id") or ""),
        "inputSnapshotId": str(raw.get("input_snapshot_id") or ""),
        "selectionRevision": int(raw.get("selection_revision") or 0),
        "dataKind": data_kind,
        "actualAge": actual_age,
        "biologicalAge": display_ppg_value if safe_to_display else None,
        "ageGap": round(display_ppg_value - actual_age, 1) if safe_to_display and actual_age is not None else None,
        "status": "available" if safe_to_display else ("insufficient_data" if ppg_status in {"insufficient_data", "unavailable"} else "review_required"),
        "ppgAge": display_ppg_value,
        "ppgStatus": ppg_status,
        "ppgQuality": quality,
        "ppgDiagnostics": diagnostics,
        "ppgAgeAdjustment": ppg.get("age_adjustment"),
        "ppgSelection": selection,
        "ppgPolicy": ppg.get("policy") if isinstance(ppg.get("policy"), dict) else {},
        "ppgWindow": ppg.get("window") if isinstance(ppg.get("window"), dict) else {},
        "realOutputEnabled": ppg.get("real_output_enabled") if isinstance(ppg.get("real_output_enabled"), bool) else None,
        "method": method,
        "methodLabel": "PPG 年龄研究估计",
        "sampledAt": sampled_at,
        "version": str(ppg.get("model_id") or raw.get("report_version") or raw.get("schema_version") or ""),
        "reportVersion": str(raw.get("report_version") or ""),
        "releaseStatus": release_status,
        "valueKind": str(ppg.get("value_kind") or ""),
        "targetPopulationValidationStatus": str(ppg.get("target_population_validation_status") or ""),
        "validationLabel": "PPG 年龄研究估计（设备及目标人群未经验证）" if experimental_real_output else "",
        "ppgHistory": ppg_history,
        "evidenceStatus": str(ppg.get("device_validation_status") or ""),
        "qualityFlags": raw.get("quality_flags") if isinstance(raw.get("quality_flags"), list) else [],
        "recommendations": raw.get("recommendations") if isinstance(raw.get("recommendations"), list) else [],
        "pdfs": raw.get("pdfs") if isinstance(raw.get("pdfs"), dict) else {},
        "safeToDisplay": safe_to_display,
        "disclaimer": (
            "PPG 年龄研究估计，设备及目标人群未经验证；仅用于趋势参考，"
            "不是临床生物年龄、诊断、器官真实年龄、寿命或已证实的抗衰效果。"
        ),
    }


def capabilities() -> dict[str, Any]:
    raw = _json("/api/app-bioage-v1/capabilities")
    ppg = raw.get("ppg_age") if isinstance(raw.get("ppg_age"), dict) else {}
    return {"processingVersion": ppg.get("processing_version"),
            "perWindowDiagnostics": ppg.get("per_window_diagnostics") is True,
            "realConsumerValue": ppg.get("real_consumer_value"),
            "requiredDisplayLabel": ppg.get("required_display_label")}


def latest(user_id: int, data_kind: str = "real") -> dict[str, Any]:
    user = urllib.parse.quote(app_user_key(user_id), safe="")
    raw = _json(f"/api/app-bioage-v1/users/{user}/latest?data_kind={urllib.parse.quote(data_kind)}")
    return normalize_assessment(raw, user_id=user_id)


def assess(user_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """POST /assessments with real PPG waveform support.

    Supports data_kind=real + ppg_age_research consent and kind=ppg_window
    observations containing real sampling rate / wavelength / device model.
    Returns normalized assessment with ppg_age.value and status=real_estimate_unvalidated
    for real data that passes quality checks.
    """
    app_user = urllib.parse.quote(app_user_key(user_id), safe="")
    data_kind = payload.get("data_kind") or data_kind_for_user(user_id)
    payload = dict(payload, app_user_id=app_user, data_kind=data_kind)
    raw = _json("/api/app-bioage-v1/assessments", method="POST", payload=payload)
    return normalize_assessment(raw, user_id=user_id)


def assessment(user_id: int, assessment_id: str) -> dict[str, Any]:
    rid = urllib.parse.quote(str(assessment_id), safe="")
    user = urllib.parse.quote(app_user_key(user_id), safe="")
    data_kind = urllib.parse.quote(data_kind_for_user(user_id), safe="")
    raw = _json(f"/api/app-bioage-v1/assessments/{rid}?app_user_id={user}&data_kind={data_kind}")
    return normalize_assessment(raw, user_id=user_id)


def timeline(user_id: int, data_kind: str = "real") -> dict[str, Any]:
    # v1.4 freezes the displayable PPG series into ppg_age_points on the
    # assessment. The legacy timeline/trend_points belong to blood PhenoAge
    # and must not be mixed into the PPG chart.
    report = latest(user_id, data_kind)
    items = report.get("ppgHistory") if isinstance(report.get("ppgHistory"), list) else []
    return {"items": items, "count": len(items)}


def pdf(user_id: int, assessment_id: str, kind: str) -> tuple[bytes, str]:
    # Read JSON first so object ownership is verified before any PDF bytes leave the service.
    assessment(user_id, assessment_id)
    suffix = "collection-guide.pdf" if kind == "collection-guide" else "report.pdf"
    raw, content_type = _request(f"/api/app-bioage-v1/assessments/{urllib.parse.quote(assessment_id, safe='')}/{suffix}", accept="application/pdf")
    if "application/pdf" not in content_type.lower() or not raw.startswith(b"%PDF"):
        raise BioageError("上游报告文件格式不正确", detail="invalid_pdf_response")
    return raw, "application/pdf"
