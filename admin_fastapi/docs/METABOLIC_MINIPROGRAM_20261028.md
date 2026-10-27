# 小程序代谢业务接口接入 — 2026-10-28

产品/目录：后端 E:/qkeer/code/wechat_ble/admin_fastapi；小程序 E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk。
依据：E:/qkeer/PM/代谢能力接入_20261027/小程序代谢观察接入PRD_V1.0_20261027.md。

## 路由与鉴权

所有业务路由前缀 /app/health/metabolic，复用 app_user 与现有业务 Token。

| 方法/路径 | 行为 |
| --- | --- |
| GET capabilities | 账号开放权限、真实/模拟空间、授权文本与状态、allowedActions、模型发布状态 |
| PUT consent | 本人确认档案及用途；服务端生成真实 accepted_at 和同意引用；持久化后调用上游 |
| POST consent/resume | confirmed=true，使用原档案/原同意时间恢复待确认授权，不生成新同意 |
| GET preparation | 查询上游已收录输入；不以存在记录证明窗口质量齐全 |
| GET overview | 遍历 next_offset 定位真正末条；有时间/页数预算，未完成明确失败，不返回第一页冒充最新 |
| POST assessments | 只接收 operationKey；账号、空间由后端决定；冻结请求后同步调用上游 |
| GET requests/{requestId} | 本账号、当前授权代际的持久化请求状态；不触发新计算 |
| GET history?cursor=0&limit=20 | 从早到晚分页，返回 nextCursor、sortOrder；不伪造日期筛选 |
| GET assessments/{id} | 对指定不可变快照再次验证归属和空间 |
| GET assessments/{id}/pdf | 对指定快照鉴权、校验 PDF 类型/签名/EOF、no-store；不重算 |
| POST consent/revoke | confirmed=true，先落库撤回屏障，再调用上游；超时仍阻断读取和计算 |

兼容 /app/h5/xiaoqing/metabolic/{capabilities,overview} 与 /h5/xiaoqing/metabolic/...，在 main.py 中先于旧 H5 路由注册，避免旧入口绕过授权或把未知404吞成无报告。

### 授权请求

客户端只提交 profile（dob、timezone、sex，选填 heightCm/weightKg/menopauseStage）、historyFrom（带时区时间）、textVersion=metabolic-1.0、agreed=true、profileConfirmed=true。额外身份/空间/用途字段拒绝。18—110岁为参数范围，不是模型验证范围。未知选填值省略；不默认授权 model_training。

活跃档案变更返回409，不自动撤回重建。原授权超时可 POST consent/resume。重新授权创建新代际；旧操作状态不能跨代际读取。

### 持久化与撤回

新增 app_metabolic_consent、app_metabolic_request 两表，initialize_schema 在启动与服务入口检查创建。现有表不迁移。生产需有新表创建权限。

请求 body 在网络调用前冻结并提交。数据库用户行锁串行化同一授权的操作；SQLite用写锁补充 FOR UPDATE。原键原内容重试，最多5次，不确定结果为 unknown，确定校验失败为 action_required。服务重启后恢复原键；不会因读取状态新建评估。MySQL跨进程锁尚未在生产环境实测。

撤回先置 revoking，阻断新健康读取/上传/计算；上游确认后清除本地请求的健康原文、档案缓存和结果，只留必要同意时间/版本/用途与请求审计摘要。撤回失败/超时保持屏障，用户可明确重试。无法召回用户另存的文件。

## 服务端配置（未修改线上环境）

- METABOLIC_ENABLED_USER_IDS：默认空，逗号分隔获准业务账号；仅显式配置 * 才全量开放。
- METABOLIC_SYNTHETIC_USER_IDS：独立模拟账号白名单，还必须在 enabled 名单；客户端不能选择空间。
- METABOLIC_BASE_URL：研究服务根地址，默认 https://www.qkeering.com/research。
- METABOLIC_BASIC_USERNAME / METABOLIC_BASIC_PASSWORD / METABOLIC_USER_HASH_SECRET：服务端配置，整组使用，不混合不同账号。未单独设置时兼容既有 BIOAGE_* 凭据字段；新独立部署应完整配置 METABOLIC_*。
- METABOLIC_TIMEOUT_SECONDS：默认60；小程序请求/下载预算90秒。客户端离页不等于请求撤销。
- METABOLIC_REAL_PDF_ENABLED：默认false。真实PDF需内容审查后另行打开；内部模拟可验证PDF链路。此开关不启用真实模型数值。

真实数字估算保持关闭；即便 consumer_release=true，也不自动放行新的真实状态。当前仅获准 synthetic + simulated 可显示数字。

## 数据来源边界

submit_verified_batch 是内部服务函数，不对小程序开放 observations 上传。冻结批次并核对每一条回执；accepted/duplicate/rejected 分开计数，HTTP200内拒绝不会成为全部成功。raw_ppg 分支禁止。

尚未接入能证明完整窗口、RMSSD、佩戴覆盖、质量、时钟漂移及化验来源的实际数据源。当前 preparation.sourceSyncState=not_connected；无上游收录时提示 awaiting_verified_sources。有收录仍为 quality_pending，逐项由模型返回不足原因，不声称已经满足全部条件。不能直接把日均值、SDNN、缺失温度或未经核验化验资料填造后上传。新增源适配需完成字段可得性核查，并遵守原ID不可覆盖和更正记录规则。

这意味着业务接口已实现，不等于真实模型或真实数据全链路已开放。

## 验证与部署状态

- tests.test_metabolic_business + tests.test_metabolic_client：18项通过，含认证HTTP完整流程、原键/跨会话恢复、跨账号/空间、撤回屏障与清理、分页、PDF、内部错误脱敏、兼容路由及禁跟随重定向。
- 测试使用隔离SQLite及上游替身，无真实健康资料或上游写入。
- 小程序：状态/会话与操作/PDF回归通过；四页8种离线状态检查无运行时异常和横向溢出；类型检查和编译通过。
- 尚未部署后端、未配置线上灰度名单、未调用真实上游授权/计算/撤回、未做微信真机PDF/预览上传验收、未更新体验版。
- 正式部署前应确认持久化数据库与凭据、授权文本和获准账号，先用独立模拟账号验证链路，再接入已核验来源；真实数字模型仍需独立发布审批。

纯净副本验证补充：显式增加 tzdata==2026.5，供无系统 IANA 数据库的 Windows 环境使用；安装 requirements 后验证时区。参考：https://pypi.org/project/tzdata/ 。
纯净提交副本验证：仅使用 HEAD 加本次暂存改动，18项测试通过，主模块导入与代谢路由注册通过。原有 ai_lab 初始化在 SQLite 下使用 MySQL DDL，会打印既有警告；本次未修改该无关模块，不能据此声称全应用已在 SQLite 正式启动。
