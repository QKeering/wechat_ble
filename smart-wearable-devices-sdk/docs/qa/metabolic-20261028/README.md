# 小程序代谢观察只读接入验收 — 2026-10-28

目标产品：微信小程序，经典健康页与 V13 身体页。
正式目录：E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk。
依据：E:/qkeer/PM/代谢能力接入_20261027/小程序代谢观察接入PRD_V1.0_20261027.md。

## 实现范围

两种外观共用 MetabolicEntry 和 pagesA/healths/metabolic/index。入口位于测量区域附近，不改变全面测量命令、蓝牙协议或同步流程。六项为组织间液葡萄糖、TC、LDL、HDL、TG、血尿酸；每项区分最近实测及模型估算状态，保留单位、qualifier、采样时间、样本类型及可用质控/方法。

仅调用现有业务只读路由 capabilities 与 overview，使用现有业务 Token。不调用研究域名，不携带 Basic，不由客户端选择 data_kind、用户或租户。

真实模型数字默认关闭。仅服务器同时确认 featureAccess、consentState=granted、dataKind=synthetic、allowedActions 包含 view_synthetic，且目标 status=simulated、displayable=true、有限数字及单位匹配时显示模拟数字。模拟全页标识。未验证/未知状态、重复目标、异常数值不补值，不加疾病概率或正常阈值。

能力读取先于健康数据读取。结果仅存本页面内存；切账号、退出、撤回/受限响应、卸载会清理或屏蔽旧内容，晚到结果不覆盖新会话。

## 尚未满足的后端依赖

本次仅修改小程序。已查阅后端 app/services/metabolic_client.py 与 app/api/h5_xiaoqing.py，未修改或部署后端。

当前本地 capabilities 缺少业务开放和授权字段，因此不能把 consumerRelease 当作用户权限；入口默认隐藏。当前支持的访问字段为 featureAccess=true（兼容 allowed/enabled），consentState=granted；这些新增字段仍需后端锁定契约并实现。仅修改 URL 或本地开关不会启用模拟数值。

后端还需修复 overview 超过100条不能保证最新的问题、补齐来源追溯字段。页面展示接口返回的评估快照，不承诺已验证全历史最新。

授权建档、生成评估、请求恢复、指定历史报告、完整历史、PDF及撤回业务能力尚缺；未虚构接口或加入可点击的无效按钮。本次不是完整PRD全链路完成，也不是六项新增蓝牙检测。无线上账号联调、真实模型验证、微信真机验收或体验版更新。

## 验证

- scripts/verify-metabolic-observation.mjs：通过。覆盖六项目标、原单位/qualifier/QC、状态与数值白名单、模拟权限、重复/无效数值、授权前不读取、切号/晚到响应、撤回/错误/退出及卸载。
- npm run type-check：通过。
- npm run build:mp-weixin、verify-mp-weixin-artifact：通过；最终数值以构建输出为准。原始文件大小不是微信实际上传包大小。
- scripts/preview-metabolic.mjs：使用真实页面和隔离业务接口响应进行离线预览，无健康服务网络调用。
- 390px 宽度下真实未开放、模拟、关闭、待授权及无评估五种页面已截图检查，无运行时异常。real.png/simulated.png 等为明确隔离的虚构验收数据，不能作为真实结果证据。

## 后续：2026-10-28 补齐业务接口后的状态

用户随后确认同步补后端，本节替代上文“仅只读/后端接口尚缺”的当前状态描述，保留前一阶段记录供追溯。

- 小程序已切换 /app/health/metabolic 业务路由，并完成 consent、history、report 三个分包页。实际能力接口决定入口和操作权限。
- 授权主动确认、原授权恢复、资料准备、显式生成观察记录、同操作键恢复、指定报告与PDF、撤回均已接入。操作标识可按账号恢复；健康报告与档案不写客户端持久缓存。
- 新增 scripts/verify-metabolic-actions.mjs，覆盖防重复、同键恢复、切账号、PDF校验/授权失败/文件清理及撤回行为。
- 授权和PDF操作代码留在 pagesA/healths/metabolic 分包；原始主包约2,089,490字节，余量7,662字节，仍非微信实际上传大小。
- 后端18项测试、前端两套逻辑测试、4页8种离线状态及类型检查/编译已通过。截图为隔离虚构数据，部分微信原生控件仍需真机验收。
- 实际源数据适配仍待核验，不自动把现有日均值拼成模型窗口；未部署后端、未配置线上开放账号、未更新体验版，真实模型数字未开放。
- 后端契约与部署说明：E:/qkeer/code/wechat_ble/admin_fastapi/docs/METABOLIC_MINIPROGRAM_20261028.md。
