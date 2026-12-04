# 天岁戒指同步范围

项目 E:/qkeer/code/wechat_ble/admin_fastapi。已实现未部署。

路由保持 GET /openapi/v1/tiansui/users/{已验证external_id}/ring-data。
既有Bearer合作凭证、已验证身份关联、时间窗、游标和限流不变。

只请求两类：
- dataset=daily：每日total_steps；sleep_total_time、sleep_awake_time、sleep_awake_count、sleep_deep_time、sleep_light_time、sleep_rem_time、sleep_start_time、sleep_end_time、sleep_efficiency、sleep_score。
- dataset=samples：heart_rate、temperature、spo2、hrv，按record_time保留测量记录；不含步数、压力、睡眠状态、RR数组、原始帧或PPG。

字段仍受已有授权字段交集限制，缺失值保留原接口缺失标记，不重新计算或补造。daily时间窗使用北京时间00:00，结束时间不包含；samples允许带时区时间，继续按next_cursor分页。429遵守Retry-After，不反复从首页重跑。

dataset=sleep、raw_frames、ppg均返回HTTP403/status=dataset_not_allowed。睡眠汇总统一从daily读取，不再调用sleep分段。

部署 app/services/partner_health_sync.py 与 app/services/partner_customer_access.py 并重启。无需数据库迁移，不删除既有数据。天岁已缓存的原始帧等历史数据本次未处理，停止新传输不等于删除已有缓存。

7项测试通过：旧宽授权不能越界返回字段、daily计步/睡眠范围、三类禁止接口，以及RingFM既有4项测试。旧版全数据导出测试预期已不适用于新契约。

## 2026-11-30 补充已有每日指标

daily白名单增加 total_distance(km)、total_calorie(kcal)、active_time(minutes)、stress_avg(source_scale_unconfirmed)、health_score(algorithm_score)。直接读health_daily_summary已有值，不新计算、不从步数补造、不补0；源值0保留，缺失null并标记missing。保持客户授权字段交集，显式旧授权未包含时不会自动越权扩展，已验证客户同步政策读取新的白名单。

新增字段的values条目附source与semantics。压力已有计算可能使用HRV估计，无法证明历史行来源时明确provenance unconfirmed；健康评分是平台已有综合分，算法版本无法证明时标记unconfirmed，不等同RingFM、诊断或患病概率。不能把这些值当作直接传感器测量。

无需新请求参数，继续dataset=daily。天岁侧需保留新增五字段和单位/质量说明。此补充只更新app/services/partner_health_sync.py，重启服务，无新表、无历史数据清理。合成测试覆盖数值、缺失、有效0和单位；未连接生产库验证每个客户实际字段可用性。
