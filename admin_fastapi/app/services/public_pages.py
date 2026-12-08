"""Public legal pages served without authentication (Google Play requirements).

Kept free of app/API imports so it can be unit-tested without the heavy
service layer (mediapipe, AI clients, ...).
"""
from html import escape as html_escape

from app.core.config import settings

ACCOUNT_DELETION_RESPONSE_WORKDAYS = 15

_PAGE_STYLE = """
  :root { color-scheme: light; }
  body { margin: 0; padding: 32px 20px 56px; background: #f7f8fa; color: #1f2329; line-height: 1.75;
    font-family: -apple-system, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }
  main { max-width: 760px; margin: 0 auto; padding: 32px 28px; background: #fff;
    border-radius: 16px; box-shadow: 0 8px 30px rgba(15, 23, 42, 0.06); }
  h1 { margin: 0 0 8px; font-size: 24px; }
  h2 { margin: 28px 0 8px; font-size: 17px; }
  p, li { margin: 8px 0; font-size: 15px; color: #3d4652; }
  .meta { margin: 0 0 20px; font-size: 13px; color: #6b7280; }
  a { color: #2563eb; }
  section[lang="en"] { margin-top: 36px; padding-top: 24px; border-top: 1px solid #e5e7eb; }
"""


def _legal_page_shell(title: str, body_html: str) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html_escape(title)}</title>
<style>{_PAGE_STYLE}</style>
</head>
<body>
<main>
{body_html}
</main>
</body>
</html>"""


DEFAULT_PRIVACY_POLICY = """
<h2>QKeer智能指环隐私政策</h2>
<p>我们重视您的隐私和个人信息保护。本政策说明 QKeer智能指环小程序如何收集、使用、保存和保护您的信息。</p>
<h3>一、信息收集</h3>
<p>为向您提供账号登录、设备连接、健康数据展示和数据同步服务，我们可能收集您的微信授权信息、手机号、设备信息、蓝牙连接信息，以及由智能指环采集并同步的心率、血氧、体温、活动、睡眠等健康相关数据。</p>
<h3>二、信息使用</h3>
<p>上述信息仅用于完成身份识别、设备绑定、数据同步、健康趋势展示、算法评分和服务安全保障。未经您的授权，我们不会将您的个人信息用于与本服务无关的用途。</p>
<h3>三、信息存储与保护</h3>
<p>我们会采取合理的安全措施保护您的个人信息，防止信息丢失、被不当使用、未经授权访问或披露。</p>
<h3>四、用户权利</h3>
<p>您可以在小程序内查看、修改相关个人资料，也可以通过解绑设备、退出登录等方式管理您的授权。</p>
<h3>五、联系我们</h3>
<p>如您对本隐私政策或个人信息保护有疑问，可通过小程序内客服或运营方公布的联系方式与我们联系。</p>
"""


def privacy_policy_source(scope: str | None) -> tuple[str, str]:
    """Map a request scope to (sys_configuration key, default HTML).

    App builds request ``scope=app`` so the in-app agreement matches the
    public Play/App Store policy; other clients keep the mini-program policy.
    """
    if str(scope or "").strip().lower() == "app":
        return "APP_STORE_PRIVACY", DEFAULT_APP_PRIVACY_POLICY
    return "APP_SYSTEM_PRIVACY", DEFAULT_PRIVACY_POLICY


DEFAULT_USER_AGREEMENT = """
<h2>QKeer智能指环用户协议</h2>
<p>欢迎使用 QKeer智能指环小程序。请您在使用本服务前仔细阅读并理解本协议。</p>
<h3>一、服务内容</h3>
<p>本小程序为用户提供智能指环设备连接、健康数据同步、健康指标展示、趋势分析和相关辅助功能。</p>
<h3>二、账号与使用规范</h3>
<p>您应保证提交的信息真实、准确，并妥善保管账号及设备。您不得利用本服务从事违法违规或损害他人合法权益的行为。</p>
<h3>三、健康数据说明</h3>
<p>本服务展示的健康数据和评分仅用于日常健康管理参考，不作为医学诊断、治疗或用药依据。如您身体不适，请及时咨询专业医疗机构。</p>
<h3>四、设备与网络</h3>
<p>部分功能依赖蓝牙、网络连接和智能指环设备状态。因设备未连接、网络异常、系统权限限制等原因，可能导致部分功能暂时不可用。</p>
<h3>五、协议变更</h3>
<p>我们可能根据服务调整更新本协议。更新后继续使用本服务，即视为您已理解并接受更新内容。</p>
"""


DEFAULT_APP_USER_AGREEMENT = """
<h2>QKeer 智能指环用户协议</h2>
<p>欢迎使用 QKeer 智能指环 App 及微信小程序（以下统称“本服务”）。请您在使用本服务前仔细阅读并理解本协议。</p>
<h3>一、服务内容</h3>
<p>本服务为用户提供智能指环设备连接、健康数据同步、健康指标展示、趋势分析和相关辅助功能。</p>
<h3>二、账号与使用规范</h3>
<p>您应保证提交的信息真实、准确，并妥善保管账号及设备。您不得利用本服务从事违法违规或损害他人合法权益的行为。</p>
<h3>三、健康数据说明</h3>
<p>本服务展示的健康数据和评分仅用于日常健康管理参考，不作为医学诊断、治疗或用药依据。如您身体不适，请及时咨询专业医疗机构。</p>
<h3>四、设备与网络</h3>
<p>部分功能依赖蓝牙、网络连接和智能指环设备状态。因设备未连接、网络异常、系统权限限制等原因，可能导致部分功能暂时不可用。</p>
<h3>五、协议变更</h3>
<p>我们可能根据服务调整更新本协议。更新后继续使用本服务，即视为您已理解并接受更新内容。</p>
"""


def user_agreement_source(scope: str | None) -> tuple[str, str]:
    if str(scope or "").strip().lower() == "app":
        return "APP_STORE_USER_AGREEMENT", DEFAULT_APP_USER_AGREEMENT
    return "APP_SYSTEM_USER", DEFAULT_USER_AGREEMENT


def public_contact_text() -> tuple[str, str]:
    """Return (html, escaped plain text) contact channels for public pages.

    The fallback must stay reachable without an App session: the deletion page
    is mainly visited by people who already uninstalled the app or cannot sign
    in, so an in-app feedback form (``/app/feedback/submit`` requires a token)
    is not a valid contact channel for them. The app-store developer contact is
    public and always reachable.
    """
    email = str(settings.app_public_contact_email or "").strip()
    if email:
        safe_email = html_escape(email)
        return f'<a href="mailto:{safe_email}">{safe_email}</a>', safe_email
    return (
        "应用商店页面公示的开发者联系方式",
        "the developer contact shown on the app store listing",
    )


def public_operator_name() -> str:
    return html_escape(str(settings.app_public_operator_name or "").strip() or "QKeer 智能指环运营方")


DEFAULT_APP_PRIVACY_POLICY = """
<h2>一、适用范围</h2>
<p>本政策适用于 QKeer 智能指环 App（应用包名 com.qkeer.smartring，含 Android 与 iOS 版本）及微信小程序。</p>

