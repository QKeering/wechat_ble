"""Authenticated metabolic business API; never accepts research user/partition IDs."""
from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StrictBool, model_validator
from sqlalchemy.orm import Session

from app.api.app import app_user
from app.core.responses import success
from app.db.session import get_db
from app.services import metabolic_gateway as gateway, metabolic_business as business, metabolic_client as client

from app.services import metabolic_reference

router = APIRouter(prefix="/app/health/metabolic", tags=["app-metabolic"])
compat_router = APIRouter(prefix="/h5/xiaoqing/metabolic", tags=["app-metabolic-compat"])


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Profile(StrictBody):
    dob: date
    timezone: str = Field(min_length=1, max_length=100)
    sex: Literal["female", "male", "other", "unknown"]
    menopauseStage: Literal["pre", "peri", "post", "unknown"] | None = None
    heightCm: float | None = Field(default=None, ge=100, le=230)
    weightKg: float | None = Field(default=None, ge=25, le=300)


class Consent(StrictBody):
    profile: Profile
    historyFrom: str = Field(min_length=10, max_length=50)
    textVersion: str = Field(min_length=1, max_length=100)
    agreed: bool
    profileConfirmed: bool


class Assessment(StrictBody):
    operationKey: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")


class FormulaPpg(StrictBody):
    format_version: Literal["ppg-raw-window-1.0"]
    window_start: datetime
    window_end: datetime
    sampling_hz: Literal[25]
    samples: list[StrictInt | StrictFloat] = Field(min_length=750, max_length=3000)
    wavelength_nm: float | None = Field(ge=400, le=1100)
    optical_mode: Literal["reflection", "transmission", "unknown"]
    pulse_direction: Literal["positive", "negative", "unknown"]
    sensor_channel: str = Field(min_length=1, max_length=300)
    unit: Literal["adc_counts", "arbitrary", "mV"]
    device_model: str = Field(min_length=1, max_length=300)
    device_id: str = Field(min_length=1, max_length=300)
    firmware_version: str = Field(min_length=1, max_length=300)
    signal_processing_version: str = Field(min_length=1, max_length=300)
    motion_state: Literal["rest", "sleep_low_motion"]
    gain_constant: StrictBool | None
    qc_pass: StrictBool

    @model_validator(mode="after")
    def validate_window(self):
        if self.qc_pass is not True or self.gain_constant is False or any(abs(value) > 1e12 for value in self.samples):
            raise ValueError("PPG质控或采样值不符合要求")
        if self.window_start.tzinfo is None or self.window_end.tzinfo is None:
            raise ValueError("PPG窗口必须包含时区")
        duration = (self.window_end - self.window_start).total_seconds()
        if not 30 <= duration <= 120 or abs(duration * 25 - len(self.samples)) > 0.025:
            raise ValueError("PPG采样点数与窗口时长不一致")
        return self


class FormulaAssessment(Assessment):
    ppg: FormulaPpg


class Revoke(StrictBody):
    confirmed: Literal[True]


