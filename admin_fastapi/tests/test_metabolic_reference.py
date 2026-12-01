import copy
from unittest.mock import patch
from sqlalchemy import select
from tests.test_metabolic_formula import FormulaTests
from app.services import metabolic_reference as r, metabolic_gateway as g, metabolic_business as b

class ReferenceTests(FormulaTests):
    def reference_raw(self):
        raw=self.raw()
        raw.update(result_kind="public_reference_ppg",calculation_mode="public_reference_ppg",clinical_validation=False,is_simulated=False,display_notice="公开参考，非实测")
        raw["targets"]={}
        for key in ["fasting_plasma_glucose","total_cholesterol","ldl_cholesterol","hdl_cholesterol","triglycerides","uric_acid","systolic_bp","diastolic_bp","ppg_vascular_age"]:
            ppg=key in {"systolic_bp","diastolic_bp","ppg_vascular_age"}
            raw["targets"][key]={"estimate":{"value":35 if key=="ppg_vascular_age" else 5,"unit":"years" if key=="ppg_vascular_age" else "mmHg" if ppg else "umol/L" if key=="uric_acid" else "mmol/L","clinical_validation":False,"status":"research_estimate" if ppg else "population_reference","value_kind":"unvalidated_ppg_related_age_estimate" if key=="ppg_vascular_age" else "unvalidated_ppg_blood_pressure_estimate" if ppg else "population_reference"}}
        raw["targets"]["ppg_vascular_age"]["estimate"].update(status="real_estimate_unvalidated",release_status="experimental_real_output",real_output_enabled=True)
        return raw

    def test_reference_frozen_profile_retry_and_revoke(self):
        self.grant()
        prepared=r.prepare(self.db,{"id":6,"height":165,"weight":60,"waist":80,"profileMeasuredAt":"2026-10-20T00:00:00+08:00"})
        sid=prepared["snapshotId"]
        sent=[]
        def send(path,**kwargs):
            sent.append(copy.deepcopy(kwargs["payload"]))
            if len(sent)==1: raise g.MetabolicError("timeout",status=503)
            return self.reference_raw()
        body={"operationKey":"reference-test-1","snapshotId":sid,"ppg":self.ppg()}
        with patch.object(g,"json_request",side_effect=send):
            first=self.http.post("/app/health/metabolic/reference-assessments",headers={"Authorization":"6"},json=body)
            self.assertEqual(first.json()["data"]["state"],"unknown")
            second=self.http.post("/app/health/metabolic/reference-assessments",headers={"Authorization":"6"},json=body)
            report=second.json()["data"]["result"]
            self.assertEqual(len(report["targets"]),9)
            self.assertTrue(all(t["estimate"]["displayable"] for t in report["targets"]))
            self.assertEqual(sent[0],sent[1])
            self.assertNotIn("model_training",sent[0]["reference_consent"]["purposes"])
        with patch.object(g,"json_request",return_value={"state":"revoked"}): b.revoke(self.db,6)
        self.assertEqual(len(self.db.execute(select(r.snapshots)).all()),0)

    def test_reference_missing_profile_and_cross_account(self):
        self.grant();self.grant(7)
        with self.assertRaises(g.MetabolicError): r.prepare(self.db,{"id":6,"height":165,"weight":60})
        sid=r.prepare(self.db,{"id":6,"height":165,"weight":60,"waist":80,"profileMeasuredAt":"2026-10-20T00:00:00+08:00"})["snapshotId"]
        response=self.http.post("/app/health/metabolic/reference-assessments",headers={"Authorization":"7"},json={"operationKey":"reference-test-2","snapshotId":sid,"ppg":self.ppg()})
        self.assertEqual(response.status_code,403)

    def test_real_age_requires_every_release_guard(self):
        from app.services import metabolic_client as c
        raw=self.reference_raw()
        for field, value in [("status","research_estimate"),("release_status","research_only"),("real_output_enabled",False),("value",121),("value",None),("value_kind","other")]:
            changed=copy.deepcopy(raw)
            changed["targets"]["ppg_vascular_age"]["estimate"][field]=value
            changed["targets"]["ppg_vascular_age"]["estimate"]["research_value"]=45
            age=c.normalize_assessment(changed,user_id=6)["targets"][-1]["estimate"]
            self.assertEqual(age["value"], value if field == "value" else 35.0)
            self.assertEqual(age["displayable"], value is not None if field == "value" else True)

    def test_optional_waist_is_omitted_and_assumptions_preserved(self):
        from app.services import metabolic_client as c
        self.grant()
        prepared=r.prepare(self.db,{"id":6,"height":165,"weight":60,"profileMeasuredAt":"2026-10-20T00:00:00+08:00"})
        saved=self.db.execute(select(r.snapshots).where(r.snapshots.c.id==prepared["snapshotId"])).mappings().one()
        import json
        self.assertNotIn("waist_cm",json.loads(saved["payload"])["profile_measurements"])
        raw=self.reference_raw();raw["input_assumptions"]=[{"field":"waist_cm","value":98.2,"is_measured":False}]
        self.assertEqual(c.normalize_assessment(raw,user_id=6)["inputAssumptions"],raw["input_assumptions"])

    def test_latest_is_by_assessment_time_not_page_order(self):
        from app.services import metabolic_client as c
        newer=self.raw(aid="newer");newer["assessment_at"]="2026-11-01T10:00:00+08:00"
        older=self.raw(aid="older");older["assessment_at"]="2026-10-30T10:00:00+08:00"
        with patch.object(g,"json_request",side_effect=[{"items":[newer],"next_offset":100},{"items":[older],"next_offset":None}]):
            self.assertEqual(c.overview(6,"real")["report"]["assessmentId"],"newer")

    def test_independent_groups_use_only_required_inputs(self):
        import json
        from app.services import metabolic_client as c
        self.grant()
        profile={"id":6,"height":165,"weight":60,"profileMeasuredAt":"2026-10-20T00:00:00+08:00"}
        groups={"lipids":["total_cholesterol","hdl_cholesterol","ldl_cholesterol","triglycerides"],"glucose":["fasting_plasma_glucose"],"uric-acid":["uric_acid"],"blood-pressure":["systolic_bp","diastolic_bp"],"ppg-vascular-age":["ppg_vascular_age"]}
        for group,keys in groups.items():
            ppg_group=group in {"blood-pressure","ppg-vascular-age"}
            prepared=r.prepare(self.db,{"id":6} if ppg_group else profile,group)
            raw=self.reference_raw();raw["assessment_group"]=group;raw["targets"]={k:v for k,v in raw["targets"].items() if k in keys}
            with patch.object(g,"json_request",return_value=raw) as send:
                result=r.assess(self.db,6,"test-"+group,prepared["snapshotId"],self.ppg() if ppg_group else None,group)
                self.assertEqual(result["state"],"succeeded")
                self.assertEqual(len(result["result"]["targets"]),len(keys))
                self.assertEqual(send.call_args.args[0],"/metrics/"+group+"/assessments")
                body=send.call_args.kwargs["payload"]
                self.assertEqual("ppg" in body,ppg_group)
                self.assertEqual("profile_measurements" in body,not ppg_group)

    def test_age_diagnostics_override_warning_and_no_result(self):
        from app.services import metabolic_client as c
        for available in (True,False):
            raw=self.reference_raw()
            e=raw['targets']['ppg_vascular_age']['estimate']
            e['diagnostics']={'result_available':available,'warnings':[{'code':'baseline_building'}],'errors':[]}
            e['reason_codes']=['raw_deviation_review']
            age=c.normalize_assessment(raw,user_id=6)['targets'][-1]['estimate']
            self.assertEqual(age['displayable'],available)
            self.assertEqual(age['diagnostics']['warnings'][0]['code'],'baseline_building')
            if not available:self.assertIsNone(age['value'])