<h2>二、我们收集的信息</h2>
<ul>
  <li>账号信息：手机号；小程序端还包括微信授权信息。</li>
  <li>设备与连接信息：智能指环的型号、MAC/设备标识、固件版本、蓝牙扫描与连接记录。</li>
  <li>健康与健身数据：由戒指采集并同步的心率、血氧、体温、睡眠、活动等数据。</li>
  <li>使用与诊断信息：页面操作记录、蓝牙诊断日志、错误与崩溃信息，用于定位和修复问题。</li>
</ul>

<h2>三、信息用途</h2>
<ul>
  <li>账号登录、身份识别与账号安全；</li>
  <li>连接戒指、同步数据、展示健康趋势与评分；</li>
  <li>客户服务、故障排查、产品改进与安全合规；</li>
  <li>健康数据不会用于广告投放，本服务不含第三方广告。</li>
</ul>

<h2>四、权限说明</h2>
<p>蓝牙权限用于发现并连接附近的智能戒指；Android 12 以下及部分系统的蓝牙扫描还需要定位权限；相机与相册仅用于戒指尺寸识别和提交问题反馈。拒绝授权只会影响对应功能。</p>

<h2>五、存储与安全</h2>
<p>数据通过 HTTPS 传输并保存在我们的服务器，我们采取访问控制与最小权限措施保护个人信息。信息在账号存续期间保留；注销账号后的处理方式见<a href="/app/account-deletion">账号与数据删除说明</a>，或通过下方联系方式申请删除。</p>

