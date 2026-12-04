"""In-memory owner isolation and real repository revision tests; no production database."""
import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.api.hrv_reference import metadata, save_verified_night, reference_for
from test_hrv_personal_reference import night, DAY


class StorageTests(unittest.TestCase):
    def test_owner_revision_and_quality_gate(self):
        engine = create_engine('sqlite:///:memory:')
        metadata.create_all(engine)
        with Session(engine) as db:
            for i in range(15):
                save_verified_night(db, 'synthetic-owner-a', night(i))
            result = reference_for(db, 'synthetic-owner-a', DAY.isoformat())
            self.assertEqual((result['status'], result['validNights']), ('ready', 14))
            other = reference_for(db, 'synthetic-owner-b', DAY.isoformat())
            self.assertEqual((other['validNights'], other['status']), (0, 'quality_unconfirmed'))
            with self.assertRaises(ValueError):
                save_verified_night(db, 'synthetic-owner-a', night(0, qualityConfirmed=None))
            save_verified_night(db, 'synthetic-owner-a', night(0, 36))
            result = reference_for(db, 'synthetic-owner-a', DAY.isoformat())
            self.assertEqual((result['currentValueMs'], result['differencePercent']), (36, -18))
            save_verified_night(db, 'synthetic-owner-a', night(0, deviceInstance='new-synthetic-ring'))
            self.assertEqual(reference_for(db, 'synthetic-owner-a', DAY.isoformat())['validNights'], 0)
        engine.dispose()


if __name__ == '__main__':
    unittest.main()
