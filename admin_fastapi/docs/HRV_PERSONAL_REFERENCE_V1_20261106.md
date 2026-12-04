# HRV个人参考 V1 实施说明（2026-11-06）

规则版本：`hrv-personal-reference-v1`。28个自然日参考窗口不含所选本晚；至少14晚同口径有效记录，最近7天至少3晚；每晚至少60分钟有效HRV且覆盖主睡眠至少50%；参考中位数，常见范围为线性插值P25/P75；最近7天含本晚至少4晚才显示趋势中位数。不同设备实例、型号、RMSSD/SDNN、算法、来源或汇总方式不混合。不生成医学/恢复分类，不修改睡眠评分。

5分钟窗口接入：明确属于主睡眠、有效间期比例>=90%、修正比例<=5%、质量确认；排除离腕/运动伪差/插值，去重并排除重叠后汇总中位数。不因为HRV高低而剔除。

## 后端部署文件
- app/services/hrv_personal_reference.py（新增，纯规则及窗口适配器）
- app/api/hrv_reference.py（新增，读取接口、夜间证据存储）
- app/main.py（注册接口，必须与新增模块同时上传）

GET /app/hrv-personal-reference?date=YYYY-MM-DD，沿用账号鉴权，只读当前账号。首次访问创建 app_hrv_verified_night 表，需要建表权限；不修改旧 health_raw 或睡眠评分。未来日期拒绝。

返回状态 ready / building / quality_unconfirmed；包括日期、窗口、有效晚数、近期晚数、当前值、中位数、P25/P75、差异百分比、7天趋势、设备/算法身份及历史来源版本。

## 质量数据接入限制（必须保留）
现有 health_raw.hrv / daily summary 只有HRV数值，没有完整算法和每晚质量覆盖凭据，不回填为合格记录。当前不会仅凭 device_or_rr 或 proxyQuality=100 将历史升级为已确认质量。

可信后端采集适配器可调用 save_verified_night(db, owner, record)。没有对小程序开放“自行声明质量已确认”的写入API。from_windows(metadata, windows)提供可信窗口聚合，接入方必须给出真实设备实例、型号、指标、算法、来源、主睡眠时段与质量结果。当前采集协议未提供这些字段，尚未连接实际生产质量源；因此当前历史数据可能显示0/14和质量未确认。这是限制，不是参考已建立的证明。

## 前端
小程序：src/appearance/HrvPersonalReference.vue；HRV详情 V2HrvContext.vue 与参考不足页 V2PersonalReference.vue 接入。日期/账号切换与卸载使旧请求失效。
小轻V3：src/HrvPersonalReference.tsx；MetricDefinitions.tsx 当前有效资料的HRV日期接入；只读查看不扩大AI资料范围。

## 验证
11项后端本地测试通过，涵盖边界、同口径隔离、质量、时序、账号与数据库修订。V3构建及28文件运行时保护通过；小程序构建与产物检查通过。未部署、未上传、未生产数据回填；真实质量源接入及真机视觉验收未完成。
