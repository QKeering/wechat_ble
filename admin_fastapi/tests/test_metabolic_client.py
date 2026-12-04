import unittest
from unittest.mock import patch

from app.core.config import settings
from app.services import metabolic_gateway as gateway, metabolic_client


def payload(user_id=9, data_kind="real", estimate_status="model_not_ready", estimate_value=None):
    return {
        "assessment_id": "met-1",
        "app_user_id": gateway.user_key(user_id),
        "data_kind": data_kind,
        "targets": {
            "interstitial_glucose": {
                "label": "组织间液葡萄糖",
                "last_measurement": {"value": 5.6, "unit": "mmol/L", "sampled_at": "2026-10-17T08:00:00+08:00", "qc_pass": True},
                "estimate": {"value": estimate_value, "unit": "mmol/L", "status": estimate_status, "reason_codes": []},
            }
        },
    }


class MetabolicClientTests(unittest.TestCase):
    def setUp(self):
        self.secret_patch = patch.object(settings, "metabolic_user_hash_secret", "test-secret-not-for-production")
        self.secret_patch.start()

    def tearDown(self):
        self.secret_patch.stop()

    def test_real_model_not_ready_keeps_measurement_and_hides_estimate(self):
        result = metabolic_client.normalize_assessment(payload(), user_id=9)
        glucose = result["targets"][0]
        self.assertEqual(glucose["lastMeasurement"]["value"], 5.6)
        self.assertIsNone(glucose["estimate"]["value"])
        self.assertFalse(glucose["estimate"]["displayable"])

    def test_synthetic_simulated_estimate_is_displayable(self):
        result = metabolic_client.normalize_assessment(
            payload(data_kind="synthetic", estimate_status="simulated", estimate_value=5.7), user_id=9
        )
        self.assertEqual(result["targets"][0]["estimate"]["value"], 5.7)

    def test_cross_user_report_is_rejected(self):
        with self.assertRaises(gateway.MetabolicError):
            metabolic_client.normalize_assessment(payload(user_id=10), user_id=9)


if __name__ == "__main__":
    unittest.main()
