> 最新规则：手机号改为现有有效账号记录一致性匹配，不要求SMS/微信proof；客户准入仍必须有效。以 TIANSUI_RECORD_CONSISTENCY_20261108.md 为准，旧proof/客户端授权/旧grant回落说明已被覆盖。

> 更新：服务端管理的合作客户准入与健康同步见 TIANSUI_RING_DATA_SYNC_20261108.md。无需新增客户端重复确认页；以下身份V1说明保留用于兼容与历史说明，不代表新的准入配置仍要求客户端入口。

# 天岁 CRM 合作身份核验接口交付（2026-11-08）

目标：轻刻正式后端 E:/qkeer/code/wechat_ble/admin_fastapi。本次未修改小程序或 E:/qkeer/tiansui-crm；未部署、未调用真实客户或生产数据库。

## 契约

POST https://<轻刻正式API域名>/openapi/v1/tiansui/verify-user
Authorization: Bearer <天岁专用服务凭据>
Content-Type: application/json

请求（request_id 8～64位字母、数字、下划线或短横线）：
```json
{"phone":"13800000001","device_id":"","request_id":"crm_request_1234"}
```
示例号码仅为隔离fixture。phone/device_id至少一项；兼容当前CRM将未填写项传空字符串；两项同时传入必须指向同一用户。禁止额外字段，包括authorized、user_id、partner_id、scope。

手机号：完整中国大陆手机号码，允许+86前缀，按当前账号phone精确匹配，并要求对应账号仍有效且有未过期/未撤回的手机号核验证据。不把历史phone字段、影子手机号、CRM自行宣称已核验当作轻刻核验证据。

设备：完整12位MAC（冒号、短横线或无分隔），或完整序列号（8～64位字母数字/下划线/短横线，可显式sn:前缀），或id:<设备表稳定完整ID>。纯数字不猜是序列号还是数据库ID。L19、蓝牙名、尾号、截断MAC不作唯一依据。序列号大小写严格一致；MAC只做冒号/短横线移除与大小写规范化，不补字节。查询当前device表，必须del_flag=0、有有效user_id；相同标识多个记录、用户存在多个活动绑定均保守返回ambiguous，不按最新记录猜测。解绑、停用、删除、换绑状态每次重新核对，不缓存request_id的旧匹配结果。

HTTP200为平铺业务响应（不使用code/data包装）：
```json
{"status":"matched","authorized":true,"user_id":"ts_<合作范围内稳定随机标识>","request_id":"crm_request_1234"}
```
非成功示例：
```json
{"status":"authorization_required","authorized":false,"request_id":"crm_request_1234"}
```
业务status：matched / not_found / ambiguous / conflict / authorization_required。非matched不含user_id和候选个人信息。HTTP400参数错误；401凭据错误；403用途禁止或浏览器Origin；429限流（Retry-After）；503配置/存储/异常/审计不可用。均Cache-Control:no-store。请求体最多2048字节。

## CRM兼容核对
已只读检查 E:/qkeer/tiansui-crm/qkeer_link.py：当前adapter发送空的未使用字段，已在接口兼容；matched + authorized===true +非空user_id匹配其既有成功条件。无需本次修改CRM。
- QKEER_VERIFY_URL=https://<正式API域名>/openapi/v1/tiansui/verify-user
- QKEER_PARTNER_TOKEN=<天岁专用随机服务凭据原文，仅CRM服务器秘密配置>
- 接口平铺返回与CRM现有契约一致。
- 现有CRM将非2xx统一提示验证失败，暂不细分401/403/429；不影响失败不关联。如需逐项提示，由CRM单独任务调整。
- 当前稳定ID是天岁专属ts_标识，不是app_user.id，也不是既有固定用户健康OpenAPI的user_id，不能拿它直接调用健康接口。

## 安全配置
后端新增环境项，默认空值关闭：
- TIANSUI_IDENTITY_TOKEN_SHA256：天岁专用高熵随机凭据的SHA256小写64位十六进制摘要；原凭据至少32字符，建议密码管理器生成。不是用户token，不得复用旧合作方client_secret。
- TIANSUI_IDENTITY_SCOPE=crm_identity_verification：其他值403；凭据未配503。
- PARTNER_IDENTITY_HASH_SECRET：独立至少32字符秘密，仅用于手机号证明HMAC；不要与服务凭据相同。更换后旧手机号证明需重新核验/受控迁移，不能自动认为仍有效。
后端只存服务凭据摘要；原凭据仅CRM服务器保存，禁止写入前端HTML、Git、工单或聊天。原凭据需在可信环境离线计算摘要，不要作为命令参数暴露到历史。服务凭据轮换：分别安排CRM与后端的短维护窗口，更新两端并重启，旧凭据立即401；撤销：清空摘要并重启，接口503关闭。单天岁租户、单用途，不接受调用者选择机构。HTTPS由反向代理强制，建议入口只允许CRM出口IP；代码拒绝带Origin的浏览器调用，不能把这当作网络隔离替代。
限流：当前直连来源IP每分钟30次、天岁合作方总计每分钟60次，数据库原子计数跨worker共享，读取request.client.host而不信任自报X-Forwarded-For。经反代时可能共享IP配额，部署方须验证真实网络拓扑。错误凭据也消耗IP配额。审计只含安全request_id、天岁常量、业务/HTTP结果和UTC时间，不含手机、设备、候选、密钥或健康数据；审计不可写时不返回matched。