<h2>六、共享与委托处理</h2>
<p>除法律法规要求或另行取得您的同意外，我们不会共享您的个人信息。短信验证、AI 能力等受托服务商仅在必要范围内、按我们的指令处理数据。</p>

<h2>七、您的权利</h2>
<ul>
  <li>查看、更正个人资料；</li>
  <li>解绑设备、退出登录；</li>
  <li>注销账号并申请删除数据（App 内路径：我的 → 个人信息 → 注销账号）；</li>
  <li>在系统设置中关闭或撤回权限授权。</li>
</ul>

<h2>八、未成年人</h2>
<p>本服务面向成年用户。未成年人应在监护人同意和指导下使用。</p>

<h2>九、政策更新</h2>
<p>政策更新后会在 App 内展示，重大变更会以显著方式提示。</p>

<h2>十、联系我们</h2>
<p>如您对本隐私政策或个人信息保护有疑问、投诉或需要行使上述权利，可通过 App 内「我的 → 在线反馈」或应用商店页面公示的开发者联系方式与我们联系。</p>
"""


def app_policy_content(body: str) -> str:
    """Prepend operator/contact info to the in-app (``scope=app``) policy.

    The in-app agreement page renders the raw body and has no meta block of its
    own, so surface the same operator/contact channels as the public page to
    keep the two views consistent.
    """
    operator_name = public_operator_name()
    contact_html, _ = public_contact_text()
    return f"<p>运营方：{operator_name} · 联系：{contact_html}</p>\n{body}"


def privacy_policy_html(configured_html: str | None = None) -> str:
    """Render the public privacy policy page.

    ``configured_html`` comes from sys_configuration.APP_STORE_PRIVACY (admin
    controlled, same trust boundary as the admin console). When empty, the
    built-in App/small-program policy is used. The configured value must be
    the policy body only: this function already renders the page ``<h1>``,
    operator/contact meta and the fixed English summary, so including a title
    or a second English section in the configured value produces duplicates.
    """
    operator_name = public_operator_name()
    contact_html, contact_text = public_contact_text()
    policy_body = str(configured_html or "").strip() or DEFAULT_APP_PRIVACY_POLICY
    body = f"""
<h1>QKeer 智能指环隐私政策</h1>
<p class="meta">运营方：{operator_name} · 联系：{contact_html}</p>
{policy_body}

<section lang="en">
  <h2>Privacy Policy (English summary)</h2>
  <p>This policy covers the QKeer Smart Ring app (package com.qkeer.smartring) and the WeChat mini program. We process your phone number (or WeChat authorization on the mini program), ring device identifiers, Bluetooth scan and connection records, health data measured by the ring (heart rate, SpO2, temperature, sleep, activity), and diagnostic logs. We use this data only to sign you in, connect your ring, sync and display your data, provide support and keep the service secure. Health data is never used for advertising and the app contains no third-party ads. Data is transmitted over HTTPS and protected with access controls. Contact us via {contact_text} to access, correct or delete your data; see <a href="/app/account-deletion">Account and data deletion</a> for the deletion process.</p>
</section>
"""
    return _legal_page_shell("QKeer 智能指环 · 隐私政策", body)


def account_deletion_html() -> str:
    operator_name = public_operator_name()
    contact_html, contact_text = public_contact_text()
    body = f"""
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
<p>注销会停用账号并禁止后续登录。个人资料、设备绑定关系与健康数据（心率、血氧、体温、睡眠、活动等）将按 <a href="/app/privacy-policy">隐私政策</a> 及适用法律法规的要求保留或处理；如需一并删除上述数据，请在申请中明确提出，我们会在核实身份后按适用法律处理。</p>

<h2>四、联系我们</h2>
<p>{operator_name} · {contact_html}</p>

<section lang="en">
  <h2>Delete your QKeer account and data</h2>
  <p>To delete your account, open the QKeer app, go to “Me” → “Profile” and tap “Delete account” at the bottom of the page, then confirm. The account is deactivated immediately and can no longer sign in.</p>
  <p>If you cannot sign in, contact us via {contact_text} and include your registered phone number and the data you want deleted. We verify requests and respond within {ACCOUNT_DELETION_RESPONSE_WORKDAYS} business days. Profile information, device bindings and health data are retained or processed as described in our <a href="/app/privacy-policy">Privacy Policy</a> and applicable law unless you request their deletion in the same application.</p>
</section>
"""
    return _legal_page_shell("QKeer 智能指环 · 账号与数据删除", body)
