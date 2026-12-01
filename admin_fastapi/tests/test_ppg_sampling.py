import asyncio
import json
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.services import ppg_sampling
from app.api import h5_xiaoqing as api

class SamplingTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.db = Session(self.engine)
        ppg_sampling.initialize_schema(self.db)
    def tearDown(self):
        self.db.close()
        self.engine.dispose()
    def invoke(self, hz, count, gaps=0, duration=120):
        channels = ("red_samples", "infrared_samples", "acceleration_x", "acceleration_y", "acceleration_z")
        payload = {key: [float(i) for i in range(count)] for key in channels}
        payload.update(sample_rate_hz=hz, duration_seconds=duration,
            captured_at="2026-10-23T08:00:00+08:00", capture_diagnostics={"missing_frames": gaps})
        req = AsyncMock()
        req.json.return_value = payload
        with patch.object(api.bioage_consent, "get_consent", return_value={}), patch.object(api.bioage_consent, "is_current", return_value=True), patch.object(api.bioage_onboarding, "initialize"), patch.object(api.bioage_client, "assess", return_value={"safeToDisplay": False, "ppgStatus": "quality_insufficient"}) as send:
            response = asyncio.run(api.h5_bioage_ppg_assess(req, {"id": 6, "birthday": "1990-01-01"}, self.db))
            return response["data"], send.call_args.args[1], payload
    def test_assessment_waits_for_small_clock_skew(self):
        from datetime import timezone, timedelta
        now = datetime(2026, 11, 15, tzinfo=timezone.utc)
        end = now + timedelta(seconds=1.819688)
        with patch.object(api, "datetime") as clock, patch.object(api.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            clock.now.side_effect = [now, end + timedelta(milliseconds=50)]
            result = asyncio.run(api._ppg_assessment_time(end))
        self.assertGreaterEqual(result, end)
        sleep.assert_awaited_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 1.869688)

    def test_large_future_clock_is_rejected_without_fabricated_cutoff(self):
        from datetime import timezone, timedelta
        now = datetime(2026, 11, 15, tzinfo=timezone.utc)
        with patch.object(api, "datetime") as clock, patch.object(api.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            clock.now.return_value = now
            with self.assertRaises(HTTPException) as caught:
                asyncio.run(api._ppg_assessment_time(now + timedelta(seconds=60)))
            self.assertEqual(caught.exception.detail["code"], "ppg_capture_clock_ahead")
            sleep.assert_not_awaited()

    def test_25_to_50_preserves_window_and_source(self):
        response, sent, source = self.invoke(25, 3000)
        wave = sent["observations"][0]["payload"]
        self.assertEqual(wave["sampling_hz"], 50)
        self.assertEqual(len(wave["samples"]), 6000)
        self.assertEqual(wave["samples"][:4], [0, .5, 1, 1.5])
        self.assertEqual((datetime.fromisoformat(wave["window_end"]) - datetime.fromisoformat(wave["window_start"])).total_seconds(), 120)
        row = self.db.execute(select(ppg_sampling.captures)).mappings().one()
        self.assertEqual(json.loads(row["source_json"])["red_samples"], source["red_samples"])
        self.assertEqual(row["user_id"], 6)
        self.assertTrue(response["capture"]["resampled"])
        self.assertEqual(response["state"], "review_required")
    def test_partial_contiguous_data_uses_actual_duration(self):
        response, sent, source = self.invoke(25, 2048, duration=82)
        wave = sent["observations"][0]["payload"]
        self.assertEqual(len(wave["samples"]), 4096)
        self.assertEqual(response["capture"]["durationSeconds"], 81.92)
        self.assertEqual((datetime.fromisoformat(wave["window_end"]) - datetime.fromisoformat(wave["window_start"])).total_seconds(), 81.92)

    def test_fifteen_second_windows(self):
        for hz, count in ((25, 375), (50, 750)):
            response, sent, source = self.invoke(hz, count, duration=15)
            wave = sent["observations"][0]["payload"]
            self.assertEqual(len(wave["samples"]), 750)
            self.assertEqual(wave["sampling_hz"], 50)
            self.assertEqual(response["capture"]["durationSeconds"], 15)
    def test_short_actual_window_is_rejected(self):
        with self.assertRaises(HTTPException) as ctx:
            self.invoke(25, 350, duration=15)
        self.assertEqual(ctx.exception.detail["code"], "invalid_ppg_actual_duration")

    def test_admin_records_are_user_scoped_and_list_has_no_waveform(self):
        response, sent, source = self.invoke(100, 11960, duration=120)
        rows, total = ppg_sampling.admin_list(self.db, user_id=6)
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["sourceHz"], 100)
        self.assertEqual(rows[0]["targetHz"], 100)
        self.assertEqual(rows[0]["sampleCount"], 11960)
        self.assertNotIn("source", rows[0])
        self.assertEqual(ppg_sampling.admin_list(self.db, user_id=7), ([], 0))
        self.assertIsNone(ppg_sampling.admin_detail(self.db, rows[0]["captureId"], 7))
        detail = ppg_sampling.admin_detail(self.db, rows[0]["captureId"], 6)
        self.assertEqual(detail["source"]["infrared_samples"], source["infrared_samples"])
        self.assertEqual(detail["assessment"]["status"], "quality_insufficient")
    def test_upstream_failure_keeps_capture(self):
        from app.services import bioage_client
        payload = {key: [1.] * 1500 for key in ("red_samples", "infrared_samples", "acceleration_x", "acceleration_y", "acceleration_z")}
        payload.update(sample_rate_hz=100, duration_seconds=15, captured_at="2026-10-28T08:00:00+08:00")
        req = AsyncMock(); req.json.return_value = payload
        with patch.object(api.bioage_consent, "get_consent", return_value={}), patch.object(api.bioage_consent, "is_current", return_value=True), patch.object(api.bioage_onboarding, "initialize"), patch.object(api.bioage_client, "assess", side_effect=bioage_client.BioageError("failed", status=503)):
            with self.assertRaises(HTTPException):
                asyncio.run(api.h5_bioage_ppg_assess(req, {"id": 6, "birthday": "1990-01-01"}, self.db))
        rows, total = ppg_sampling.admin_list(self.db, user_id=6)
        self.assertEqual(total, 1)
        self.assertEqual(rows[0]["assessment"]["status"], "upstream_failed")

    def test_four_capture_is_stored_with_real_corrected_assessment(self):
        payload = {key: [1.] * 1500 for key in ("red_samples", "infrared_samples", "acceleration_x", "acceleration_y", "acceleration_z")}
        payload.update(sample_rate_hz=100, duration_seconds=15, captured_at="2026-10-28T08:00:00+08:00")
        req = AsyncMock(); req.json.return_value = payload
        with patch.object(api.bioage_consent, "get_consent", return_value={}), patch.object(api.bioage_consent, "is_current", return_value=True), patch.object(api.bioage_onboarding, "initialize"), patch.object(api.bioage_client, "assess", return_value={"assessmentId": "real-four", "dataKind": "real", "safeToDisplay": True, "actualAge": 32., "biologicalAge": 55., "ppgStatus": "real_estimate_unvalidated"}) as send:
            response = asyncio.run(api.h5_bioage_ppg_assess(req, {"id": 4, "birthday": "1990-01-01"}, self.db))
            send.assert_called_once()
            self.assertEqual(send.call_args.args[0], 4)
        rows, total = ppg_sampling.admin_list(self.db, user_id=4)
        self.assertEqual(total, 1)
        self.assertFalse(rows[0]["assessment"].get("isDemo", False))
        self.assertEqual(response["data"]["report"]["biologicalAge"], 55.)
        self.assertEqual(response["data"]["report"]["rawBiologicalAge"], 55.)

    def test_native_100_screenshot_window(self):
        response, sent, source = self.invoke(100, 11960, duration=120)
        wave = sent["observations"][0]["payload"]
        self.assertEqual(wave["sampling_hz"], 100)
        self.assertEqual(wave["samples"], source["red_samples"])
        self.assertEqual(response["capture"]["durationSeconds"], 119.6)

    def test_native_50_unchanged(self):
        response, sent, source = self.invoke(50, 6000)
        self.assertEqual(sent["observations"][0]["payload"]["samples"], source["red_samples"])
        self.assertFalse(response["capture"]["resampled"])
    def test_missing_samples_not_filled(self):
        with self.assertRaises(HTTPException) as ctx:
            self.invoke(25, 2048)
        self.assertEqual(ctx.exception.detail["code"], "ppg_duration_mismatch")
    def test_gap_not_interpolated(self):
        with self.assertRaises(HTTPException) as ctx:
            self.invoke(25, 3000, 1)
        self.assertEqual(ctx.exception.detail["code"], "ppg_capture_gaps")
        row = self.db.execute(select(ppg_sampling.captures)).mappings().one()
        self.assertEqual(json.loads(row["source_json"])["assessment"]["status"], "rejected")
    def test_all_channels_resampling(self):
        for samples in ([0, 2, 4], [1, -1, 3]):
            converted = ppg_sampling.to_50(samples, 25)
            self.assertEqual(converted[::2], samples)
            self.assertEqual(len(converted) / 50, len(samples) / 25)
            self.assertEqual(converted[-1], samples[-1])
        with self.assertRaises(ValueError):
            ppg_sampling.to_50([1, 2], 100)

if __name__ == "__main__":
    unittest.main()
