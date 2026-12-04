# 九项多指标接口测试说明（2026-11-01）

目标：微信小程序 + admin_fastapi 后端；不包含封包 App、小轻 1.0/2.0。

## 服务端更新文件（相对 admin_fastapi）
- app/main.py
- app/api/metabolic.py
- app/services/app_auth.py
- app/services/profile_schema.py（新增）
- app/services/metabolic_reference.py（新增）
- app/services/metabolic_business.py
- app/services/metabolic_client.py

依赖现有 metabolic_gateway.py、core/config.py 及已配置的 RingFM Basic；本次不提供或修改凭证。
启动会给 app_user 补 waist、profile_measured_at 两个可空字段，并沿用现有代谢表初始化新增快照表。必须具备建表/补字段权限。不要仅上传单个路由文件。

## 测试步骤
1. 更新上述后端文件并重启，确认服务启动成功。
2. 微信开发者工具导入小程序 dist/build/mp-weixin。
3. 我的 → 基础资料：检查生日、性别、身高、体重、腰围；填写这些身体数值的实际测量时间。腰围可不填；前端不补默认值，上游返回默认假设时明确显示非本人实测。
4. 身体 → 代谢观察 → 开始测量 → 采集页点击开始测量。采集页展示五项用途及协议版本，不弹二次同意框。
5. 稳定佩戴 L19，采集真实 25Hz、30–120秒数据。未知硬件参数保持未知，绝不补波长或重采样。
6. 返回九项结果；血脂、空腹血糖、尿酸显示人群参考，血压/血管年龄显示 PPG 研究估计。单项无法估算显示状态和原因，不显示0。
7. 网络超时继续本次请求：资料、授权时间及PPG保持同一份；切换账号后不可读取前账号快照。
8. 撤回后报告不可读，服务端清除新增资料快照。

已有有效代谢授权会复用，不为了新增用途撤回重建。测量资料若早于原授权 history_from，接口明确提示重新测量；不能伪造时间绕过。新用户以真实身体测量时间作为首次授权历史起点。

## 验证范围
后端原有测试模块52次执行通过；新增模块40次执行通过（包含继承的回归用例，不等于40个新增独立用例）。验证了九项规范化、超时原样重试、跨账号隔离、撤回清理、缺字段拒绝。
前端类型检查通过；九项卡片、null不转0、撤回不显示数值检查通过。
生产构建及最终体积检查见本次执行输出。
尚未执行真实戒指到上游的线上完整测量，不能把本地Mock验证当作线上成功。


## 2026-11-01 PPG数字孪生交接适配
- 真实血管年龄要求 value 0–120 有限数字、status=real_estimate_unvalidated、release_status=experimental_real_output、value_kind=unvalidated_ppg_related_age_estimate、real_output_enabled=true；缺任何条件不显示数字，不读取 research_value 补值。
- 腰围未填省略 waist_cm；不在本地写入98.2。展示上游 input_assumptions 中的人群参考默认说明。
- 保存并展示 status_label、reason_codes、display_warning。
- 完整历史按 assessment_at 选最新，最新无值不回退旧成功值。
- 本轮后端61次测试执行通过（含继承回归），前端类型检查及生产构建通过。
- 如上轮7文件已发布，本轮后端仅更新 app/services/metabolic_reference.py、app/services/metabolic_client.py；小程序使用重新编译产物。
- 未验证真实戒指至上游在线计算及平台后台显示，需发布后以 assessment_id 核对。平台数字孪生页面属于上游平台，本工作区未改其页面。
