> 最新调整：唯一匹配有效账号即返回matched并建立稳定身份关联，不要求先配置客户准入。新增partner_identity_link持久化ts_，沿用已有标识；这不生成consent，也不授予健康scope。准入撤回仍阻断健康读取，但不把已存在的账号一致性说成未匹配。
>
> 本次更新文件：app/services/partner_identity.py、app/services/partner_customer_access.py；运行python scripts/initialize_partner_identity.py创建缺失关联表，然后重启Python项目。身份19项、健康17项、旧OpenAPI 4项回归通过，未部署。以下旧“准入缺失阻止身份绑定”说明已被本段覆盖。

# 天岁账号记录一致性核验更新（2026-11-08）

本文件覆盖旧交付文档中“手机号必须有SMS/微信proof”“未准入可回落旧identity grant”“CLI可传phone_verification”的规则。用户确认：两端已有信息一致即可进入服务端合作范围核验，本次验证标识仅表示记录一致性，不是实名、短信、设备物理在场验证或客户同意。

## 变更
- /openapi/v1/tiansui/verify-user 不再查询/依赖partner_identity_phone_proof，不读手机号证明密钥来匹配手机号，不写入proof或consent。
- 手机号按当前app_user.phone精确匹配唯一有效账号（status=0、del_flag=0）；多个有效同号ambiguous，没有有效用户not_found。现有格式规范化保持，不猜手机号，不改用户表。
- 设备仍按完整标识、当前有效绑定和有效账号核对，解绑/停用/多个绑定继续拒绝；双输入必须同一用户。
- 成功仍需partner_customer_access中的天岁identity:verify准入有效。未配置返回authorization_required + customer_cooperation_access_not_configured，无user_id。到期/撤回返回customer_cooperation_access_inactive_or_revoked。旧identity grant不再绕过准入，但其ts_映射在管理员开通客户时仍被复用。
- 身份一致性不授予健康权限；健康接口仍每次验证健康scope、字段、期限、来源与设备历史归属。没有修改真实手机号、设备绑定或健康记录。

## 一致性记录
新表partner_identity_consistency_record：verification_id、request_id、partner、match_method、verification_kind、result、http_status、成功时external_id、UTC created_at。不保存手机号、设备输入、密钥或候选个人信息。失败不保存候选外部标识；参数/凭据未进入匹配时method=not_evaluated。重复request_id仍生成不同cv_，表示每次实时核对，不重放旧匹配结论。审计无法写入则503，不返回matched或假验证标识。

业务响应示例：
```json
{
 "status":"matched", "authorized":true, "user_id":"ts_合作范围稳定标识",
 "request_id":"crm_request_1234", "match_method":"phone_and_device",
 "access_basis":"server_managed_cooperation", "health_scopes":["health:samples"],
 "verification_id":"cv_本次一致性记录标识", "verification_kind":"record_consistency",
 "verification_at":"2026-11-08T00:00:00+00:00"
}
```
match_method=phone / device / phone_and_device。authorized表示后端合作准入有效，不表示人身实名已验证或客户同意已生成。CRM原matched+authorized+user_id条件兼容；建议保存新增cv_、kind、method、time作本次核验追溯，不能命名为短信实名证明。

## 最简可信管理员配置
无需客户端确认页、无需补phone proof，不更换现有天岁服务凭据或手机号证明秘密。仅由轻刻可信管理员核对具体测试客户与实际合作依据，再准备私有JSON文件。以下占位模板中的owner=0会被拒绝，须换成管理员核对的获准测试账号内部ID；业务员不填写它，CRM只保存ts_。
```json
{
 "owner":0,
 "scopes":["identity:verify","health:samples"],
 "purpose":"已确认的天岁客户戒指记录服务用途",
 "basis_type":"cooperation_contract",
 "basis_ref":"替换为实际合作访问依据引用",
 "effective_at":"2026-11-08T00:00:00+08:00",
 "expires_at":"2026-11-15T00:00:00+08:00",
 "fields":{"samples":["heart_rate","spo2","hrv","temperature","step_count"]},
 "device_periods":[]
}
```
该最简模板可使已准入客户完成手机号一致性匹配；samples原始取数还需管理员按真实历史绑定记录补充device_periods，否则会明确source_rows_withheld/capture_time_device_attribution_unavailable，不猜整段历史归属。要同步其他层，按TIANSUI_RING_DATA_SYNC_20261108.md添加对应scope与字段白名单。不要把空period补成任意历史区间。

执行：
```bash
python scripts/initialize_partner_identity.py
python scripts/manage_tiansui_customer_access.py --config-file /受保护目录/已核对客户.json
```
CLI不再接受phone_verification键，不调用手机号证明或用户consent写入。撤销方法与此前一致：
```bash
python scripts/manage_tiansui_customer_access.py --revoke-external-id ts_客户既有标识 --reason-reference 实际撤回依据引用
```

## 更新文件与宝塔步骤（本次未执行）
修改：app/services/partner_identity.py、app/api/partner_identity.py、scripts/manage_tiansui_customer_access.py；回归测试更新tests/test_partner_identity.py，新说明为本文件。现有partner_customer_access.py和partner_health_sync.py等上一版依赖仍须存在。本次不要求修改main/config或环境密钥。
1. 备份本次三个代码文件，保留上一版合作准入/健康模块与数据库。
2. 上传三个代码文件；正式Python环境py_compile；运行initialize_partner_identity.py，仅创建缺失的新一致性记录表，不删除旧proof/grant或客户业务数据。
3. 可信管理员配置一个获准测试客户（如已配则无需重复），重启正确Python项目。
4. 先本机端口再HTTPS测试：无proof但记录唯一且准入有效→matched并含cv_；一致但未准入→authorization_required+customer_cooperation_access_not_configured；冲突/重复/停用/解绑→拒绝；健康scope未配仍403。
5. CRM可原样识别成功，但应保存新核验标识并将未准入文案改为“联系轻刻合作管理员”，不要引导客户端反复授权。本任务没有修改CRM或小程序。
回滚先暂停CRM验证/同步并关闭相关入口，恢复三个备份文件并重启；新一致性表和旧proof记录保留，不自动DROP。旧版本可能重新要求phone proof，回滚后不能把不兼容响应伪装为成功。无需更换线上密钥。

## 本地验证与边界
身份19项、健康同步17项、原固定用户OpenAPI 4项，共40项不同隔离用例通过。新增覆盖无proof/证明密钥未配仍可做记录匹配、双输入、匹配方式/请求号/UTC时间/成功外部标识准确、失败不泄露候选、未准入不回落旧grant、新一致性审计写失败不返回成功。SQLite内存fixture，未访问真实客户、未部署、未线上联调。
