import unittest
from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.services import h5_xiaoqing_actions as actions


class ActionHubTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        self.db = Session(self.engine)
        self.db.execute(text("create table app_user(id integer primary key)"))
        self.db.execute(text("insert into app_user values(1),(2)"))
        self.db.commit()
        actions.initialize_schema(self.db)
        self.day = datetime.now(timezone(timedelta(hours=8))).date()

    def tearDown(self):
        self.db.close(); self.engine.dispose()

    def submit(self, action, **extra):
        return actions.save_hub_checkin(self.db, 1, "breathing-3m", {
            "action": action, "recordDate": self.day.isoformat(), **extra})

    def test_persisted_started_and_completed_are_recoverable(self):
        self.submit("started")
        self.submit("completed", confirmed=True, note="完成后较放松")
        self.db.close(); self.db = Session(self.engine)
        result = actions.action_hub_records(self.db, 1, self.day)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["action"], "completed")
        self.assertEqual(result[0]["note"], "完成后较放松")

    def test_repeat_start_and_complete_save_only_one_of_each(self):
        self.submit("started"); self.submit("started")
        self.submit("completed", confirmed=True); self.submit("completed", confirmed=True)
        count = self.db.execute(text("select count(*) from h5_intervention_checkin")).scalar()
        self.assertEqual(count, 2)

    def test_cross_user_and_date_are_isolated(self):
        self.submit("started")
        self.assertEqual(actions.action_hub_records(self.db, 2, self.day), [])
        self.assertEqual(actions.action_hub_records(self.db, 1, self.day - timedelta(days=1)), [])

    def test_history_cannot_be_backfilled(self):
        with self.assertRaises(ValueError):
            self.submit("started", recordDate=(self.day - timedelta(days=1)).isoformat())

    def test_completion_requires_explicit_confirmation_and_start(self):
        with self.assertRaises(ValueError):
            self.submit("completed", confirmed=True)
        self.submit("started")
        with self.assertRaises(ValueError):
            self.submit("completed")
        self.assertEqual(actions.action_hub_records(self.db, 1, self.day)[0]["action"], "started")

    def test_completed_record_cannot_be_restarted(self):
        self.submit("started"); self.submit("completed", confirmed=True)
        result = self.submit("started")
        self.assertTrue(result["duplicate"])
        self.assertEqual(result["action"], "completed")


if __name__ == "__main__":
    unittest.main()
