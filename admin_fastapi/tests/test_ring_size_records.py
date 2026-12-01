from __future__ import annotations

import unittest

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.services import ring_size_records


class RingSizeRecordTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:", future=True)
        self.session = sessionmaker(bind=engine, future=True)()
        ring_size_records.initialize_schema(self.session)

    def tearDown(self):
        self.session.close()

    def test_successful_result_is_saved_without_photo_or_file_name(self):
        result = {
            "status": "ok",
            "targetFinger": "right_index",
            "targetFingerLabel": "右手食指",
            "ringSize": 9,
            "innerDiameterMm": 18.9,
            "innerCircumferenceMm": 59.4,
            "measuredFingerDiameterMm": 18.9,
            "measuredFingerWidthMm": 19.3,
            "referenceKind": "card",
            "provider": "local",
            "model": "mediapipe-hand-landmarker",
            "calculationVersion": "local-card-v1",
            "recognitionRelease": "ring-size-test",
        }

        record_id = ring_size_records.store_record(
            self.session,
            user_id=6,
            result=result,
            image_file_size=2832423,
            elapsed_ms=390,
        )
        rows, total = ring_size_records.list_records(self.session, {"userId": "6", "status": "ok"}, 1, 10)
        detail = ring_size_records.get_record(self.session, record_id)
        columns = {row[1] for row in self.session.execute(text(f"pragma table_info({ring_size_records.TABLE_NAME})")).all()}

        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["ringSize"], 9)
        self.assertNotIn("resultData", rows[0])
        self.assertEqual(detail["resultData"]["measuredFingerWidthMm"], 19.3)
        self.assertEqual(detail["imageFileSize"], 2832423)
        self.assertNotIn("photo", " ".join(columns).lower())
        self.assertNotIn("file_name", columns)

    def test_owner_correction_marks_personal_measurement_as_reference_without_changing_auto_result(self):
        record_id = ring_size_records.store_record(
            self.session,
            user_id=6,
            result={"status": "ok", "ringSize": 9, "targetFinger": "right_index"},
            image_file_size=0,
            elapsed_ms=0,
        )
        corrected = ring_size_records.submit_correction(
            self.session,
            record_id=record_id,
            user_id=6,
            corrected_ring_size=10,
            correction_note="试戴后 10 号更合适",
        )

        self.assertEqual(corrected["ringSize"], 9)
        self.assertEqual(corrected["correctedRingSize"], 10)
        self.assertEqual(corrected["correctionNote"], "试戴后 10 号更合适")
        self.assertIsNotNone(corrected["correctedAt"])

        rows, total = ring_size_records.list_records(self.session, {"hasCorrection": "true"}, 1, 10)
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["id"], corrected["id"])

    def test_correction_requires_record_owner_and_valid_ring_size(self):
        record_id = ring_size_records.store_record(
            self.session,
            user_id=6,
            result={"status": "ok", "ringSize": 9},
            image_file_size=0,
            elapsed_ms=0,
        )
        with self.assertRaisesRegex(ValueError, "无权"):
            ring_size_records.submit_correction(
                self.session, record_id=record_id, user_id=7, corrected_ring_size=10
            )
        with self.assertRaisesRegex(ValueError, "6-13"):
            ring_size_records.submit_correction(
                self.session,
                record_id=record_id,
                user_id=6,
                corrected_ring_size=14,
            )
        with self.assertRaisesRegex(ValueError, "一致"):
            ring_size_records.submit_correction(
                self.session,
                record_id=record_id,
                user_id=6,
                corrected_ring_size=9,
            )

    def test_failed_result_is_kept_as_reference_with_safe_diagnostics(self):
        record_id = ring_size_records.store_record(
            self.session,
            user_id=7,
            result={
                "status": "needs_retry",
                "targetFinger": "right_index",
                "failureCode": "scene_cluttered",
                "failureDetails": {"top_dark_pixel_ratio": 0.452},
                "recognitionRelease": "ring-size-test",
            },
            image_file_size=137636,
            elapsed_ms=215,
        )
        detail = ring_size_records.get_record(self.session, record_id)

        self.assertEqual(detail["status"], "needs_retry")
        self.assertEqual(detail["failureCode"], "scene_cluttered")
        self.assertEqual(detail["failureDetails"], {"top_dark_pixel_ratio": 0.452})
        self.assertIsNone(detail["ringSize"])


if __name__ == "__main__":
    unittest.main()
