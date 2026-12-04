# PPG统一接收服务核查与实施边界

正式后端 E:/qkeer/code/wechat_ble/admin_fastapi；Mini E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk。
本次为本地静态核查与统一方案，不代表统一服务已实现或上线。

## 已核实
- bioage_client.app_user_key与metabolic_gateway.user_key当前均为登录业务用户ID；禁止客户端指定owner。
- H5生物年龄路径已有原始源h5_ppg_source_capture留存、captureId、初始化和上游截止时间处理。
- metabolic_reference.assess请求通过scope/epoch/snapshot关联授权与登录账号，operationKey+内容hash固定幂等请求；body_json持久化后才调用上游。
- 代谢有PPG时assessment_at=原window_end，因此不是H5此前server assessment早于window_end的同一实现，不能直接认定同病。
- 代谢没有使用H5 captureId/源捕获服务。虽然任务body_json保存完整PPG，但这不是统一可复用的采集实体，不能跨报告当作同一采集查询。
- ReferencePpg保留moving/unknown上游判定，按真实25/50/100Hz校验时长点数；不会因motion直接改成rest。FormulaPpg是另一套模拟合同，不应复制其严格25Hz模型到真实多指标。
- 无PPG的血脂/血糖/尿酸走资料快照，不应强制进入PPG采集/建档。
- 生物年龄上游建档与代谢授权/资料快照是不同协议，不能互相替代，也不能把formula simulation改标real。

## 推荐统一入口
保留原路由作兼容适配器，新增内部ppg_ingest服务，而非先改所有外部URL。
1. prepare：登录身份、具体用途授权、必要资料及对应上游初始化；缓存键含业务身份、环境、授权epoch与版本。
2. receive：只接真实采集。持久化不可变原始双通道/单通道、加速度（存在时）、采样率、设备固件、原时间、QC标记、来源及操作hash；不补点、不改静息。
3. captureId关联用户/用途，跨用户与撤销授权后读取拒绝；同键同内容返回原采集，异内容409。
4. adaptation：模型要求的重采样单独留元数据，不覆盖源；实际server截止时间在初始化完成后生成，轻微未来时间按统一异步策略处理，大偏差明确拒绝。
5. dispatch：分别生物年龄、代谢血压、代谢血管年龄适配器；接口字段和报告合同不混用。
6. receipt：requestId/captureId/assessmentId/state/reasonCodes，外加received/stored/includedInSnapshot/quality/resultAvailable分阶段状态。没有上游快照证据时includedInSnapshot=null，不能自行设true。
7. diagnostics：有限value与单项result_available判可展示；warnings不阻断；失败码保持原义，不自动更改QC或重放真实数据。

## 落地顺序与验收
A. 先提取独立内部capture仓储和时间服务，保留H5兼容wrapper，运行已有身份和时间测试。
B. 代谢接入仓储但保持现有scope/epoch幂等；原body_json仍保留，存储迁移不删旧数据。
C. Mini统一接收回执解析；验证成功带警告、无值、身份未建档、时钟偏差、请求未知/幂等恢复及部分结果。
D. 真实硬件验收窗口采集->源入库->快照->QC->结果；用户授权后才重测，不复发历史私有波形。
部署需另列新模块、建表迁移、路由兼容及回滚开关。当前不能将此文档作为部署文件清单。

本轮没有覆盖修改h5_xiaoqing.py、bioage_client.py或bioage_onboarding.py的并行修复；没有部署、没有真实数据重放。
