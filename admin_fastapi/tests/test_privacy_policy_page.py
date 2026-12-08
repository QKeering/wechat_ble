import unittest
from unittest.mock import patch

from app.core.config import settings
from app.services.public_pages import (
    DEFAULT_APP_PRIVACY_POLICY,
    DEFAULT_PRIVACY_POLICY,
    app_policy_content,
    privacy_policy_html,
    privacy_policy_source,
)


class PrivacyPolicyPageTests(unittest.TestCase):
    def test_scope_app_uses_store_policy(self):
        self.assertEqual(
            privacy_policy_source("app"), ("APP_STORE_PRIVACY", DEFAULT_APP_PRIVACY_POLICY)
        )
        self.assertEqual(
            privacy_policy_source(" APP "), ("APP_STORE_PRIVACY", DEFAULT_APP_PRIVACY_POLICY)
        )

    def test_default_scope_keeps_mini_program_policy(self):
        for scope in ("", None, "mini-program"):
            self.assertEqual(
                privacy_policy_source(scope), ("APP_SYSTEM_PRIVACY", DEFAULT_PRIVACY_POLICY)
            )

    def test_default_policy_covers_required_topics(self):
        body = privacy_policy_html()
        for keyword in ("手机号", "蓝牙", "健康与健身数据", "注销账号", "联系我们"):
            self.assertIn(keyword, body)

    def test_configured_policy_replaces_default(self):
        body = privacy_policy_html("<p>自定义政策内容</p>")
        self.assertIn("自定义政策内容", body)
        self.assertNotIn("健康与健身数据：由戒指采集", body)

    def test_operator_and_contact_are_rendered(self):
        with patch.object(settings, "app_public_operator_name", "测试运营方"), \
                patch.object(settings, "app_public_contact_email", "privacy@example.com"):
            body = privacy_policy_html()
        self.assertIn("测试运营方", body)
        self.assertIn("mailto:privacy@example.com", body)

    def test_operator_name_is_escaped(self):
        with patch.object(settings, "app_public_operator_name", "<script>alert(1)</script>"):
            body = privacy_policy_html()
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertIn("&lt;script&gt;", body)

    def test_contact_email_is_escaped_everywhere(self):
        with patch.object(settings, "app_public_contact_email", 'x"<b>@example.com'):
            body = privacy_policy_html()
        self.assertNotIn("<b>", body)
        self.assertIn("&lt;b&gt;", body)

    def test_links_to_account_deletion_page(self):
        body = privacy_policy_html()
        self.assertIn('href="/app/account-deletion"', body)

    def test_default_policy_mentions_app_package(self):
        self.assertIn("com.qkeer.smartring", DEFAULT_APP_PRIVACY_POLICY)

    def test_app_policy_content_prepends_operator_and_contact(self):
        with patch.object(settings, "app_public_operator_name", "测试运营方"), \
                patch.object(settings, "app_public_contact_email", "privacy@example.com"):
            body = app_policy_content("<h2>正文</h2>")
        self.assertTrue(body.startswith("<p>运营方：测试运营方"))
        self.assertIn("mailto:privacy@example.com", body)
        self.assertIn("<h2>正文</h2>", body)

    def test_app_policy_content_escapes_operator(self):
        with patch.object(settings, "app_public_operator_name", "<script>alert(1)</script>"):
            body = app_policy_content("<h2>正文</h2>")
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertIn("&lt;script&gt;", body)
