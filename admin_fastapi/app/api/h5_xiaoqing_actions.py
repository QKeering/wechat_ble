"""Write-side and intervention APIs for Xiaoqing H5."""

from datetime import date

from fastapi import APIRouter, Depends, Header, Query, Request, HTTPException
from sqlalchemy.orm import Session

from app.api.app import app_user, growth_girlfriend_context_payload, recent_summaries
from app.core.responses import success
from app.db.session import get_db
from app.services import ai_growth, app_auth, bioage_client, h5_xiaoqing_actions as actions


router = APIRouter(tags=["h5-xiaoqing-actions"])


def _is_report_question(question: str) -> bool:
    """Only route explicit report interpretation requests to the constrained BioAge prompt."""
    normalized = "".join(str(question or "").lower().split())
    report_terms = (
        "生物年龄", "这份报告", "本次报告", "检测报告", "报告结果", "解读报告",
        "报告说明", "报告中", "年龄结果", "检测结果", "重新测算", "实际年龄",
        "年龄差", "采样时间", "phenoage",
    )
    return any(term in normalized for term in report_terms)


def _knowledge_context(db: Session, user_id: int, question: str) -> list[dict]:
    """Select a small, controlled knowledge window from the intervention library."""
    items = actions.content_list(db, user_id)
    query = "".join(str(question or "").lower().split())

    def score(item: dict) -> int:
        searchable = " ".join([
            str(item.get("title") or ""), str(item.get("category") or ""),
            str(item.get("reason") or ""), " ".join(item.get("sceneTags") or []),
        ]).lower()
        return sum(1 for token in ("睡眠", "早睡", "晚睡", "情绪", "压力", "运动", "步行", "呼吸", "放松", "饮食") if token in query and token in searchable)

    ranked = sorted(items, key=lambda item: (-score(item), int(item.get("durationMinutes") or 999)))
    return [{
        "id": item.get("id"), "title": item.get("title"), "category": item.get("category"),
        "reason": item.get("reason"), "sceneTags": item.get("sceneTags"), "content": item.get("content"),
    } for item in ranked[:5]]


def idem_key(value: str | None) -> str | None:
    value = (value or "").strip()
    return value[:128] or None


@router.get("/h5/xiaoqing/daily-fortune")
def h5_daily_fortune(user: dict = Depends(app_user), db: Session = Depends(get_db)):
    user_id = int(user["id"])
    today = date.today()
    cached = actions.get_daily_fortune(db, user_id, today)
    if cached:
        return success(cached)
    context = growth_girlfriend_context_payload(db, user_id)
    try:
        generated = ai_growth.daily_fortune(context, today.isoformat(), str(user_id))
    except ai_growth.GrowthAIError:
        generated = {**ai_growth.fallback_daily_fortune(today.isoformat(), str(user_id)), "provider": "fallback", "model": "local-rule", "status": "provider_error"}
    provider, model = generated.pop("provider", None), generated.pop("model", None)
    return success(actions.save_daily_fortune(db, user_id, today, generated, provider, model))


@router.post("/h5/xiaoqing/cycle/record")
async def cycle_record(
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(app_user), db: Session = Depends(get_db),
):
    return success(actions.save_cycle_record(db, int(user["id"]), await request.json(), idem_key(idempotency_key)))


