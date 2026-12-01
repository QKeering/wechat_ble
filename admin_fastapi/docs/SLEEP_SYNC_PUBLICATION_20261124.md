# 睡眠同步发布屏障

后端 E:/qkeer/code/wechat_ble/admin_fastapi；小程序 E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk。未部署生产。

同步第一批写入前，持久化当前账号的睡眠分段和评分所需原始指标作为读取基线。之后分批写入仍正常保存，但 collect/canonical 睡眠查询读取基线，阻止中间4小时覆盖先前完整结果。原先当日无记录时仍无结果，首页显示同步中。不会用前一天冒充当日。

新版小程序发送 publicationBatchIndex（从0起）和 publicationBatchCount。后端仅在所有批次成功且设备读取/历史完成且非partial后放行。服务重启、退出、重复批次均不会按超时自动发布。完成后睡眠查询直接读取完整数据、重新取匹配评分，AI同步期间拒绝生成。原有当天已生成结论仍按一天一次保留。

状态表 sleep_sync_publication 由启动初始化创建，MySQL使用 LONGTEXT 保存基线，需建表权限。该表包含健康数据，应沿用业务库的访问和备份管理。基线采集当前账号历史，不跨用户；若账号历史量很大，应评估首次同步基线查询成本。

本次接入 /app/data/sync 解析记录上传路径和首页批量上传清单。旧客户端显式完成且非defer的单请求兼容；旧版defer客户端没有批次清单时不自动放行，需升级小程序并完整重传。原始帧异步补录独立队列不作为本次解析清单完成依据，不保证该独立任务也已执行完毕。

部署后端 app/services/sleep_publication.py、app/api/sleep_insight.py、app/api/app.py 并重启。小程序修改 awareness.vue（批次清单/同步提示）和 V13Body.vue（无当日记录时同步提示），需重新编译上传。

测试覆盖：中断并重建DB会话后保留基线、空基线不暴露临时结果、仅最后一批不发布、失败批次不发布、成功补齐后放行、账号隔离。
