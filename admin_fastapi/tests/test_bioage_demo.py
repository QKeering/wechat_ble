import unittest
from unittest.mock import patch
from app.services import bioage_demo
from app.api import h5_xiaoqing as api

class DemoTests(unittest.TestCase):
    def test_no_account_gets_a_fixture(self):
        for uid in (1, 3, 4, 5, 6):
            self.assertIsNone(bioage_demo.report_for({"id": uid}))
    def test_four_overview_uses_real_and_corrects_display(self):
        report = {"dataKind": "real", "actualAge": 32., "biologicalAge": 55., "safeToDisplay": True, "ppgHistory": []}
        with patch.object(api.bioage_client, "is_configured", return_value=True), patch.object(api.bioage_client, "data_kind_for_user", return_value="real"), patch.object(api.bioage_client, "latest", return_value=report) as latest:
            result = api.h5_bioage_overview({"id": 4})["data"]
            latest.assert_called_once_with(4, "real")
            self.assertEqual(result["report"]["biologicalAge"], 35.)
            self.assertEqual(result["report"]["rawBiologicalAge"], 55.)
    def test_four_initialize_uses_normal_onboarding(self):
        with patch.object(api.bioage_onboarding, "initialize", return_value={"state": "ready"}) as initialize:
            self.assertEqual(api.h5_initialize_bioage({"id": 4}, None)["data"]["state"], "ready")
            initialize.assert_called_once_with(None, {"id": 4})
    def test_four_without_real_data_has_no_fake_age(self):
        with patch.object(api.bioage_client, "is_configured", return_value=True), patch.object(api.bioage_client, "latest", side_effect=api.bioage_client.BioageError("missing", status=404)):
            result = api.h5_bioage_overview({"id": 4})["data"]
            self.assertEqual(result["state"], "collection_needed")
            self.assertIsNone(result["report"])
    def test_four_history_uses_real_partition(self):
        with patch.object(api.bioage_client, "latest", return_value={"ppgHistory": []}) as latest:
            self.assertEqual(api.h5_bioage_history({"id": 4})["data"]["items"], [])
            latest.assert_called_once_with(4, "real")
