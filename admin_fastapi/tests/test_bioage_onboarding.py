import asyncio
import copy
import json
import unittest
from datetime import datetime
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services import ppg_sampling, bioage_client, bioage_consent, bioage_onboarding as onboarding
from app.api import h5_xiaoqing
from fastapi import HTTPException
from unittest.mock import AsyncMock


class OnboardingTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        bioage_consent.metadata.create_all(self.engine)
        onboarding.metadata.create_all(self.engine)
        ppg_sampling.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.user = {"id": 6, "birthday": "1990-01-01", "sex": 2}
        self.patches = [patch.object(settings, "bioage_user_hash_secret", "unit-test-secret"),
                        patch.object(settings, "bioage_basic_username", "test-tenant")]
        for p in self.patches:
            p.start()
        bioage_consent.grant_consent(self.db, 6)
        self.response = {"state": "completed", "app_user_id": bioage_client.app_user_key(6),
                         "data_kind": "real", "assessment_id": "init-1", "profile_version": 1,
                         "input_record_count": 0, "ppg_age": {"value": None}}

    def tearDown(self):
        self.db.close()
        self.engine.dispose()
        for p in self.patches:
            p.stop()

    def test_empty_init_is_persisted_and_not_repeated_when_age_is_null(self):
        with patch.object(bioage_client, "_json", return_value=self.response) as send:
            result = onboarding.initialize(self.db, self.user)
            onboarding.initialize(self.db, self.user)
        self.assertEqual(result["state"], "ready")
        self.assertEqual(send.call_count, 1)
        body = send.call_args.kwargs["payload"]
        self.assertEqual(body["observations"], [])
        self.assertNotIn("assessment_at", body)
        self.assertEqual(set(body["profile"]), {"dob", "timezone", "sex", "menopause_stage"})
        self.assertEqual(body["consent"]["purposes"], bioage_consent.BASE_PURPOSES)
        self.assertNotIn("model_training", body["bio_consent"]["purposes"])

    def test_business_identity_does_not_reuse_legacy_ready_cache(self):
        self.db.execute(onboarding.jobs.insert().values(
            job_key="legacy", user_id=6, state="ready", request_json='{"app_user_id":"qk_old"}',
            request_hash="legacy", result_json='{"state":"ready"}', attempts=1))
        self.db.commit()
        with patch.object(bioage_client, "_json", return_value=self.response) as send:
            onboarding.initialize(self.db, self.user)
            onboarding.initialize(self.db, self.user)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(send.call_args.kwargs["payload"]["app_user_id"], "6")
        self.assertEqual(bioage_client.app_user_key(4), "4")
        with self.assertRaises(bioage_client.BioageError):
            bioage_client.assert_owner({"app_user_id": "qk_old"}, 6)

    def test_timeout_replays_identical_request_across_sessions(self):
        bodies = []
        def send(path, **kwargs):
            bodies.append(copy.deepcopy(kwargs["payload"]))
            if len(bodies) == 1:
                raise bioage_client.BioageError("timeout", status=503)
            return self.response
        with patch.object(bioage_client, "_json", side_effect=send):
            with self.assertRaises(bioage_client.BioageError):
                onboarding.initialize(self.db, self.user)
            self.db.close()
            self.db = Session(self.engine)
            onboarding.initialize(self.db, self.user)
        self.assertEqual(bodies[0], bodies[1])

    def test_invalid_profile_never_calls_upstream(self):
        for dob in ("", "not-a-date", "2099-01-01"):
            with patch.object(bioage_client, "_json") as send:
                with self.assertRaises(bioage_client.BioageError):
                    onboarding.initialize(self.db, dict(self.user, birthday=dob))
                send.assert_not_called()

    def test_old_or_revoked_consent_cannot_be_promoted(self):
        self.db.execute(bioage_consent.bioage_consent.update().values(version="ppg-bioage-1.0"))
        self.db.commit()
        with patch.object(bioage_client, "_json") as send:
            with self.assertRaises(bioage_client.BioageError) as caught:
                onboarding.initialize(self.db, self.user)
            self.assertEqual(caught.exception.detail, "ppg_consent_required")
            send.assert_not_called()

    def test_grant_retry_preserves_original_timestamp(self):
        first = bioage_consent.get_consent(self.db, 6)
        self.assertEqual(first, bioage_consent.grant_consent(self.db, 6))

    def test_validation_failure_stops_automatic_retries(self):
        with patch.object(bioage_client, "_json", side_effect=bioage_client.BioageError("invalid", status=422)) as send:
            for _ in range(2):
                with self.assertRaises(bioage_client.BioageError):
                    onboarding.initialize(self.db, self.user)
        self.assertEqual(send.call_count, 1)
        row = self.db.execute(select(onboarding.jobs)).mappings().one()
        self.assertEqual(row["state"], "action_required")

    def test_wrong_partition_or_owner_never_marks_ready(self):
        for changes in ({"data_kind": "synthetic"}, {"app_user_id": "another-user"}, {"state": "pending"}):
            self.db.execute(onboarding.jobs.delete())
            self.db.commit()
            with patch.object(bioage_client, "_json", return_value=dict(self.response, **changes)):
                with self.assertRaises(bioage_client.BioageError):
                    onboarding.initialize(self.db, self.user)
            row = self.db.execute(select(onboarding.jobs)).mappings().one()
            self.assertNotEqual(row["state"], "ready")

    def test_measurement_failure_does_not_undo_initialized_profile(self):
        with patch.object(bioage_client, "_json", return_value=self.response):
            onboarding.initialize(self.db, self.user)
        with patch.object(bioage_client, "_json", side_effect=bioage_client.BioageError("bad waveform", status=422)):
            with self.assertRaises(bioage_client.BioageError):
                bioage_client.assess(6, {"observations": [{"kind": "ppg_window"}]})
        self.assertEqual(self.db.execute(select(onboarding.jobs.c.state)).scalar_one(), "ready")

    def test_ppg_route_initializes_before_sending_measurement(self):
        payload = {name: [1] * 5960 for name in ("red_samples", "infrared_samples", "acceleration_x", "acceleration_y", "acceleration_z")}
        payload.update(sample_rate_hz=100, duration_seconds=60, captured_at="2026-10-19T06:00:00+08:00")
        request = AsyncMock()
        request.json.return_value = payload
        order = []
        def init(*args):
            order.append("init")
            return {"state": "ready"}
        def assess(user_id, body):
            order.append("measurement")
            self.assertNotIn("profile", body)
            self.assertNotIn("consent", body)
            self.assertNotIn("bio_consent", body)
            for observation in body["observations"]:
                waveform = observation["payload"]
                self.assertEqual(waveform["unit"], "adc_counts")
                self.assertIn(waveform["optical_mode"], {"reflection", "transmission", "unknown"})
                self.assertIn(waveform["pulse_direction"], {"positive", "negative", "unknown"})
                self.assertIn(waveform["motion_state"], {"rest", "sleep_low_motion", "moving", "unknown"})
                self.assertEqual(waveform["wavelength_nm"], 525)
                self.assertEqual(waveform["pulse_direction"], "positive")
                duration = (datetime.fromisoformat(waveform["window_end"]) - datetime.fromisoformat(waveform["window_start"])).total_seconds()
                self.assertEqual(duration, 59.6)
                self.assertAlmostEqual(duration * waveform["sampling_hz"], len(waveform["samples"]))
            return {"safeToDisplay": False}
        with patch.object(onboarding, "initialize", side_effect=init), patch.object(bioage_client, "assess", side_effect=assess):
            asyncio.run(h5_xiaoqing.h5_bioage_ppg_assess(request, self.user, self.db))
        self.assertEqual(order, ["init", "measurement"])

    def test_failed_initialization_cannot_be_reported_as_collection_needed(self):
        with patch.object(onboarding, "initialize", side_effect=bioage_client.BioageError("invalid init", status=422)), patch.object(bioage_client, "assess") as send:
            with self.assertRaises(HTTPException) as caught:
                h5_xiaoqing.h5_bioage_recalculate(self.user, self.db)
            self.assertEqual(caught.exception.status_code, 422)
            send.assert_not_called()

    def test_v12_overall_status_wins_over_old_excluded_window_flags(self):
        message = h5_xiaoqing._ppg_result_message({"ppgStatus": "quality_insufficient",
            "qualityFlags": ["hardware_confirmation_required"], "releaseStatus": "research_only"})
        self.assertIn("波形质量", message)
        self.assertNotIn("硬件参数缺项", message)

    def test_v12_overview_does_not_treat_research_only_as_output_switch(self):
        report = {"ppgStatus": "quality_insufficient", "releaseStatus": "research_only", "safeToDisplay": False}
        with patch.object(bioage_client, "is_configured", return_value=True), patch.object(bioage_client, "latest", return_value=report):
            result = h5_xiaoqing.h5_bioage_overview(self.user)
        self.assertIn("波形质量", result["data"]["message"])

    def test_v12_hardware_message_names_actual_missing_fields(self):
        message = h5_xiaoqing._ppg_result_message({"ppgStatus": "hardware_confirmation_required",
            "ppgQuality": [{"missing_fields": ["gain_constant"]}]})
        self.assertIn("gain_constant", message)


if __name__ == "__main__":
    unittest.main()
