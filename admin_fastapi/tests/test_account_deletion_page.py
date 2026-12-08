import unittest
from unittest.mock import patch

from app.core.config import settings
from app.services.public_pages import account_deletion_html


class AccountDeletionPageTests(unittest.TestCase):
    def test_page_explains_in_app_path_and_processing_time(self):
        body = account_deletion_html()
        for keyword in ("我的", "个人信息", "注销账号", "15 个工作日"):
            self.assertIn(keyword, body)

    def test_contact_email_is_rendered(self):
        with patch.object(settings, "app_public_contact_email", "privacy@example.com"), \
                patch.object(settings, "app_public_operator_name", "QKeer 智能指环"):
            body = account_deletion_html()
        self.assertIn("mailto:privacy@example.com", body)
        self.assertIn("QKeer 智能指环", body)

    def test_configured_values_are_escaped(self):
        with patch.object(settings, "app_public_operator_name", "<script>alert(1)</script>"):
            body = account_deletion_html()
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertIn("&lt;script&gt;", body)

    def test_falls_back_to_store_contact_when_email_missing(self):
        # A user who cannot sign in cannot use the in-app feedback form
        # (it requires a token), so the deletion page must fall back to a
        # publicly reachable channel instead.
        with patch.object(settings, "app_public_contact_email", ""):
            body = account_deletion_html()
        self.assertIn("应用商店页面公示的开发者联系方式", body)
        self.assertNotIn("在线反馈", body)
        self.assertNotIn("mailto:", body)