@router.post("/formula-consent")
def formula_consent(body: Revoke, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    def action():
        business.initialize_schema(db)
        scope, _ = business.feature(int(user["id"]))
        existing = business._row(db, scope)
        if existing and existing["state"] == "granted":
            return {"state": "succeeded"}
        if existing and existing["state"] not in {"revoked"}:
            raise gateway.MetabolicError("授权待确认，请到资料与授权页继续", status=409, detail="metabolic_consent_pending")
        birthday = str(user.get("birthday") or user.get("birthDay") or "")[:10]
        if not birthday:
            raise gateway.MetabolicError("请先在基础资料补充出生日期", status=422, detail="metabolic_profile_missing")
        profile = {"dob": birthday, "timezone": "Asia/Shanghai", "sex": {"0": "male", "1": "female"}.get(str(user.get("sex")), "unknown")}
        return business.grant(db, int(user["id"]), {"profile": profile, "historyFrom": user.get("profileMeasuredAt") or business.now(),
            "textVersion": business.VERSION, "agreed": True, "profileConfirmed": True})
    return execute(action)


def execute(action):
    request_id = "metbiz-" + uuid4().hex
    try:
        value = action()
        return success(dict(value, requestId=value.get("requestId") or request_id))
    except gateway.MetabolicError as exc:
        raise HTTPException(status_code=exc.status, detail={"code": exc.detail, "message": str(exc),
            "requestId": request_id, "upstreamRequestId": exc.request_id}) from exc
    except Exception as exc:
        # SQL exceptions can embed profile bind parameters; do not expose them.
        raise HTTPException(status_code=503, detail={"code": "metabolic_internal_unavailable", "message": "代谢服务暂不可用", "requestId": request_id}) from exc


@router.get("/capabilities")
@compat_router.get("/capabilities")
def capabilities(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.capabilities(db, int(user["id"])))


@router.put("/consent")
def consent(body: Consent, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.grant(db, int(user["id"]), body.model_dump(mode="json", exclude_none=True)))


@router.get("/preparation")
def preparation(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.preparation(db, int(user["id"])))


@router.post("/consent/resume")
def resume_consent(body: Revoke, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.resume_consent(db, int(user["id"])))


@router.get("/overview")
@compat_router.get("/overview")
def overview(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.read(db, int(user["id"]), lambda kind: client.overview(int(user["id"]), kind)))


@router.post("/assessments")
def assessments(body: Assessment, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.assess(db, int(user["id"]), body.operationKey))


@router.post("/formula-assessments")
def formula_assessments(body: FormulaAssessment, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.assess_formula(db, int(user["id"]), body.operationKey, body.ppg.model_dump(mode="json")))


@router.get("/requests/{request_id}")
def request_status(request_id: str = Path(max_length=64, pattern=r"^metreq-[0-9a-f]{48}$"), user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.request_status(db, int(user["id"]), request_id))


@router.get("/history")
def history(cursor: int = Query(default=0, ge=0, le=1000000), limit: int = Query(default=20, ge=1, le=100),
            user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.read(db, int(user["id"]), lambda kind: client.history(int(user["id"]), kind, cursor, limit)))


@router.get("/assessments/{assessment_id}")
def report(assessment_id: str = Path(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_-]+$"), user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.read(db, int(user["id"]), lambda kind: {"state": "ready", "report": client.assessment(int(user["id"]), kind, assessment_id)}))


@router.get("/assessments/{assessment_id}/pdf")
def pdf(assessment_id: str = Path(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_-]+$"), user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        content = business.pdf(db, int(user["id"]), assessment_id)
        return Response(content, media_type="application/pdf", headers={"Cache-Control": "no-store",
            "Content-Disposition": 'attachment; filename="metabolic-report.pdf"'})
    except gateway.MetabolicError as exc:
        raise HTTPException(status_code=exc.status, detail={"code": exc.detail, "message": str(exc),
            "requestId": "metbiz-" + uuid4().hex, "upstreamRequestId": exc.request_id}) from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail={"code": "metabolic_internal_unavailable", "message": "报告暂不可用", "requestId": "metbiz-" + uuid4().hex}) from exc


@router.post("/consent/revoke")
def revoke(body: Revoke, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: business.revoke(db, int(user["id"])))


class ReferencePpg(FormulaPpg):
    motion_state: Literal["rest", "sleep_low_motion", "moving", "unknown"]
    sampling_hz: Literal[25, 50, 100]
    samples: list[StrictInt | StrictFloat] = Field(min_length=1, max_length=12000)

    @model_validator(mode="after")
    def validate_window(self):
        # Preserve the actual capture; upstream owns model applicability/QC.
        if any(abs(value) > 1e12 for value in self.samples):
            raise ValueError("PPG采样值超出传输范围")
        if self.window_start.tzinfo is None or self.window_end.tzinfo is None:
            raise ValueError("PPG窗口必须包含时区")
        duration = (self.window_end - self.window_start).total_seconds()
        if not 30 <= duration <= 120 or len(self.samples) < self.sampling_hz * 30:
            raise ValueError(f"本次收到{len(self.samples)}点、{duration:.2f}秒；实际{self.sampling_hz}Hz至少需要{self.sampling_hz * 30}点、30秒")
        if abs(duration * self.sampling_hz - len(self.samples)) > 0.11:
            raise ValueError("PPG实际采样率、点数与窗口时长不一致")
        return self


class ReferenceAssessment(Assessment):
    ppg: ReferencePpg
    snapshotId: str = Field(pattern=r"^metref-[0-9a-f]{32}$")


@router.post("/reference-prepare")
def reference_prepare(body: Revoke, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    from app.services import metabolic_reference
    return execute(lambda: metabolic_reference.prepare(db, user))


@router.post("/reference-assessments")
def reference_assessment(body: ReferenceAssessment, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    from app.services import metabolic_reference
    return execute(lambda: metabolic_reference.assess(db, int(user["id"]), body.operationKey, body.snapshotId, body.ppg.model_dump(mode="json")))


MetricGroup = Literal["lipids", "glucose", "uric-acid", "blood-pressure", "ppg-vascular-age"]

class MetricAssessment(Assessment):
    snapshotId: str = Field(pattern=r"^metref-[0-9a-f]{32}$")
    ppg: ReferencePpg | None = None


@router.post("/metrics/{group}/prepare")
def metric_prepare(group: MetricGroup, body: Revoke, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return execute(lambda: metabolic_reference.prepare(db, user, group))


@router.post("/metrics/{group}/assessments")
def metric_assess(group: MetricGroup, body: MetricAssessment, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    if (group in {"blood-pressure", "ppg-vascular-age"}) != (body.ppg is not None):
        raise HTTPException(422, detail={"code":"metric_input_invalid", "message":"血压和血管年龄需要PPG，其他项目仅使用基础资料"})
    return execute(lambda: metabolic_reference.assess(db, int(user["id"]), body.operationKey, body.snapshotId, body.ppg.model_dump(mode="json") if body.ppg else None, group))