## 新表与真实授权依赖
初始化脚本：python scripts/initialize_partner_identity.py。仅创建：
partner_identity_phone_proof、partner_identity_grant、partner_identity_rate、partner_identity_audit。不改旧账号、设备绑定或健康表。

现有合作OpenAPI固定用户限制不变；现有亲友共享不视为向天岁机构授权。新identity grant只表示向天岁透露稳定身份标识，不授予任何健康数据scope。

当前尚无用户面向天岁的专用机构共享确认入口，也没有历史手机号的完整核验证据字段。接口不会发起短信、自动弹授权、创建授权或自动把旧手机号标为验证过。故部署后已有客户可能全部返回authorization_required，这不是联调通过。

可信后端集成适配器提供：
- record_phone_proof(db, owner, phone, evidence_ref, expires_at)：只能在真实短信/微信手机授权成功并校验归属后调用；evidence_ref必须对应真实可追溯证明。历史字段不可直接回填。当前未改原登录逻辑，尚未自动接入该事件。
- record_identity_grant(db, owner, consent_ref, expires_at)：只能在用户明确确认天岁机构、身份核验用途、有效期后调用。consent_ref必须对应真实同意记录；不得为使测试通过而批量调用。没有公开写入接口。续授权保留已有ts_稳定ID。
- 撤回/停用由可信授权管理将对应grant.revoked_at设为UTC时间；手机号证明撤回同理，接口每次读取立即拒绝。当前用户端入口缺失，需另行实施确认/撤回界面后才能声称用户可自行授权。

## 部署文件和宝塔步骤（本次未执行）
新增：app/api/partner_identity.py、app/services/partner_identity.py、scripts/initialize_partner_identity.py。
修改：app/core/config.py、app/main.py、.env.example（仅配置说明）。测试：tests/test_partner_identity.py。
注意main.py/config.py含其他未部署任务改动，禁止只覆盖整文件而遗漏其已有导入依赖。部署前对线上版本做差异合并，至少添加新路由import、app.include_router以及三个配置字段；或确保当前main.py引用的全部模块同时存在。
1. 备份待更新文件、服务配置、数据库；记录当前版本，不在日志/聊天输出环境变量内容。
2. 先上传新增模块及初始化脚本，合并config/main；在正式Python环境执行初始化脚本，确认仅新增四表。
3. 安全配置摘要、用途和证明哈希密钥；不预造客户证明或授权。
4. 验证新模块可导入/语法通过，再在维护窗口重启后端，检查存活与独立路由。注意现有app.main导入会运行旧初始化逻辑，应在部署维护流程执行，不能将本地导入当成只读生产检查。
5. 使用经批准的非真实客户/测试账号先验证无授权不会泄露标识，随后在真实用户完成确认链路后再联调；本任务没有线上联调结论。
回滚：先关闭新凭据摘要使调用停止；恢复main/config与新增模块前版本并重启。新增四表先保留（可能含审计及撤回凭据），不自动DROP、不删除业务数据；关闭接口不恢复已撤回授权。CRM关联数据回滚由CRM单独受控处理。

## 后续健康同步所需身份（不在本次实现范围）
需要在服务端将(合作方tiansui, ts_外部ID)解析到当前内部用户，并另行验证健康共享scope、字段范围、用途、期限与撤回。身份匹配成功不是健康授权；现有固定用户健康OpenAPI不能直接按此外部ID泛化。不得由CRM传内部user_id、authorized=true或直接读取任意用户健康明细。

## 隔离验收
tests/test_partner_identity.py：16项SQLite内存fixture测试；原tests/test_partner_openapi.py：4项回归通过。覆盖手机号/设备/双输入一致、冲突、重复手机号、多个/失效/解绑/换绑、短标识、无证明/无授权/撤回/过期、无效凭据/范围、限流、审计失败与异常最小返回。全部无真实客户、无生产写入。新模块/config/main/初始化脚本py_compile通过。尚未部署或线上联调。
