import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

from app.services import ai_growth, lifestyle_reports as service


def rows(day):
    return [{"recordDate": (day - timedelta(days=i)).isoformat(), "sleepScore": 82,
             "sleepTotalTime": 420, "motionScore": 90, "totalSteps": 8200,
             "totalCalorie": 328, "stressAvg": 35, "stressNormalTime": 12,
             "sleepStartTime": "2026-10-18T23:00:00", "sleepEndTime": "2026-10-19T07:00:00"} for i in range(1, 15)]


class LifestyleReportTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.db = Session(self.engine)
        self.day = date(2026, 10, 19)
        self.clock = patch.object(service, "today", return_value=self.day)
        self.clock.start()
        self.qwen = patch.object(ai_growth, "lifestyle_insights", return_value={"model": "qwen-test", "insights": {
            "sleep": ["保持规律作息。", "睡前适当放松。"], "activity": ["保持轻量活动。", "久坐后起身走动。"],
            "stress": ["感到紧张时暂停休息。", "留意压力与生活节奏。"]}})
        self.model = self.qwen.start()

    def tearDown(self):
        self.qwen.stop(); self.clock.stop(); self.db.close(); self.engine.dispose()

    def load(self, start, end):
        return rows(self.day)

    def test_same_day_is_immutable_and_calls_qwen_only_once(self):
        first = service.generate(self.db, 1, self.load)
        with patch.object(service, "snapshot", side_effect=AssertionError("must not reload")):
            second = service.generate(self.db, 1, self.load)
        self.assertTrue(second["cached"])
        self.assertEqual(first["generatedAt"], second["generatedAt"])
        self.assertEqual(self.model.call_count, 1)
        self.assertEqual(first["windowStart"], "2026-10-12")
        self.assertEqual(first["windowEnd"], "2026-10-18")

    def test_user_isolation_and_date_history(self):
        service.generate(self.db, 1, self.load)
        self.assertIsNone(service.read(self.db, 2, self.day))
        self.assertEqual(service.history(self.db, 2), [])
        with patch.object(service, "today", return_value=self.day + timedelta(days=1)):
            service.generate(self.db, 1, self.load)
        self.assertEqual(len(service.history(self.db, 1)), 2)
        self.assertEqual(self.model.call_count, 2)

    def test_failed_qwen_not_cached_and_retry_reuses_snapshot(self):
        self.model.side_effect = ai_growth.GrowthAIError("temporary")
        with self.assertRaises(ai_growth.GrowthAIError):
            service.generate(self.db, 1, self.load)
        self.assertIsNone(service.read(self.db, 1, self.day))
        self.model.side_effect = None
        service.generate(self.db, 1, lambda *args: self.fail("snapshot must stay frozen"))
        self.assertIsNotNone(service.read(self.db, 1, self.day))

    def test_active_generation_is_not_sent_to_qwen_twice(self):
        service.metadata.create_all(self.engine)
        self.db.execute(service.reports.insert().values(report_key="1:2026-10-19:7", user_id=1,
            report_date="2026-10-19", days=7, state="generating", lease="active", lease_until="2099-01-01"))
        self.db.commit()
        with self.assertRaises(service.ReportError) as caught:
            service.generate(self.db, 1, self.load)
        self.assertEqual(caught.exception.status, 409)
        self.model.assert_not_called()

    def test_zero_placeholder_rows_are_not_real_data(self):
        with self.assertRaises(service.ReportError) as caught:
            service.generate(self.db, 1, lambda *args: [{"recordDate": "2026-10-18", "totalSteps": 0, "sleepTotalTime": 0}])
        self.assertEqual(caught.exception.status, 422)
        self.model.assert_not_called()

    def test_missing_metrics_remain_null_and_zero_delta_is_valid(self):
        snap = service.snapshot(rows(self.day), self.day, 7)
        self.assertIsNone(snap["metrics"]["sleepHeartRate"]["average"])
        self.assertIsNone(snap["metrics"]["standingHours"]["average"])
        self.assertEqual(snap["metrics"]["steps"]["delta"], 0)
        self.assertEqual(snap["metrics"]["sleepHours"]["average"], 7)
        self.assertIsNone(snap["stressPeriods"])

    def test_qwen_contract_rejects_numbers_and_wrong_keys(self):
        self.qwen.stop()
        from app.core.config import settings
        for output in ({"sleep": ["睡眠82分", "规律作息"], "activity": ["走动", "休息"], "stress": ["放松", "休息"]}, {"text": "wrong"}):
            with patch.object(settings, "dashscope_api_key", "test-key"), patch.object(settings, "dashscope_chat_model", "qwen-test"), patch.object(ai_growth, "_post_json", return_value={"choices": [{"message": {"content": json.dumps(output)}}]}):
                with self.assertRaises(ai_growth.GrowthAIError):
                    ai_growth.lifestyle_insights({})

    def test_history_retries_1412_after_rollback_without_model_call(self):
        service._ensure_schema(self.db)
        execute = self.db.execute
        error = OperationalError("SELECT", {}, Exception(1412, "Table definition has changed"))
        with patch.object(self.db, "execute", side_effect=[error, execute(select(service.reports))]) as query, patch.object(self.db, "rollback", wraps=self.db.rollback) as rollback:
            self.assertEqual(service.history(self.db, 1), [])
            self.assertEqual(query.call_count, 2)
            rollback.assert_called_once()
        self.model.assert_not_called()

    def test_saved_report_retries_1412_and_keeps_original_snapshot(self):
        original = service.generate(self.db, 1, self.load)
        execute = self.db.execute
        calls = 0
        def transient(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise OperationalError("SELECT", {}, Exception(1412, "Table definition has changed"))
            return execute(*args, **kwargs)
        with patch.object(self.db, "execute", side_effect=transient):
            saved = service.read(self.db, 1, self.day)
        self.assertEqual(saved["generatedAt"], original["generatedAt"])
        self.assertEqual(self.model.call_count, 1)

    def test_other_database_errors_are_not_retried(self):
        service._ensure_schema(self.db)
        error = OperationalError("SELECT", {}, Exception(1142, "permission denied"))
        with patch.object(self.db, "execute", side_effect=error) as query:
            with self.assertRaises(OperationalError):
                service.history(self.db, 1)
            self.assertEqual(query.call_count, 1)


if __name__ == "__main__":
    unittest.main()
