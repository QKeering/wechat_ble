# App 商店审核专用登录与账号删除页（2026-12-08）

用于 Google Play / App Store 上架审核的两个缺口：审核员无法用中国大陆手机号
收短信验证码登录，以及 Play 要求的公开「账号删除」网页入口。

## 1. 审核专用登录（固定验证码）

`app_auth.login_by_phone` 在短信验证码校验前增加了一个白名单分支：当手机号与
验证码同时匹配配置时，跳过 Redis 中的短信验证码。默认关闭（fail closed）。

生产 `.env` 需同时配置三项并重启后端：

```dotenv
APP_REVIEW_LOGIN_ENABLED=true
APP_REVIEW_LOGIN_PHONE=审核用手机号      # 必须是 App 能通过格式校验的大陆手机号
APP_REVIEW_LOGIN_CODE=固定验证码         # 请使用独立、不与其他系统复用的值
```

行为说明：

- 只对上述手机号生效，其他手机号仍走真实短信验证码。
- 使用审核码登录不会消费该手机号已下发的真实验证码；审核员不需要点「获取验证码」，
  直接输入固定码即可登录。
- 固定验证码不写日志；只记录一条 `app review login used` 审计日志。
- 审核手机号每 15 分钟最多 **20 次登录尝试**（成功/失败都计数，Redis 原子
  INCR；只影响该审核手机号），超出后在该窗口内返回「尝试次数过多」；
  任意方式登录成功都会清零。用于防止固定 6 位码被并发暴力枚举。
- 任一配置为空或 `ENABLED=false` 时该分支不可用。
- 审核账号是普通 `app_user`，首次登录不存在时按正常流程创建。

配置约束（App 前端会先校验，配错会导致审核员无法登录）：

- `APP_REVIEW_LOGIN_PHONE` 必须是 `1[3-9]` 开头的 11 位大陆手机号；
- `APP_REVIEW_LOGIN_CODE` 必须是 6 位数字（登录页要求 `/^\d{6}$/`）；
- **必须使用专门号码**，不要复用真实用户手机号，否则固定码会泄露该用户数据；
- 审核结束后建议设置 `APP_REVIEW_LOGIN_ENABLED=false` 并更换固定码。

审核期间不要让审核账号在 App 内执行「注销账号」：注销会把 `app_user.status` 置为 2，
固定码之后仍会返回「账号已注销」。如果已被注销，用专门号码或重置状态：

```sql
UPDATE app_user SET status=0, update_time=NOW()
WHERE phone='审核手机号' AND del_flag=0;
```

Play Console「App access」需要填写：手机号、固定验证码、登录步骤（手机号登录 →
直接输入固定验证码，无需点击「获取验证码」→ 勾选用户协议），并说明戒指设备需要
真机，审核可观看演示视频或跳过绑定体验其余功能。

## 2. 账号删除网页 URL

公开页面：`GET /app/account-deletion`（无需登录），部署后为
`https://sh.qkeering.com/app/account-deletion`。

页面内容：App 内注销路径（我的 → 个人信息 → 注销账号）、无法登录时的申请方式、
15 个工作日的处理时限、删除范围（如实说明注销后个人资料/设备绑定/健康数据按
隐私政策与法律保留，可申请删除）、中英文说明。

`GET /app/privacy-policy`（无需登录，部署后
`https://sh.qkeering.com/app/privacy-policy`）是 Play 必填的隐私政策公开 URL。
内容优先读取 `sys_configuration` 的 `APP_STORE_PRIVACY`（运营可在管理后台维护），
未配置时使用内置的 App/小程序通用政策；配置表异常时回退内置政策，保证审核 URL
始终可读。运营方名称与联系邮箱同下方配置。**注意**：`APP_STORE_PRIVACY` 只填
正文，公开页会自行渲染 `<h1>` 标题、运营方/联系信息和英文摘要；把标题或英文
段落一起粘进去会导致页面重复。两个 HTML 页面同时注册了带/不带尾斜杠的路径，
缺省的重定向不会被 `/app/{path:path}` 兜底路由拦截。

App 端登录页的《隐私政策》通过 `GET /app/login/privacyPolicy?scope=app` 读取
同一个 `APP_STORE_PRIVACY`，与 Play 上的公开页保持一致；响应里会在正文前加上
运营方与联系方式（与公开页同源），小程序端不带 `scope` 参数，继续读
`APP_SYSTEM_PRIVACY`，互不影响。这两个键都可独立维护。

《用户协议》同理：App 端带 `scope=app` 读取 `APP_STORE_USER_AGREEMENT`（默认文案
已改为“App 及微信小程序”通用表述），小程序端继续读 `APP_SYSTEM_USER`。

运营方信息通过环境变量配置（未配置邮箱时公开页回退到「应用商店页面公示的
开发者联系方式」；提交审核前必须配置真实邮箱）：

```dotenv
APP_PUBLIC_OPERATOR_NAME=运营方法定名称
APP_PUBLIC_CONTACT_EMAIL=privacy@example.com
```

路由与渲染分离：页面模板在 `app/services/public_pages.py`，可单独单元测试。

## 3. 验证

```bash
cd admin_fastapi
PYTHONPATH=. python -m unittest discover -s tests -p "test_app_review_login.py"
PYTHONPATH=. python -m unittest discover -s tests -p "test_account_deletion_page.py"
PYTHONPATH=. python -m unittest discover -s tests -p "test_privacy_policy_page.py"
# 路由冒烟
curl -i https://sh.qkeering.com/app/account-deletion
curl -i https://sh.qkeering.com/app/privacy-policy
```
