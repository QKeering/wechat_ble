import unittest

from app.services.public_pages import (
    DEFAULT_APP_USER_AGREEMENT,
    DEFAULT_USER_AGREEMENT,
    user_agreement_source,
)


class UserAgreementSourceTests(unittest.TestCase):
    def test_app_scope_uses_store_agreement(self):
        self.assertEqual(
            user_agreement_source("app"),
            ("APP_STORE_USER_AGREEMENT", DEFAULT_APP_USER_AGREEMENT),
        )
        self.assertEqual(
            user_agreement_source(" app "),
            ("APP_STORE_USER_AGREEMENT", DEFAULT_APP_USER_AGREEMENT),
        )

    def test_default_scope_keeps_mini_program_agreement(self):
        for scope in ("", None, "mini-program"):
            self.assertEqual(
                user_agreement_source(scope),
                ("APP_SYSTEM_USER", DEFAULT_USER_AGREEMENT),
            )

    def test_app_agreement_is_not_mini_program_only(self):
        self.assertIn("App 及微信小程序", DEFAULT_APP_USER_AGREEMENT)
        self.assertNotIn("本小程序", DEFAULT_APP_USER_AGREEMENT)
