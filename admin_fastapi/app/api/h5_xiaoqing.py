"""H5-facing read models built from existing QKeer app services.

This module intentionally contains no BLE, raw-frame, or new business-table logic.
It provides stable display DTOs while reusing the current authenticated app user.
Ticket exchange will replace the temporary App-token dependency in a later phase.
"""

from datetime import date, datetime, timedelta, timezone
import logging
import asyncio
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, UploadFile
from sqlalchemy.orm import Session

from app.api.app import (
    app_user,
    current_device,
    daily_summary,
    get_user_girl_health_all,
    growth_girlfriend_context_payload,
    health_index_payload,
    recent_summaries,
    summaries_between,
)
from app.core.responses import success
from app.db.redis import get_redis
from app.db.session import get_db
from app.services import ai_growth, bioage_client, bioage_consent, health, metabolic_client, test_strip_recognition
from app.services import app_auth, bioage_onboarding, lifestyle_reports, bioage_demo, ppg_sampling, bioage_display


router = APIRouter(prefix="/h5/xiaoqing", tags=["h5-xiaoqing"])
auth_router = APIRouter(tags=["h5-auth"])
bioage_logger = logging.getLogger("qkeer.bioage")


@router.post("/test-strip/recognize")
async def h5_test_strip_recognize(file: UploadFile, user: dict = Depends(app_user)):
    """Read an INDICAID strip without retaining the uploaded source photo."""
    try:
        content = await file.read()
        return success(test_strip_recognition.recognize(content, file.content_type, file.filename))
    except test_strip_recognition.TestStripRecognitionError as exc:
        return success({"status": "error", "message": str(exc), "release": test_strip_recognition.RELEASE})


async def _ppg_assessment_time(window_end: datetime) -> datetime:
    """Use actual server time after the capture; tolerate only small clock skew."""
    now = datetime.now(timezone.utc)
    ahead = (window_end - now).total_seconds()
    if ahead > 5:
        raise HTTPException(status_code=422, detail={"code": "ppg_capture_clock_ahead",
            "message": "采集结束时间超前，请校准手机和服务器时钟后重试。"})
    if ahead > 0:
        await asyncio.sleep(ahead + 0.05)
        now = datetime.now(timezone.utc)
        if now < window_end:
            raise HTTPException(status_code=422, detail={"code": "ppg_capture_clock_ahead",
                "message": "服务器时钟异常，请联系支持核对。"})
    return now


def _bioage_http_error(exc: bioage_client.BioageError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail={"code": exc.detail, "message": str(exc), "upstreamRequestId": exc.request_id})


def _ppg_result_message(report: dict[str, Any]) -> str:
    status = str(report.get("ppgStatus") or "")
    if status == "hardware_confirmation_required":
        missing = sorted({str(field) for item in report.get("ppgQuality", []) for field in item.get("missing_fields", [])})
        fields = "、".join(missing)
        return "本次候选 PPG 段均存在硬件参数缺项，暂不能计算。" + (f"待确认：{fields}。" if fields else "请查看逐段诊断中的 missing_fields。")
    if status in {"model_unavailable", "processing_unavailable"}:
        return "PPG 数据已收到，但算法模型当前不可用，请联系服务端运维检查模型和运行依赖。"
    if status in {"quality_insufficient", "quality_failed", "insufficient_quality", "insufficient_data"}:
        return "PPG 数据已收到，但本次波形质量未通过，请保持静止并重新检测。"
    if status in {"consent_required", "authorization_required"}:
        return "PPG 数据已收到，但上游研究授权未通过，请重新确认授权。"
    if status == "device_validation_required":
        return "上游真实年龄输出开关已关闭，当前不展示研究候选值。"
    if status == "disabled":
        return "上游 PPG 推理当前已停用，请联系服务端运维核对。"
    if status == "no_ppg":
        return "授权时间和评估窗口内没有可用的 PPG 记录，请完成采集后重新评估。"
    return "PPG 数据已收到，但算法尚未生成可展示的年龄数值。"


def _log_ppg_diagnostics(report: dict[str, Any], request_id: str) -> None:
    selection = report.get("ppgSelection") or {}
    selected = selection.get("selected_group") or {}
    bioage_logger.warning("PPG diagnostic request_id=%s assessment_id=%s status=%s release=%s selected_channel=%s latest_window_end=%s window=%s policy=%s",
        request_id, report.get("assessmentId"), report.get("ppgStatus"), report.get("releaseStatus"),
        (selected.get("parameters") or {}).get("sensor_channel"), selected.get("latest_window_end"),
        report.get("ppgWindow"), report.get("ppgPolicy"))
    for item in report.get("ppgQuality", []):
        bioage_logger.warning("PPG window diagnostic request_id=%s assessment_id=%s diagnostic=%s", request_id, report.get("assessmentId"), item)


