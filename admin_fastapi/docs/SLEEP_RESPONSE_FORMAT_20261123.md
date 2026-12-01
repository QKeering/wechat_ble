# 正式版睡眠展示字段兼容修复

目标后端：E:/qkeer/code/wechat_ble/admin_fastapi。

部署文件：app/api/sleep_insight.py，上传后重启后端。无需更改数据库或重新计算历史评分。

旧版客户端按 sleepDuration 拆分小时与分钟，后端 fractional minutes 会导致长小数；segment.startTime 返回 datetime 会直接显示日期与 T。

本次兼容：overview/detail 的 sleepDuration、summary 的 sleepMinutes/lastNightSleepMinutes/bedTime、日汇总的睡眠展示时长及分期时长返回四舍五入整数分钟。segment.startTime/endTime 返回 HH:mm；另附 startDateTime/endDateTime 保留跨天完整时间。原始分段、图表实际区间与评分计算精度不变，评分小数不取整。

验证：40 项睡眠回归通过，包含跨午夜、445.02 分钟显示为445分钟、59.5分钟进位、起止时刻及完整日期字段。未部署生产或真机验收。
