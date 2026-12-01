# 匹配客户自动同步

用户确认规则：手机号或设备唯一匹配有效客户后，可同步该客户五类数据，无需逐客户配置健康scope、字段与准入期限。

部署文件：
- app/services/partner_identity.py
- app/services/partner_customer_access.py
- app/services/partner_health_sync.py

运行 python scripts/initialize_partner_identity.py 创建缺失关联表并重启后端。CRM对已关联客户先重新调用verify-user一次（保留原ts_），再发起同步，以建立partner_identity_link。仅刷新旧同步不会补建关联。

匹配返回五类health_scopes；同步按持久化关联定位有效账号，字段取既有五类白名单，查询仍严格按原始记录user_id隔离。不再要求手工填写设备归属时间段；设备来源标记persisted_record_owner_not_historical_binding，明确仅证明记录所属客户，不声称历史物理绑定已验证。原始记录缺MAC、模拟来源及其他既有质量筛选仍保留。无数据不补造，未接入数据源返回原状态。

接口合作凭据、停用账号拦截、未知标识拒绝、审计、分页和范围约束保留。此平台同步规则不创建用户consent记录。旧客户准入撤回不再覆盖已匹配客户同步规则；停用客户仍阻断。

验证：身份19项、健康19项、旧OpenAPI4项，共42项通过；含无客户准入的五类接口、原始user_id跨客户隔离、停用账号阻断及旧scope不阻止已匹配同步。未部署，未读取真实客户数据。
