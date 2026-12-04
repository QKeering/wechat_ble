# 天岁数据同步兼容修复

目标：正式后端 E:/qkeer/code/wechat_ble/admin_fastapi。未操作生产、未连接生产MySQL、未修改CRM或凭据。线上已有daily记录表明链路并非全部失败；不能仅凭HTTP503判断是同一根因。

## 部署文件
- app/services/partner_health_sync.py
- app/services/partner_customer_access.py
- app/api/partner_identity.py
- scripts/diagnose_tiansui_ring_schema.py（可选，只读诊断）

前次partner_identity.py及initialize_partner_identity.py仍需保留已部署版本。若已创建前次表，本次不新增表/迁移，不要求再创建时间字段；重启Python服务生效。不需要替换配置或凭据。

## 已修复及边界
1. sleep没有上传/更新时间时，允许按真实start_time进行窗口分页。updated_at、uploaded_at、sync_watermark为空，incremental_mode=unavailable_full_record_time_rescan_required。CRM必须按窗口全量重扫；携带updated_since返回400 SOURCE_INCREMENTAL_UNAVAILABLE，不能伪造更新水位。记录时间也缺失的表仍not_integrated。
2. 兼容MySQL零日期：同步表达式忽略0000-00-00 00:00:00，回退到真实已有时间列；全无有效时间的行不会伪造时间。非法已取出时间记录排除并记录source_timestamp_invalid。
3. 响应递归规范化Decimal、日期/时间、bytes等驱动值，非有限数值为null。bytes以hex输出，不猜编码或意义。序列化预检纳入异常处理，避免JSONResponse在审计后才报未捕获异常。
4. 错误日志包含request_id、dataset、stage、error_type、db_errno，分source_page、response_serialization、audit等阶段。不记录SQL、SQL参数、异常正文、客户ID、凭据或健康内容。生产503根因仍需依据新日志确认，未声称本地复现了线上故障。
5. 已匹配link保留；旧ts_若存在成功核验审计且能唯一解析到原客户映射，可直接同步，不必重新verify。不把失败核验候选升级为成功。缺link也缺成功核验记录时才重新verify一次，原有效映射优先复用，不能换客户或创建假授权。
6. user_id隔离、专用鉴权、无数据不填充、缺源表状态、模拟数据排除和分页上限仍保留。PPG空数组不等同接口故障。

## 部署后验证
在后端目录由运维执行 python scripts/diagnose_tiansui_ring_schema.py。仅输出表字段及类型，不读取客户行，不初始化任何表。可将输出用于核对真实MySQL结构。

对CRM同一客户重新执行曾失败的时间窗口。若仍503，按响应request_id在Python应用日志搜索cooperation health read unavailable，提供该条分类日志（无需凭据或健康数据）。db_errno=1054检查缺列，1064检查SQL语法，1146检查缺表，1205/1213检查锁，2006/2013检查连接；这些只是分类，不代表已确认的生产原因。audit阶段失败需检查审计表及写入权限，仍不放行未审计数据。

当前验证仅隔离SQLite数据库与Python驱动类型测试；没有MySQL服务集成测试，不能将它视为生产MySQL验收。47项通过：identity19、health24、legacy OpenAPI4；新增覆盖零日期回退分页、无睡眠同步时间分页及禁止假增量、驱动类型JSON兼容、脱敏错误分类、旧ts_兼容与失败核验拒绝。
