# 确认小睡列表与睡眠总结修复

## 部署

后端 E:/qkeer/code/wechat_ble/admin_fastapi：app/api/app.py、app/api/sleep_insight.py，更新后重启。沿用既有确认表，无新增表。

小程序 E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk：src/homeDetail/sleepPage/components/eventSummary.vue、src/homeDetail/sleepPage/sleepPage.vue，已重新编译，需发布客户端才生效。

## 行为

- 旧 napList 接口合并该账号该醒来日期的已确认小睡，使用实际识别区间，sleepTime 返回整数分钟；待确认、拒绝和长睡眠不混入列表。
- 保留手动小睡。与确认小睡起止时间完全相同的手动记录只显示一次。
- 确认来源记录使用 confirmed:episodeId 标识；旧删除接口接受该标识，按当前账号撤销确认，不删除分期或原始采样。手动记录删除仍走原逻辑。
- 周平均显示分钟四舍五入为整数；保留评分原始精度。总结新增真实近7天起止日期字段，前端改为所选日期及前6天，避免未来日期标题。
- 小睡增删刷新当前所选日期；确认小睡原有整页刷新继续包含 napList。

验证：44项后端回归通过，覆盖确认后列表、账号隔离、撤销不删原始记录、周平均与日期；小程序编译、产物依赖及睡眠回顾检查通过。未生产部署或真机验收。
