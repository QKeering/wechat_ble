import unittest
from app.services.bioage_display import present

class DisplayTests(unittest.TestCase):
    def report(self):
        return {"biologicalAge":57.1,"actualAge":32,"safeToDisplay":True,"sampledAt":"2026-10-23T00:00:00Z","ppgHistory":[{"sampledAt":"2026-10-23","value":57.1}]}
    def test_unadjusted_raw_and_history(self):
        raw=self.report();out=present(raw)
        self.assertEqual(out["biologicalAge"],57.1)
        self.assertEqual(out["rawBiologicalAge"],57.1)
        self.assertEqual(out["ageGap"],25.1)
        self.assertEqual(out["ppgHistory"][0]["value"],57.1)
        self.assertEqual(raw["biologicalAge"],57.1)
        self.assertEqual(present(out),out)
    def test_no_missing_result_fallback(self):
        raw=self.report();raw["safeToDisplay"]=False
        self.assertIsNone(present(raw)["biologicalAge"])
    def test_demo_unchanged(self):
        raw=self.report();raw.update(isDemo=True,biologicalAge=36.5)
        self.assertEqual(present(raw),raw)
    def test_lower_bound(self):
        raw=self.report();raw["biologicalAge"]=20
        self.assertEqual(present(raw)["biologicalAge"],20)

    def test_without_actual_age_and_legacy_adjusted_result(self):
        raw=self.report();raw.pop("actualAge")
        raw.update(biologicalAge=35,rawBiologicalAge=57.1,displayPolicy="actual_age_plus_minus_3_v1")
        out=present(raw)
        self.assertEqual(out["biologicalAge"],57.1)
        self.assertNotIn("displayPolicy",out)
        self.assertFalse(out["displayAdjusted"])
