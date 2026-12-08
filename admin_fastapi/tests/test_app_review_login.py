import unittest
from unittest.mock import patch

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.services import app_auth as auth

REVIEW_PHONE = "13900000000"
REVIEW_CODE = "246810"


class RedisFake:
    def __init__(self):
        self.values = {}

    def get(self, key):
        return self.values.get(key)

    def setex(self, key, ttl, value):
        self.values[key] = value

    def incr(self, key):
        value = int(self.values.get(key) or 0) + 1
        self.values[key] = str(value)
        return value

    def expire(self, key, ttl):
        return True

    def delete(self, key):
        self.values.pop(key, None)


class ReviewLoginTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False})
        self.db = Session(self.engine)
        self.redis = RedisFake()
        self.db.execute(text(
            "CREATE TABLE app_user(id INTEGER PRIMARY KEY,phone TEXT,open_id TEXT,status INTEGER,"
            "del_flag INTEGER,last_ip TEXT,last_login_time TEXT,update_time TEXT)"
        ))
        self.db.execute(
            text("INSERT INTO app_user VALUES(7,:phone,'wx-review',0,0,'','','old')"),
            {"phone": REVIEW_PHONE},
        )
        self.db.commit()
        self.settings_patch = patch.multiple(
            auth.settings,
            app_review_login_enabled=True,
            app_review_login_phone=REVIEW_PHONE,
            app_review_login_code=REVIEW_CODE,
        )
        self.settings_patch.start()

    def tearDown(self):
        self.settings_patch.stop()
        self.db.close()
        self.engine.dispose()

    def test_review_code_logs_in_without_sms_code(self):
        with patch.object(auth, "record_login"):
            token = auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, REVIEW_CODE, None)
        self.assertTrue(token)

    def test_review_login_trims_whitespace(self):
        with patch.object(auth, "record_login"):
            token = auth.login_by_phone(
                self.db, self.redis, f" {REVIEW_PHONE} ", f" {REVIEW_CODE} ", None
            )
        self.assertTrue(token)
        self.assertEqual(self.db.execute(text("SELECT count(*) FROM app_user")).scalar(), 1)

    def test_review_code_rejected_for_other_phone(self):
        with self.assertRaises(auth.AppAuthError):
            auth.login_by_phone(self.db, self.redis, "13900000001", REVIEW_CODE, None)

    def test_wrong_code_rejected_for_review_phone(self):
        self.redis.setex(auth.PHONE_CODE_KEY + REVIEW_PHONE, 300, "135790")
        with self.assertRaises(auth.AppAuthError):
            auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, "000000", None)

    def test_disabled_flag_fails_closed(self):
        with patch.object(auth.settings, "app_review_login_enabled", False):
            with self.assertRaises(auth.AppAuthError):
                auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, REVIEW_CODE, None)

    def test_missing_config_fails_closed(self):
        with patch.object(auth.settings, "app_review_login_code", ""):
            with self.assertRaises(auth.AppAuthError):
                auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, REVIEW_CODE, None)

    def test_review_login_does_not_consume_pending_sms_code(self):
        self.redis.setex(auth.PHONE_CODE_KEY + REVIEW_PHONE, 300, "135790")
        with patch.object(auth, "record_login"):
            auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, REVIEW_CODE, None)
        self.assertEqual(self.redis.get(auth.PHONE_CODE_KEY + REVIEW_PHONE), "135790")

    def test_review_login_locks_after_repeated_failures(self):
        for _ in range(auth.REVIEW_LOGIN_MAX_ATTEMPTS):
            with self.assertRaises(auth.AppAuthError):
                auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, "000000", None)
        with self.assertRaises(auth.AppAuthError) as caught:
            auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, REVIEW_CODE, None)
        self.assertIn("尝试次数过多", str(caught.exception))

    def test_successful_review_login_clears_failure_counter(self):
        with self.assertRaises(auth.AppAuthError):
            auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, "000000", None)
        with patch.object(auth, "record_login"):
            auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, REVIEW_CODE, None)
        self.assertIsNone(self.redis.get(auth.REVIEW_LOGIN_ATTEMPT_KEY + REVIEW_PHONE))

    def test_sms_success_also_clears_failure_counter(self):
        with self.assertRaises(auth.AppAuthError):
            auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, "000000", None)
        self.redis.setex(auth.PHONE_CODE_KEY + REVIEW_PHONE, 300, "135790")
        with patch.object(auth, "record_login"):
            auth.login_by_phone(self.db, self.redis, REVIEW_PHONE, "135790", None)
        self.assertIsNone(self.redis.get(auth.REVIEW_LOGIN_ATTEMPT_KEY + REVIEW_PHONE))

    def test_normal_phone_attempts_do_not_touch_review_counter(self):
        with self.assertRaises(auth.AppAuthError):
            auth.login_by_phone(self.db, self.redis, "13900000001", "000000", None)
        self.assertIsNone(self.redis.get(auth.REVIEW_LOGIN_ATTEMPT_KEY + "13900000001"))
