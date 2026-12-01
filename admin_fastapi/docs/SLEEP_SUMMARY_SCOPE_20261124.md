# 睡眠总结口径统一

后端 E:/qkeer/code/wechat_ble/admin_fastapi：app/api/sleep_insight.py。
小程序 E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk：src/homeDetail/sleepPage/sleepPage.vue、components/sleepScore.vue、components/eventSummary.vue。

后端summary保留sleepMinutes作为当日识别总量，新增mainSleepMinutes、longSleepMinutes、napMinutes和otherLongSleepMinutes。总量包含已确认小睡，不再用“昨晚”标签；前一日对比及近7日均值同样是总睡眠口径。其他长睡眠单列，主睡眠卧床/效率仍对应主睡眠。

新canonical数据带all-day-sleep-v1来源标识。客户端不再用旧分段尾部推算替换其明细与分期；评分卡优先使用接口主睡眠时长，旧响应缺时长时才用分期合计回退，防止主睡眠与总量/辅助图表分别取值。

45项后端睡眠测试、前端评分因素/回顾检查和编译验证通过。包含主睡眠480、小睡60、当日总量540，以及接口400与辅助分期405时评分卡取400的回归。不覆盖真实生产记录，用户截图对应数值需部署后复测。

更新后端并重启，同时发布新小程序才能完整生效。未部署生产。
