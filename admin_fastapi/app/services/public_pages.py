"""Public legal pages served without authentication (Google Play requirements).

Kept free of app/API imports so it can be unit-tested without the heavy
service layer (mediapipe, AI clients, ...).
"""
from html import escape as html_escape

from app.core.config import settings

ACCOUNT_DELETION_RESPONSE_WORKDAYS = 15


def public_contact_text() -> tuple[str, str]:
    """Return (html, plain text) contact channels for the public deletion page."""
    email = str(settings.app_public_contact_email or "").strip()
    if email:
        safe_email = html_escape(email)
        return f'<a href="mailto:{safe_email}">{safe_email}</a>', email
    return "App 内「我的 → 在线反馈」", "Me → Feedback in the app"


def account_deletion_html() -> str:
    operator_name = html_escape(
        str(settings.app_public_operator_name or "").strip() or "QKeer 智能指环运营方"
    )
    contact_html, contact_text = public_contact_text()
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>QKeer 智能指环 · 账号与数据删除</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ margin: 0; padding: 32px 20px 56px; background: #f7f8fa; color: #1f2329; line-height: 1.75;
    font-family: -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }}
  main {{ max-width: 760px; margin: 0 auto; padding: 32px 28px; background: #fff;
    border-radius: 16px; box-shadow: 0 8px 30px rgba(15, 23, 42, 0.06); }}
  h1 {{ margin: 0 0 8px; font-size: 24px; }}
  h2 {{ margin: 28px 0 8px; font-size: 17px; }}
  p, li {{ margin: 8px 0; font-size: 15px; color: #3d4652; }}
  .meta {{ margin: 0 0 20px; font-size: 13px; color: #6b7280; }}
  a {{ color: #2563eb; }}
  section[lang="en"] {{ margin-top: 36px; padding-top: 24px; border-top: 1px solid #e5e7eb; }}
</style>
</head>
<body>
<main>
  <h1>账号与数据删除说明</h1>
  <p class="meta">适用于 QKeer 智能指环 App（应用包名 com.qkeer.smartring），运营方：{operator_name}</p>

  <h2>一、在 App 内注销账号</h2>
  <ol>
    <li>打开 App 并登录账号；</li>
    <li>进入「我的」→「个人信息」；</li>
    <li>点击页面底部的「注销账号」，阅读提示后二次确认。</li>
  </ol>
  <p>注销后账号立即停用且无法再次登录，已登录设备的凭证随即失效。</p>

  <h2>二、无法登录时如何申请</h2>
  <p>如无法登录 App，可通过 {contact_html} 联系我们，并在申请中注明注册手机号以及希望删除的数据范围。我们会在收到申请后的 {ACCOUNT_DELETION_RESPONSE_WORKDAYS} 个工作日内核实身份并处理。</p>

  <h2>三、删除范围</h2>
  <p>注销会停用账号并禁止后续登录。个人资料、设备绑定关系与健康数据（心率、血氧、体温、睡眠、活动等）将按《隐私政策》及适用法律法规的要求保留或处理；如需一并删除上述数据，请在申请中明确提出，我们会在核实身份后按适用法律处理。</p>

  <h2>四、联系我们</h2>
  <p>{operator_name} · {contact_html}</p>

  <section lang="en">
    <h2>Delete your QKeer account and data</h2>
    <p>To delete your account, open the QKeer app, go to “Me” → “Profile” and tap “Delete account” at the bottom of the page, then confirm. The account is deactivated immediately and can no longer sign in.</p>
    <p>If you cannot sign in, contact us via {contact_text} and include your registered phone number and the data you want deleted. We verify requests and respond within {ACCOUNT_DELETION_RESPONSE_WORKDAYS} business days. Profile information, device bindings and health data are retained or processed as described in our Privacy Policy and applicable law unless you request their deletion in the same application.</p>
  </section>
</main>
</body>
</html>"""
