import json
import unittest
from unittest.mock import patch

from app.core.config import settings
from app.services import ai_growth, bioage_client


def assessment_payload(
    user_id=6, *, status="real_estimate_unvalidated", value=36.2,
    release_status="experimental_real_output", research_value=37.7,
):
    return {
        "schema_version": "app-bioage-1.0",
        "assessment_id": "A-1",
        "input_snapshot_id": "S-1",
        "selection_revision": 2,
        "app_user_id": bioage_client.app_user_key(user_id),
        "data_kind": "real",
        "actual_age": {"value": 39.0},
        "ppg_age": {
            "value": value,
            "status": status,
            "release_status": release_status,
            "research_value": research_value,
            "method": "public_ppg_vascularage",
            "value_kind": "unvalidated_ppg_related_age_estimate",
            "device_validation_status": "not_validated",
            "target_population_validation_status": "not_validated",
        },
        "recommendations": [], "pdfs": {}, "quality_flags": [],
    }


class BioageClientTests(unittest.TestCase):
    def setUp(self):
        self.secret_patch = patch.object(settings, "bioage_user_hash_secret", "test-secret-not-for-production")
        self.secret_patch.start()

    def tearDown(self):
        self.secret_patch.stop()

    def test_user_mapping_uses_business_id(self):
        key = bioage_client.app_user_key(6)
        self.assertEqual(key, bioage_client.app_user_key(6))
        self.assertEqual(key, "6")

    def test_normalize_blocks_cross_user_report(self):
        with self.assertRaises(bioage_client.BioageError) as caught:
            bioage_client.normalize_assessment(assessment_payload(7), user_id=6)
        self.assertEqual(caught.exception.detail, "report_ownership_mismatch")

    def test_insufficient_data_never_exposes_numeric_age(self):
        result = bioage_client.normalize_assessment(
            assessment_payload(status="insufficient_data", value=36.2, release_status="research_only"), user_id=6
        )
        self.assertIsNone(result["biologicalAge"])
        self.assertFalse(result["safeToDisplay"])

    def test_experimental_real_output_is_displayed_with_required_warning(self):
        result = bioage_client.normalize_assessment(assessment_payload(), user_id=6)
        self.assertEqual(result["biologicalAge"], 36.2)
        self.assertTrue(result["safeToDisplay"])
        self.assertIn("设备及目标人群未经验证", result["validationLabel"])

    def test_research_value_is_never_used_as_display_fallback(self):
        result = bioage_client.normalize_assessment(
            assessment_payload(value=None, research_value=36.2), user_id=6
        )
        self.assertIsNone(result["biologicalAge"])
        self.assertFalse(result["safeToDisplay"])

    def test_model_invented_age_falls_back(self):
        report = bioage_client.normalize_assessment(assessment_payload(), user_id=6)
        provider_response = {"choices": [{"message": {"content": json.dumps({
            "text": "你的生物年龄是99岁。", "facts_used": ["biologicalAge"],
            "action_proposals": [], "warnings": [],
        }, ensure_ascii=False)}}]}
        with patch.object(ai_growth, "_post_json", return_value=provider_response):
            result = ai_growth._bioage_chat_openai_compatible(
                base_url="https://example.test", api_key="secret", model="test", provider="test",
                question="我的年龄？", report=report,
            )
        self.assertNotIn("99岁", result["text"])
        self.assertEqual(result["status"], "safe_fallback")

    def test_signed_in_users_always_read_real_data(self):
        with patch.object(settings, "bioage_synthetic_test_user_ids", "4,6"):
            self.assertEqual(bioage_client.data_kind_for_user(4), "real")
            self.assertEqual(bioage_client.data_kind_for_user(6), "real")
            self.assertEqual(bioage_client.data_kind_for_user(7), "real")

    def test_assessment_passes_required_owner_and_data_kind(self):
        payload = assessment_payload(6)
        with patch.object(settings, "bioage_synthetic_test_user_ids", "4,6"), patch.object(
            bioage_client, "_json", return_value=payload
        ) as request:
            bioage_client.assessment(6, "A-1")
        path = request.call_args.args[0]
        self.assertIn("/assessments/A-1?", path)
        self.assertIn("app_user_id=6&", path)
        self.assertIn("data_kind=real", path)

    def test_assess_injects_hashed_owner_and_real_data_kind(self):
        upstream = assessment_payload(6)
        with patch.object(settings, "bioage_synthetic_test_user_ids", ""), patch.object(
            bioage_client, "_json", return_value=upstream
        ) as request:
            bioage_client.assess(6, {"idempotency_key": "recalculate-1", "observations": []})
        self.assertEqual(request.call_args.kwargs["method"], "POST")
        sent = request.call_args.kwargs["payload"]
        self.assertEqual(sent["app_user_id"], bioage_client.app_user_key(6))
        self.assertEqual(sent["data_kind"], "real")
        self.assertEqual(sent["observations"], [])

    def test_v12_preserves_diagnostics_and_uses_selected_window_time(self):
        raw = assessment_payload()
        raw["ppg_age"].update(quality=[{"record_id": "old", "missing_fields": ["wavelength_nm"],
            "reason_codes": ["hardware_confirmation_required"], "samples": [123]}],
            selection={"selected_group": {"latest_window_end": "2026-10-19T01:00:00Z", "parameters": {"sensor_channel": "red"}}},
            policy={"minimum_valid_beats": 5}, window={"received_windows": 3, "valid_windows": 1})
        result = bioage_client.normalize_assessment(raw, user_id=6)
        self.assertTrue(result["safeToDisplay"])
        self.assertEqual(result["ppgQuality"][0]["missing_fields"], ["wavelength_nm"])
        self.assertNotIn("samples", result["ppgQuality"][0])
        self.assertEqual(result["sampledAt"], "2026-10-19T01:00:00Z")
        self.assertEqual(result["ppgPolicy"]["minimum_valid_beats"], 5)

    def test_v12_capabilities_contract(self):
        with patch.object(bioage_client, "_json", return_value={"ppg_age": {
            "processing_version": "ppg-age-research-1.2", "per_window_diagnostics": True}}):
            result = bioage_client.capabilities()
        self.assertEqual(result["processingVersion"], "ppg-age-research-1.2")
        self.assertTrue(result["perWindowDiagnostics"])


if __name__ == "__main__":
    unittest.main()
