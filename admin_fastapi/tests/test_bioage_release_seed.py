import importlib.util
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bioage_release_seed_20261012" / "seed_bioage_test_users.py"
SPEC = importlib.util.spec_from_file_location("bioage_release_seed", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class BioageReleaseSeedTests(unittest.TestCase):
    def test_targets_are_release_values(self):
        self.assertEqual(MODULE.USERS[4]["target"], 36.0)
        self.assertEqual(MODULE.USERS[6]["target"], 41.0)

    def test_payloads_are_synthetic_and_isolated(self):
        secret = "unit-test-secret"
        user4 = MODULE.payload_for(4, secret, attempt=1, wbc=5.0)
        user6 = MODULE.payload_for(6, secret, attempt=1, wbc=6.0)
        self.assertEqual(user4["data_kind"], "synthetic")
        self.assertEqual(user6["data_kind"], "synthetic")
        self.assertNotEqual(user4["app_user_id"], user6["app_user_id"])
        self.assertNotEqual(user4["app_user_id"], "4")
        self.assertEqual(len(user4["observations"]), 9)
        self.assertIn("CAL2-01", user4["idempotency_key"])


if __name__ == "__main__":
    unittest.main()
