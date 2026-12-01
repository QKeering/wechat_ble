# L19活动原始值范围修复

## 已确认与边界

导出的276帧与340条health_raw对照，274个时间点匹配，139个原始活动字节大于4且库值为0。SDK在记录偏移16读取活动字节、偏移17读取睡眠状态。入库和查询将活动限制在0—4，是错误过滤的来源。276帧在隔离内存库回放可恢复139条，步数及睡眠未变，重复运行修复计划为空。

0—255是字节存储范围，不是确认过的四档强度标尺。现有资料没有可靠分级阈值，禁止将所有大于3的值强判为高强度。本次保留设备原始活动值，L19图显示每30分钟原始值均值，暂不显示不可信的强度分级饼图。没有原始帧且仍只有旧错误零值的记录不能凭空恢复。

## 部署范围

后端 E:/qkeer/code/wechat_ble/admin_fastapi：
- app/api/app.py：接收及查询范围0—255；原始值模式不做等级压缩。
- app/services/activity_signal.py（新增）：限定账号、日期、设备，从历史原始帧读取原值。重复值合并，冲突值排除；允许与现有L19解析器一致的短尾扩展。
- scripts/repair_activity_signal.py（新增）：历史修复预览与显式写入。

小程序 E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk：
- src/homeDetail/exercise/activityTrend.ts
- src/homeDetail/exercise/components/ActivityIntensityCard.vue

先更新后端并重启，再发布新小程序。原始帧存在时，活动接口无需回填即可恢复正确展示。旧小程序不理解原始值模式，必须同步更新客户端才能正确使用新图的尺度。

## 服务器运行历史修复

在已加载业务库配置的后端Python环境中，先预览：

```bash
python scripts/repair_activity_signal.py --user-id 6 --date 2026-11-23 --device-mac 82:C5:8D:B2:69:6E --output logs/activity-preview-6-20261123.json
```

检查计划中的旧值和原始帧新值后，执行：

```bash
python scripts/repair_activity_signal.py --user-id 6 --date 2026-11-23 --device-mac 82:C5:8D:B2:69:6E --output logs/activity-applied-6-20261123.json --apply
```

输出文件不得覆盖。仅恢复同用户、完整MAC、完全相同时间、唯一库记录、旧值0且原始值大于4的数据。不插入缺失采样，不改非零值、步数、睡眠或其他健康字段。写入带旧值条件，遇并发变化整批回滚。应用前会保存逐条修复证据。不会批量重算健康评分等派生字段。

## 验证

28项后端相关测试、前端原始值及趋势回归、小程序编译与产物引用校验通过。未连接生产库执行写入，未部署或真机验收。生产修复数量以现场预览为准，不能保证仍为139。