@router.get("/h5/xiaoqing/cycle/records")
def cycle_records(limit: int = Query(default=100, ge=1, le=500), user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success(actions.list_cycle_records(db, int(user["id"]), limit))


@router.get("/h5/interventions/library")
def intervention_library(category: str | None = None, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success({"items": actions.content_list(db, int(user["id"]), category), "contentPolicy": "controlled_low_risk_v1"})


@router.get("/h5/interventions/recommendations")
def intervention_recommendations(context: str | None = None, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    result = actions.recommendations(db, int(user["id"]), context)
    result["reason"] = "根据当前状态从受控低风险内容库中匹配，AI 不直接生成课程内容。"
    return success(result)


@router.put("/h5/interventions/{content_id}/favorite")
async def intervention_favorite(
    content_id: str, request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(app_user), db: Session = Depends(get_db),
):
    payload = await request.json()
    return success(actions.set_favorite(db, int(user["id"]), content_id, bool(payload.get("favorite", True)), idem_key(idempotency_key)))


@router.post("/h5/interventions/{content_id}/checkin")
async def intervention_checkin(
    content_id: str, request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(app_user), db: Session = Depends(get_db),
):
    return success(actions.save_action(db, "h5_intervention_checkin", "checkin_id", int(user["id"]), content_id, await request.json(), idem_key(idempotency_key)))


@router.get("/h5/xiaoqing/action-records")
def h5_action_records(day: date, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    return success({"date": day.isoformat(), "items": actions.action_hub_records(db, int(user["id"]), day)})


@router.post("/h5/interventions/{content_id}/hub-checkin")
async def h5_hub_checkin(content_id: str, request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    try:
        return success(actions.save_hub_checkin(db, int(user["id"]), content_id, await request.json()))
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail={"message": str(exc)}) from exc


@router.post("/h5/interventions/{content_id}/feedback")
async def intervention_feedback(
    content_id: str, request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(app_user), db: Session = Depends(get_db),
):
    return success(actions.save_action(db, "h5_intervention_feedback", "feedback_id", int(user["id"]), content_id, await request.json(), idem_key(idempotency_key)))


@router.post("/h5/events")
async def h5_events(
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(app_user), db: Session = Depends(get_db),
):
    payload = await request.json()
    events = payload if isinstance(payload, list) else payload.get("events") or [payload]
    return success(actions.save_events(db, int(user["id"]), events, idem_key(idempotency_key)))


@router.post("/h5/xiaoqing/chat")
async def h5_chat(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    question = str(payload.get("question") or payload.get("text") or "").strip()
    if not question:
        raise app_auth.AppAuthError("问题不能为空")
    user_id = int(user["id"])
    requested_conversation_id = str(payload.get("conversationId") or "").strip() or None
    conversation_id = ai_growth.get_or_create_conversation(db, user_id, requested_conversation_id)
    short_memory = ai_growth.recent_conversation_messages(db, user_id, conversation_id, max_turns=6)
    report_ref = payload.get("reportRef") if isinstance(payload.get("reportRef"), dict) else None
    report = None
    answer_mode = "knowledge"
    if report_ref and report_ref.get("assessmentId") and _is_report_question(question):
        answer_mode = "report"
        try:
            report = bioage_client.assessment(user_id, str(report_ref["assessmentId"]))
        except bioage_client.BioageError as exc:
            raise app_auth.AppAuthError(f"当前报告不可读取：{exc.detail}") from exc
        expected_snapshot = str(report_ref.get("inputSnapshotId") or "")
        if expected_snapshot and expected_snapshot != str(report.get("inputSnapshotId") or ""):
            raise app_auth.AppAuthError("报告快照已变化，请重新打开最新报告")
        try:
            result = ai_growth.bioage_chat(question, report, short_memory)
        except ai_growth.GrowthAIError:
            result = ai_growth.fallback_bioage_chat(question, report)
    else:
        context = growth_girlfriend_context_payload(db, user_id)
        context["conversation"] = short_memory
        context["controlledKnowledge"] = _knowledge_context(db, user_id, question)
        try:
            result = ai_growth.chat(question, context)
        except ai_growth.GrowthAIError as exc:
            result = ai_growth.fallback_knowledge_chat(question, context)
            result["error"] = str(exc)
    ai_growth.save_message(
        db, user_id, question, result["text"], result.get("provider"), result.get("model"),
        result.get("status"), conversation_id=conversation_id,
    )
    return success({
        "text": result["text"],
        "conversationId": conversation_id,
        "memoryWindowTurns": 6,
        "answerMode": answer_mode,
        "basis": result.get("facts_used", []) if report else context.get("answer", {}).get("basis", []),
        "confidence": "report_bound" if report else context.get("answer", {}).get("confidence", "low"),
        "reportRef": ({"assessmentId": report.get("assessmentId"), "inputSnapshotId": report.get("inputSnapshotId"), "selectionRevision": report.get("selectionRevision")} if report else None),
        "actionProposals": result.get("action_proposals", []), "warnings": result.get("warnings", []),
        "modelStatus": result.get("status"), "model": result.get("model"),
        "disclaimer": "仅供生活方式参考，不替代医疗诊断或治疗。",
    })


@router.get("/h5/xiaoqing/lifestyle-report")
def h5_lifestyle_report(
    days: int = Query(default=7, ge=3, le=30),
    user: dict = Depends(app_user), db: Session = Depends(get_db),
):
    try:
        items = recent_summaries(db, int(user["id"]), days)
        report_data = [
            {
                "date": str(item.get("recordDate") or ""),
                "sleepScore": item.get("sleepScore"),
                "sleepMinutes": item.get("sleepTotalTime") or item.get("sleepTotalMinutes"),
                "stressScore": item.get("stressScore"),
                "stressAvg": item.get("stressAvg"),
                "motionScore": item.get("motionScore"),
                "steps": item.get("stepCount"),
            }
            for item in reversed(items)
            if isinstance(item, dict) and any(item.get(key) is not None for key in (
                "sleepScore", "sleepTotalTime", "sleepTotalMinutes", "stressScore", "stressAvg", "motionScore", "stepCount"
            ))
        ]
    except Exception:
        report_data = []
    try:
        result = ai_growth.lifestyle_summary(report_data, days)
    except Exception:
        result = {"text": ai_growth.fallback_lifestyle_summary(report_data), "status": "provider_error"}
    return success({
        "text": result["text"], "validDays": len(report_data), "days": days,
        "modelStatus": result.get("status"),
        "disclaimer": "仅作生活方式趋势参考，不替代医疗诊断或治疗。",
    })


@router.post("/h5/xiaoqing/profile")
async def h5_profile_update(request: Request, user: dict = Depends(app_user), db: Session = Depends(get_db)):
    payload = await request.json()
    allowed = {key: payload[key] for key in ("avatar", "nickName", "birthday", "sex", "height", "weight") if key in payload}
    app_auth.update_current_user(db, int(user["id"]), allowed)
    return success(True)
