"""Frozen basic-profile and click-consent snapshots for public-reference PPG."""
import json
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import Column, String, Text, Table, select
from app.services import metabolic_business as b, metabolic_gateway as gateway, metabolic_client as client

snapshots = Table("app_metabolic_reference_snapshot", b.metadata,
    Column("id", String(64), primary_key=True), Column("scope", String(80), nullable=False),
    Column("epoch", String(40), nullable=False), Column("payload", Text, nullable=False))
VERSION = "public-reference-consent-v1"
PURPOSES = ["population_reference_estimation", "ppg_blood_pressure_research", "ppg_vascular_age_research", "data_storage", "result_return"]


GROUPS = {"lipids", "glucose", "uric-acid", "blood-pressure", "ppg-vascular-age"}


def prepare(db, user, group=None):
    if group is not None and group not in GROUPS: b.fail("不支持的指标组",422,"reference_group_invalid")
    row, kind = b._active(db, int(user["id"]))
    measurements = {}
    for key, low, high in ([] if group in {"blood-pressure", "ppg-vascular-age"} else [("height",100,230),("weight",25,300),("waist",40,200)]):
        if key == "waist" and user.get(key) in (None, ""):
            continue
        try:
            value = float(user.get(key))
            if not low <= value <= high: raise ValueError()
        except (ValueError, TypeError):
            b.fail("请到基础资料补充有效身高、体重；已填腰围须为40—200厘米",422,"reference_profile_missing")
        measurements[{"height":"height_cm","weight":"weight_kg","waist":"waist_cm"}[key]] = value
    measured = str(user.get("profileMeasuredAt") or "")
    if group in {"blood-pressure", "ppg-vascular-age"}: measured = b.now()
    try:
        time = datetime.fromisoformat(measured.replace("Z","+00:00"))
        history = datetime.fromisoformat(json.loads(row["payload_json"])["consent"]["history_from"].replace("Z","+00:00"))
        if time.tzinfo is None or time > datetime.now(timezone.utc) or time < history: raise ValueError()
    except (ValueError, TypeError):
        b.fail("请在基础资料确认真实身体测量时间；早于现有授权范围的资料需重新测量",422,"reference_measurement_time_required")
    measurements["measured_at"] = measured
    sid = "metref-" + uuid4().hex
    payload = {"profile_measurements": measurements, "reference_consent": {
        "reference": sid, "version": VERSION, "accepted_at": b.now(), "history_from": history.isoformat(), "purposes": PURPOSES}}
    payload["assessment_group"] = group
    if group in {"blood-pressure", "ppg-vascular-age"}: payload.pop("profile_measurements", None)
    db.execute(snapshots.insert().values(id=sid, scope=row["scope"], epoch=row["epoch"], payload=b.frozen(payload)))
    db.commit()
    return {"state":"succeeded", "snapshotId":sid}


def assess(db, user_id, key, snapshot_id, ppg=None, group=None):
    row, kind = b._active(db,user_id)
    snapshot = db.execute(select(snapshots).where(snapshots.c.id==snapshot_id, snapshots.c.scope==row["scope"], snapshots.c.epoch==row["epoch"])).mappings().first()
    if not snapshot: b.fail("本次测量资料已失效，请重新点击测量",403,"reference_snapshot_invalid")
    original_snapshot = json.loads(snapshot["payload"])
    if original_snapshot.pop("assessment_group", None) != group: b.fail("指标组与本次资料不一致",409,"reference_group_mismatch")
    body = {**original_snapshot, "app_user_id":gateway.user_key(user_id), "data_kind":kind,
            "idempotency_key":"reference-"+(group or "combined")+"-"+key, "calculation_mode":"public_reference_ppg", "assessment_at":ppg["window_end"] if ppg else original_snapshot["reference_consent"]["accepted_at"]}
    if ppg is not None: body["ppg"] = ppg
    request_id=b._job(db,row,"assessment",key,body)
    def invoke(original, expected):
        raw=gateway.json_request(("/metrics/"+group+"/assessments") if group else "/assessments",method="POST",payload=original)
        if raw.get("data_kind")!=expected or raw.get("result_kind")!="public_reference_ppg" or raw.get("calculation_mode")!="public_reference_ppg" or not raw.get("assessment_id") or not raw.get("display_notice") or raw.get("clinical_validation") is not False:
            b.fail("多指标结果来源未确认",502,"reference_source_invalid")
        if group and raw.get("assessment_group") != group:
            b.fail("返回结果与请求指标组不一致",502,"reference_group_response_mismatch")
        return client.normalize_assessment(raw,user_id=user_id)
    return b._run(db,user_id,request_id,invoke)
