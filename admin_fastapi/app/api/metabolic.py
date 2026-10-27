"""Authenticated metabolic business API; never accepts research user/partition IDs."""
from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.app import app_user
from app.core.responses import success
from app.db.session import get_db
from app.services import metabolic_gateway as gateway, metabolic_business as business, metabolic_client as client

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


class Revoke(StrictBody):
    confirmed: Literal[True]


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