@router.get("/bioage/capabilities")
def h5_bioage_capabilities(user: dict = Depends(app_user)):
    try:
        return success(bioage_client.capabilities())
    except bioage_client.BioageError as exc:
        raise _bioage_http_error(exc) from exc


def _bioage_profile_readiness(user: dict) -> dict[str, Any]:
    birthday = str(user.get("birthday") or "").strip()
    return {
        "birthdayAvailable": bool(birthday),
        "sexAvailable": user.get("sex") not in (None, ""),
        "heightAvailable": user.get("height") not in (None, ""),
        "weightAvailable": user.get("weight") not in (None, ""),
        "timezone": "Asia/Shanghai",
        # No production raw-waveform adapter exists in this service yet.
        "rawPpgAvailable": False,
        "missingRequiredFields": [] if birthday else ["birthday"],
    }


@router.get("/bioage/consent")
def h5_bioage_consent(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    consent = bioage_consent.get_consent(db, int(user["id"]))
    return success({
        "granted": bioage_consent.is_current(consent),
        "consent": consent,
        "profile": _bioage_profile_readiness(user),
        "notice": "PPG 年龄是未经设备及目标人群验证的研究估计，不是诊断、临床生物年龄或抗衰疗效证明。",
    })


@router.post("/bioage/consent")
async def h5_grant_bioage_consent(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    if payload.get("accepted") is not True:
        raise HTTPException(status_code=422, detail={"code": "explicit_consent_required", "message": "请明确勾选同意后再继续。"})
    profile = _bioage_profile_readiness(user)
    if profile["missingRequiredFields"]:
        raise HTTPException(status_code=422, detail={"code": "profile_incomplete", "message": "请先在 QKeer 个人资料中补充出生日期。"})
    try:
        bioage_onboarding.profile_for(user)
        consent = bioage_consent.grant_consent(db, int(user["id"]))
        onboarding = bioage_onboarding.initialize(db, user)
    except bioage_client.BioageError as exc:
        raise _bioage_http_error(exc) from exc
    return success({"granted": True, "consent": consent, "profile": profile, "onboarding": onboarding})


@router.post("/bioage/initialize")
def h5_initialize_bioage(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    if bioage_demo.report_for(user):
        return success({"state": "demo_ready", "dataKind": "synthetic", "isDemo": True})
    try:
        return success(bioage_onboarding.initialize(db, user))
    except bioage_client.BioageError as exc:
        raise _bioage_http_error(exc) from exc


@router.get("/bioage/overview")
def h5_bioage_overview(user: dict = Depends(app_user)):
    demo = bioage_demo.report_for(user)
    if demo:
        return success({"state": "report_ready", "report": demo, "history": [], "message": demo["message"]})
    user_id = int(user["id"])
    if not bioage_client.is_configured():
        return success({"state": "service_not_configured", "report": None, "history": [], "message": "生物年龄服务尚未完成服务端配置。"})
    data_kind = bioage_client.data_kind_for_user(user_id)
    try:
        report = bioage_client.latest(user_id, data_kind)
        report = bioage_display.present(report)
        history = report.get("ppgHistory", [])
    except bioage_client.BioageError as exc:
        if exc.status in {404, 422}:
            return success({"state": "collection_needed", "report": None, "history": [], "message": "授权已完成，当前还没有可用于生成年龄结果的 PPG 评估记录。请保持佩戴并完成数据同步。"})
        raise _bioage_http_error(exc) from exc
    state = "report_ready" if report.get("safeToDisplay") else ("collection_needed" if report.get("status") == "insufficient_data" else "review_required")
    message = None
    if not report.get("safeToDisplay"):
        if report.get("status") == "insufficient_data":
            message = "当前有效 PPG 数据不足，完成更多戒指采集后可再次生成。"
        else:
            message = _ppg_result_message(report)
    return success({"state": state, "report": report, "history": history, "message": message})


@router.post("/bioage/recalculate")
def h5_bioage_recalculate(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    """Re-evaluate previously uploaded real PPG windows for the signed-in user."""
    user_id = int(user["id"])
    consent = bioage_consent.get_consent(db, user_id)
    if not bioage_consent.is_current(consent):
        raise HTTPException(status_code=403, detail={"code": "ppg_consent_required", "message": "请先完成 PPG 生物年龄授权。"})
    demo = bioage_demo.report_for(user)
    if demo:
        return success(demo)
    try:
        bioage_onboarding.initialize(db, user)
        report = bioage_client.assess(user_id, {
            "schema_version": "app-bioage-1.0",
            "data_kind": bioage_client.data_kind_for_user(user_id),
            "idempotency_key": f"h5-ppg-recalculate-{uuid4().hex}",
            "observations": [],
        })
        _log_ppg_diagnostics(report, "recalculate")
        report["message"] = None if report.get("safeToDisplay") else _ppg_result_message(report)
        return success(bioage_display.present(report))
    except bioage_client.BioageError as exc:
        raise _bioage_http_error(exc) from exc


def _ppg_numeric_samples(value: Any, field: str) -> list[float]:
    if not isinstance(value, list):
        raise HTTPException(status_code=422, detail={"code": "invalid_ppg_payload", "message": f"{field} 必须是采样数组。"})
    if not 100 <= len(value) <= 61440:
        raise HTTPException(status_code=422, detail={"code": "invalid_ppg_length", "message": f"{field} 采样点数量必须在 100 到 61440 之间。"})
    samples: list[float] = []
    for item in value:
        try:
            number = float(item)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail={"code": "invalid_ppg_sample", "message": f"{field} 包含无效采样值。"}) from exc
        if number != number or abs(number) == float("inf"):
            raise HTTPException(status_code=422, detail={"code": "invalid_ppg_sample", "message": f"{field} 包含无效采样值。"})
        samples.append(number)
    return samples


@router.post("/bioage/ppg-assess")
async def h5_bioage_ppg_assess(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    """Validate a real L19 waveform collected by the signed-in mini program and assess it upstream."""
    user_id = int(user["id"])
    request_id = uuid4().hex[:16]
    consent = bioage_consent.get_consent(db, user_id)
    if not bioage_consent.is_current(consent):
        raise HTTPException(status_code=403, detail={"code": "ppg_consent_required", "message": "请先完成 PPG 生物年龄授权。"})
    demo = bioage_demo.report_for(user)
    birthday = str(user.get("birthday") or "").strip()[:10]
    if not birthday:
        raise HTTPException(status_code=422, detail={"code": "profile_incomplete", "message": "请先在 QKeer 个人资料中补充出生日期。"})

    payload = await request.json()
    red_samples = _ppg_numeric_samples(payload.get("red_samples"), "red_samples")
    infrared_samples = _ppg_numeric_samples(payload.get("infrared_samples"), "infrared_samples")
    acceleration_x = _ppg_numeric_samples(payload.get("acceleration_x"), "acceleration_x")
    acceleration_y = _ppg_numeric_samples(payload.get("acceleration_y"), "acceleration_y")
    acceleration_z = _ppg_numeric_samples(payload.get("acceleration_z"), "acceleration_z")
    lengths = {len(red_samples), len(infrared_samples), len(acceleration_x), len(acceleration_y), len(acceleration_z)}
    if len(lengths) != 1:
        raise HTTPException(status_code=422, detail={"code": "ppg_channel_length_mismatch", "message": "PPG 与加速度通道采样点数量不一致。"})

    sample_rate = int(payload.get("sample_rate_hz") or 0)
    duration_seconds = int(payload.get("duration_seconds") or 0)
    if not 20 <= sample_rate <= 512 or not 15 <= duration_seconds <= 120:
        raise HTTPException(status_code=422, detail={"code": "invalid_ppg_window", "message": "PPG 采样率或采集时长不符合接口范围。"})
    if abs(len(infrared_samples) - sample_rate * duration_seconds) > sample_rate * 2:
        raise HTTPException(status_code=422, detail={"code": "ppg_duration_mismatch", "message": "采样点数量与采集时长不一致，请重新采集。"})

    captured_at_text = str(payload.get("captured_at") or "").strip()
    try:
        captured_at = datetime.fromisoformat(captured_at_text.replace("Z", "+00:00"))
        if captured_at.tzinfo is None:
            raise ValueError("timezone required")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_capture_time", "message": "采集时间必须包含时区。"}) from exc
    # The capture timer can stop between packets (e.g. 5960 points at 100 Hz).
    # Upstream requires the waveform window to match its samples, not the
    # rounded UI countdown. Preserve every actual sample without padding.
    waveform_duration_seconds = len(infrared_samples) / sample_rate
    if not 15 <= waveform_duration_seconds <= 120:
        raise HTTPException(status_code=422, detail={"code": "invalid_ppg_actual_duration", "message": "实际波形时长必须在15到120秒之间，不能用补点凑时长。"})
    window_start = captured_at - timedelta(seconds=waveform_duration_seconds)
    capture_id = uuid4().hex
    source_sample_rate = sample_rate
    source_count = len(infrared_samples)
    adapted = source_sample_rate in {25, 50}
    ppg_sampling.save_source(db, capture_id, user_id, source_sample_rate, {
            key: payload.get(key) for key in ("sample_rate_hz", "duration_seconds", "captured_at",
                "device_model", "firmware_version", "capture_diagnostics", "red_samples", "infrared_samples",
                "acceleration_x", "acceleration_y", "acceleration_z")})
    if adapted:
        diagnostics = payload.get("capture_diagnostics") or {}
        if not isinstance(diagnostics, dict) or diagnostics.get("missing_frames", 0) or diagnostics.get("out_of_order_frames", 0):
            ppg_sampling.mark_result(db, capture_id, {"status": "rejected", "errorCode": "ppg_capture_gaps"})
            raise HTTPException(status_code=422, detail={"code": "ppg_capture_gaps", "message": "采集存在丢包或乱序，请重新检测；不会用插值补齐缺口。"})
        red_samples = ppg_sampling.to_50(red_samples, source_sample_rate)
        infrared_samples = ppg_sampling.to_50(infrared_samples, source_sample_rate)
        acceleration_x = ppg_sampling.to_50(acceleration_x, source_sample_rate)
        acceleration_y = ppg_sampling.to_50(acceleration_y, source_sample_rate)
        acceleration_z = ppg_sampling.to_50(acceleration_z, source_sample_rate)
        sample_rate = 50
    if demo:
        ppg_sampling.mark_result(db, capture_id, {"status": "demo", "assessmentId": demo["assessmentId"], "biologicalAge": demo["biologicalAge"], "isDemo": True})
        return success({"requestId": request_id, "state": "report_ready", "report": demo, "message": demo["message"]})
    processing_version = ("l19-source25-to50-linear-endhold-v1" if source_sample_rate == 25
                          else "l19-source50-native-v1" if source_sample_rate == 50
                          else "l19-0x32-0x01-raw-v1")
    def ppg_observation(channel: str, samples: list[float]) -> dict[str, Any]:
        return {
        "id": f"qkeer-l19-ppg-{channel}-{capture_id}",
        "kind": "ppg_window",
        "event_at": captured_at.isoformat(),
        "payload": {
            "format_version": "ppg-raw-window-1.0",
            "window_start": window_start.isoformat(),
            "window_end": captured_at.isoformat(),
            "samples": samples,
            "sampling_hz": sample_rate,
            # Temporary operator-specified defaults, 2026-10-19: both channels
            # use 525 nm / positive pending hardware documentation confirmation.
            "wavelength_nm": 525,
            "optical_mode": "reflection",
            "pulse_direction": "positive",
            "sensor_channel": channel,
            "unit": "adc_counts",
            "device_model": str(payload.get("device_model") or "QkeerRingL19")[:100],
            "device_id": f"qkeer-device-{user_id}",
            "firmware_version": str(payload.get("firmware_version") or "unknown")[:100],
            "signal_processing_version": processing_version,
            "motion_state": str(payload.get("motion_state") or "unknown"),
            "gain_constant": bool(payload.get("gain_constant")),
            "qc_pass": bool(payload.get("qc_pass")),
        },
    }
    upstream = {
        "schema_version": "app-bioage-1.0",
        "data_kind": "real",
        "idempotency_key": f"h5-ppg-capture-{capture_id}",
        "assessment_at": datetime.now(timezone.utc).isoformat(),
        "window_days": 28,
        # Keep both actual optical channels in the encrypted upstream snapshot;
        # the model decides which eligible window/channel can be used.
        "observations": [ppg_observation("red", red_samples), ppg_observation("infrared", infrared_samples)],
    }
    # Production Gunicorn commonly runs at WARNING, so keep one sanitized line
    # at warning level for each submission. Never log raw waveform or tokens.
    bioage_logger.warning(
        "PPG assess start request_id=%s user_id=%s samples=%s sample_rate=%s duration=%s device_model=%s motion_state=%s",
        request_id,
        user_id,
        len(infrared_samples),
        sample_rate,
        duration_seconds,
        str(payload.get("device_model") or "QkeerRingL19")[:100],
        str(payload.get("motion_state") or "unknown")[:30],
    )
    bioage_logger.warning("PPG sampling request_id=%s source_hz=%s source_points=%s target_hz=%s target_points=%s processing=%s", request_id, source_sample_rate, source_count, sample_rate, len(infrared_samples), processing_version)
    try:
        bioage_onboarding.initialize(db, user)
        # Initialization may take time. Generate the cutoff immediately before
        # assessment, and wait out small device clock skew without rewriting data.
        upstream["assessment_at"] = (await _ppg_assessment_time(captured_at)).isoformat()
        report = bioage_client.assess(user_id, upstream)
        _log_ppg_diagnostics(report, request_id)
        report = bioage_display.present(report)
        ppg_sampling.mark_result(db, capture_id, {"status": report.get("ppgStatus") or report.get("status"), "assessmentId": report.get("assessmentId"), "biologicalAge": report.get("biologicalAge"), "rawBiologicalAge": report.get("rawBiologicalAge")})
        state = "report_ready" if report.get("safeToDisplay") else "review_required"
        message = None if report.get("safeToDisplay") else _ppg_result_message(report)
        bioage_logger.warning(
            "PPG assess result request_id=%s user_id=%s assessment_id=%s state=%s ppg_status=%s release_status=%s quality_flags=%s",
            request_id,
            user_id,
            report.get("assessmentId"),
            state,
            report.get("ppgStatus"),
            report.get("releaseStatus"),
            report.get("qualityFlags"),
        )
        return success({"requestId": request_id, "state": state, "message": message, "report": report, "capture": {"sampleCountPerChannel": len(infrared_samples), "sampleRateHz": sample_rate, "sourceSampleRateHz": source_sample_rate, "sourceSampleCountPerChannel": source_count, "resampled": source_sample_rate == 25, "processingVersion": processing_version, "captureId": capture_id, "durationSeconds": waveform_duration_seconds, "channels": ["red", "infrared"]}})
    except bioage_client.BioageError as exc:
        ppg_sampling.mark_result(db, capture_id, {"status": "upstream_failed", "errorCode": exc.detail})
        bioage_logger.warning(
            "PPG assess failed request_id=%s user_id=%s status=%s detail=%s",
            request_id,
            user_id,
            exc.status,
            exc.detail,
        )
        raise HTTPException(status_code=exc.status, detail={"code": exc.detail, "message": str(exc), "requestId": request_id}) from exc


@router.get("/metabolic/capabilities")
def h5_metabolic_capabilities(user: dict = Depends(app_user)):
    try:
        data = metabolic_client.capabilities()
        return success({
            "schemaVersion": data.get("schema_version"),
            "realModelRelease": data.get("real_model_release"),
            "consumerRelease": bool(data.get("consumer_release")),
            "clinicalValidation": bool(data.get("clinical_validation")),
        })
    except bioage_client.BioageError as exc:
        raise _bioage_http_error(exc) from exc


@router.get("/metabolic/overview")
def h5_metabolic_overview(user: dict = Depends(app_user)):
    user_id = int(user["id"])
    try:
        return success(metabolic_client.overview(user_id, bioage_client.data_kind_for_user(user_id)))
    except bioage_client.BioageError as exc:
        if exc.status == 404:
            return success({"state": "no_assessment", "report": None})
        raise _bioage_http_error(exc) from exc


@router.get("/bioage/reports/{assessment_id}")
def h5_bioage_report(assessment_id: str, user: dict = Depends(app_user)):
    try:
        return success(bioage_display.present(bioage_client.assessment(int(user["id"]), assessment_id)))
    except bioage_client.BioageError as exc:
        raise _bioage_http_error(exc) from exc


@router.get("/bioage/history")
def h5_bioage_history(user: dict = Depends(app_user)):
    if bioage_demo.report_for(user):
        return success({"items": [], "count": 0, "isDemo": True, "dataKind": "synthetic"})
    try:
        report = bioage_display.present(bioage_client.latest(int(user["id"]), "real"))
        items = report.get("ppgHistory", [])
        return success({"items": items, "count": len(items)})
    except bioage_client.BioageError as exc:
        raise _bioage_http_error(exc) from exc


@router.get("/bioage/reports/{assessment_id}/pdf/{kind}")
def h5_bioage_pdf(assessment_id: str, kind: str, user: dict = Depends(app_user)):
    if kind not in {"collection-guide", "report"}:
        raise HTTPException(status_code=404, detail="不支持的报告类型")
    try:
        body, content_type = bioage_client.pdf(int(user["id"]), assessment_id, kind)
    except bioage_client.BioageError as exc:
        raise _bioage_http_error(exc) from exc
    filename = "bioage-collection-guide.pdf" if kind == "collection-guide" else "bioage-report.pdf"
    return Response(content=body, media_type=content_type, headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "private, no-store"})


@auth_router.post("/app/h5/session/create")
async def create_h5_session_ticket(
    request: Request,
    user: dict = Depends(app_user),
    redis=Depends(get_redis),
):
    payload = await request.json()
    app_access_token = str(request.headers.get("Authorization") or request.headers.get("token") or "").strip()
    return success(app_auth.create_h5_ticket(
        redis,
        user,
        str(payload.get("sceneId") or ""),
        app_access_token,
    ))


@auth_router.post("/h5/auth/exchange")
@auth_router.post("/app/h5/auth/exchange")
async def exchange_h5_session_ticket(
    request: Request,
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
):
    payload = await request.json()
    ticket = str(payload.get("ticket") or "").strip()
    if not ticket:
        raise app_auth.AppAuthError("H5 ticket 不能为空")
    return success(app_auth.exchange_h5_ticket(db, redis, ticket))


def _number(value: Any, default: float | None = None) -> float | None:
    try:
        return float(value) if value is not None else default
    except (TypeError, ValueError):
        return default


def _integer(value: Any, default: int | None = None) -> int | None:
    number = _number(value)
    return round(number) if number is not None else default


def _score_level(score: int) -> str:
    if score >= 85:
        return "excellent"
    if score >= 70:
        return "good"
    if score >= 55:
        return "fair"
    return "low"


def _score_text(score: int) -> str:
    return {
        "excellent": "状态极佳",
        "good": "状态良好",
        "fair": "状态一般",
        "low": "状态偏低",
    }[_score_level(score)]


def _freshness(summary: dict[str, Any]) -> dict[str, Any]:
    measured_at = summary.get("recordDate")
    synced_at = summary.get("updateTime") or summary.get("createTime")
    return {
        "measuredAt": str(measured_at or "") or None,
        "lastSyncTime": str(synced_at or "") or None,
        "completeness": "complete" if summary else "missing",
    }


def _bounded_score(value: Any) -> int | None:
    score = _integer(value)
    return max(0, min(100, score)) if score is not None else None


def _average_score(summary: dict[str, Any], *keys: str) -> int | None:
    values = [_bounded_score(summary.get(key)) for key in keys]
    available = [value for value in values if value is not None]
    return round(sum(available) / len(available)) if available else None


def _score_status(score: int | None) -> str:
    if score is None:
        return "数据不足"
    if score >= 85:
        return "优秀"
    if score >= 70:
        return "良好"
    if score >= 55:
        return "一般"
    return "待改善"


def _today_cards(summary: dict[str, Any]) -> list[dict[str, Any]]:
    # Keep the same score semantics as /app/data/balanceScore. Raw stress,
    # steps, or the number of available vital fields are not comparable scores.
    stress_score = _bounded_score(summary.get("stressScore"))
    stress_source = "algorithm"
    if stress_score is None:
        stress = _number(summary.get("stressAvg"))
        stress_score = _bounded_score(100 - stress) if stress is not None else None
        stress_source = "derived_from_stress_avg" if stress is not None else "missing"

    sleep_score = _bounded_score(summary.get("sleepScore"))
    activity_score = _bounded_score(summary.get("motionScore"))
    activity_source = "algorithm"
    steps = _integer(
        summary.get("stepCount")
        if summary.get("stepCount") is not None
        else summary.get("totalSteps", summary.get("steps"))
    )
    if activity_score is None and steps is not None:
        activity_score = _bounded_score(steps / 60)
        activity_source = "derived_from_steps"
    elif activity_score is None:
        activity_source = "missing"

    vital_score = _average_score(summary, "heartRateScore", "spo2Score", "temperatureScore", "hrvScore")
    return [
        {
            "type": "stress",
            "title": "心情与压力",
            "status": _score_status(stress_score),
            "value": stress_score,
            "unit": "分",
            "summary": f"压力恢复评分 {_score_status(stress_score)}，分数越高状态越好。",
            "available": stress_score is not None,
            "scoreSource": stress_source,
        },
        {
            "type": "sleep",
            "title": "昨夜睡眠",
            "status": _score_status(sleep_score),
            "value": sleep_score,
            "unit": "分",
            "summary": f"睡眠综合评分 {_score_status(sleep_score)}，结合时长、分期和规律性。",
            "available": sleep_score is not None,
            "scoreSource": "algorithm" if sleep_score is not None else "missing",
        },
        {
            "type": "activity",
            "title": "今日活动",
            "status": _score_status(activity_score),
            "value": activity_score,
            "unit": "分",
            "summary": f"活动评分 {_score_status(activity_score)}" + (f"，今日 {steps} 步。" if steps is not None else "。"),
            "available": activity_score is not None,
            "scoreSource": activity_source,
        },
        {
            "type": "cardio",
            "title": "身体信号",
            "status": _score_status(vital_score),
            "value": vital_score,
            "unit": "分",
            "summary": f"生命体征综合评分 {_score_status(vital_score)}，仅用于趋势观察。",
            "available": vital_score is not None,
            "scoreSource": "algorithm" if vital_score is not None else "missing",
        },
    ]


@router.get("/today")
def h5_today(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    summary = daily_summary(db, user_id, date.today().isoformat(), calculate_if_missing=False) or daily_summary(
        db, user_id, calculate_if_missing=False
    ) or {}
    health_index = health_index_payload(db, user_id)
    ai_context = growth_girlfriend_context_payload(db, user_id)
    score = _integer(summary.get("healthScore"), _integer(health_index.get("habitScore", {}).get("score"), 0)) or 0
    stress = _integer(summary.get("stressAvg"))
    hint = {
        "id": "breathing-3m",
        "title": "3 分钟深呼吸",
        "reason": "压力偏高时适合先让身体降速" if stress is not None and stress >= 60 else "用短时呼吸练习保持今天的节奏",
        "durationMinutes": 3,
    }
    return success({
        "vitalityScore": score,
        "scoreLevel": _score_level(score),
        "scoreText": _score_text(score),
        **_freshness(summary),
        "cards": _today_cards(summary),
        "aiSummary": ai_context.get("answer", {}).get("text"),
        "aiBasis": ai_context.get("answer", {}).get("basis", []),
        "confidence": ai_context.get("answer", {}).get("confidence", "low"),
        "interventionHint": hint,
        "dataQuality": {"source": "health_daily_summary", "isDerived": True},
        "disclaimer": "健康分析仅供生活方式参考，不作为诊断、治疗或预防依据。",
    })


@router.get("/cycle/overview")
def h5_cycle_overview(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    raw_response = get_user_girl_health_all(user, db)
    raw = raw_response.get("data") if isinstance(raw_response, dict) else None
    if not isinstance(raw, dict):
        raw = {}
    profile = raw.get("profile") if isinstance(raw.get("profile"), dict) else {}
    last_start = raw.get("lastMenstrualStartDate") or profile.get("lastMenstrualStartDate")
    cycle_length = _integer(raw.get("cycleLength") or profile.get("cycleLength"), 28) or 28
    day_index = None
    if last_start:
        try:
            day_index = (date.today() - date.fromisoformat(str(last_start)[:10])).days % max(cycle_length, 1) + 1
        except ValueError:
            day_index = None
    phase = "unknown"
    if day_index is not None:
        if day_index <= 5:
            phase = "period"
        elif day_index <= 12:
            phase = "follicular"
        elif day_index <= 16:
            phase = "ovulation_window"
        elif day_index >= max(cycle_length - 5, 17):
            phase = "pms"
        else:
            phase = "luteal"
    phase_text = {
        "period": "预计处于经期",
        "follicular": "预计处于卵泡期",
        "ovulation_window": "预计处于排卵相关窗口",
        "luteal": "预计处于黄体期",
        "pms": "预计处于 PMS 高发阶段",
        "unknown": "周期数据不足",
    }[phase]
    return success({
        "currentPhase": phase,
        "phaseText": phase_text,
        "cycleDay": day_index,
        "cycleLength": cycle_length,
        "lastMenstrualStartDate": last_start,
        "confidence": "medium" if last_start and raw.get("records") else "low",
        "prediction": raw.get("predictedCycle") or {},
        "calendarMarks": raw.get("calendarMarks") or [],
        "temperatureRecords": raw.get("records") or [],
        "profile": profile,
        "dataQuality": {"recordCount": len(raw.get("records") or []), "isAuxiliaryEstimate": True},
        "insight": f"{phase_text}。周期提示基于历史记录和趋势辅助估计。",
        "disclaimer": "排卵期提示不可作为避孕、备孕或医疗依据。",
    })


def _trend(items: list[dict[str, Any]], field: str) -> list[dict[str, Any]]:
    return [
        {"date": str(item.get("recordDate") or ""), "value": _number(item.get(field))}
        for item in reversed(items)
        if item.get(field) is not None
    ]


def _insight_dimensions(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    latest = items[0] if items else {}
    return {
        "sleep": {
            "title": "睡眠实验室",
            "score": _integer(latest.get("sleepScore")),
            "current": {"totalMinutes": _integer(latest.get("sleepTotalTime") or latest.get("sleepTotalMinutes"))},
            "trend7d": _trend(items, "sleepScore"),
        },
        "stress": {
            "title": "压力与情绪",
            "score": _integer(latest.get("stressScore")),
            "current": {"stress": _number(latest.get("stressAvg")), "hrv": _number(latest.get("hrvAvg"))},
            "trend7d": _trend(items, "stressAvg"),
        },
        "activity": {
            "title": "运动与恢复",
            "score": _integer(latest.get("motionScore")),
            "current": {"steps": _integer(latest.get("stepCount"), 0)},
            "trend7d": _trend(items, "motionScore"),
        },
        "cardio": {
            "title": "心血管健康",
            "score": _integer(latest.get("heartRateScore")),
            "current": {
                "heartRate": _number(latest.get("heartRateAvg")),
                "hrv": _number(latest.get("hrvAvg")),
                "spo2": _number(latest.get("spo2Avg")),
                "temperature": _number(latest.get("temperatureAvg")),
            },
            "trend7d": _trend(items, "heartRateAvg"),
        },
    }


@router.get("/insight/overview")
def h5_insight_overview(
    days: int = Query(default=7, ge=1, le=30),
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
):
    items = recent_summaries(db, int(user["id"]), days)
    return success({
        "dimensions": _insight_dimensions(items),
        "lastSyncTime": (items[0].get("updateTime") if items else None),
        "dataCompleteness": "complete" if len(items) >= 5 else ("partial" if items else "missing"),
        "observationWindow": {
            "days": days,
            "validDays": len(items),
            "missingDays": max(0, days - len(items)),
        },
        "disclaimer": "指标仅作趋势观察，异常持续或身体明显不适时请咨询专业医生。",
    })


@router.get("/insight/lifestyle-reports")
def h5_lifestyle_history(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success({"items": lifestyle_reports.history(db, int(user["id"]))})


@router.get("/insight/lifestyle-reports/{report_date}")
def h5_saved_lifestyle_report(report_date: date, days: int = Query(default=7, ge=3, le=30),
                              user: dict = Depends(app_user), db: Session = Depends(get_db)):
    report = lifestyle_reports.read(db, int(user["id"]), report_date, days)
    if report is None:
        raise HTTPException(status_code=404, detail={"code": "report_not_found", "message": "该日期尚无已保存报告。"})
    return success(report)


@router.post("/insight/lifestyle-summary")
@router.get("/insight/lifestyle-summary", include_in_schema=False)
def h5_lifestyle_summary(days: int = Query(default=7, ge=3, le=30),
                         user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        return success(lifestyle_reports.generate(db, int(user["id"]),
            lambda start, end: summaries_between(db, int(user["id"]), start, end, refresh=True), days))
    except lifestyle_reports.ReportError as exc:
        raise HTTPException(status_code=exc.status, detail={"code": "lifestyle_report_unavailable", "message": str(exc)}) from exc
    except ai_growth.GrowthAIError as exc:
        raise HTTPException(status_code=503, detail={"code": "qwen_report_unavailable", "message": str(exc)}) from exc


@router.get("/insight/{dimension}")
def h5_insight_detail(
    dimension: str,
    days: int = Query(default=7, ge=1, le=30),
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
):
    items = recent_summaries(db, int(user["id"]), days)
    dimensions = _insight_dimensions(items)
    selected = dimensions.get(dimension)
    if selected is None:
        return success({"dimension": dimension, "available": False, "reason": "unsupported_dimension"})
    ai_context = growth_girlfriend_context_payload(db, int(user["id"]))
    return success({
        "dimension": dimension,
        "available": bool(items),
        **selected,
        "explanation": ai_context.get("answer", {}).get("text"),
        "basis": ai_context.get("answer", {}).get("basis", []),
        "confidence": ai_context.get("answer", {}).get("confidence", "low"),
        "disclaimer": "仅供生活方式参考，不输出疾病诊断或治疗结论。",
    })


@router.get("/profile")
def h5_profile(
    user: dict = Depends(app_user),
    db: Session = Depends(get_db),
    redis=Depends(get_redis),
):
    girl = health.get_girl_health(db, int(user["id"])) or {}
    device_response = current_device(user, db, redis)
    device = device_response.get("data") if isinstance(device_response, dict) else None
    return success({
        "user": {
            "id": user.get("id"),
            "nickName": user.get("nickName"),
            "avatar": user.get("avatar"),
            "birthday": str(user.get("birthday") or "") or None,
            "sex": user.get("sex"),
            "height": user.get("height"),
            "weight": user.get("weight"),
        },
        "femaleHealthProfile": girl,
        "deviceSummary": device,
        "nativeRoutes": {"device": "device/manage", "family": "family/manage"},
        "privacy": {"rawFramesExposed": False, "deviceMacExposed": False},
    })
