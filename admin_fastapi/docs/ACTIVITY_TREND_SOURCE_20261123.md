# 活动趋势数据口径修正

后端 E:/qkeer/code/wechat_ble/admin_fastapi：部署 app/api/app.py 并重启。
小程序 E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk：activityTrend.ts、CalorieCard.vue、ActivityIntensityCard.vue 均位于 src/homeDetail/exercise，需发布重新编译的小程序包。

根因：motionIntensity.motionChart 原先返回四类数量，客户端将类型名称当作时间连成折线。现由当前登录账号所选日原始 motion_intensity 采样生成 HH:mm 分时序列，0/1/2/3映射至0/33.33/66.67/100；分类统计和圆环保持原有口径。

客户端拒绝把分类名称解析成时间，旧后端未更新时隐藏错误趋势而保留占比图。时间轴为真实分钟坐标，静息/低/中/高对应强度级别。每30分钟展示有效采样的均值，说明文字明确为采样均值，而非持续监测。

累计热量取每30分钟桶的最后实际采样值，保留首末端点；不对全天总值做均摊。超过60分钟采样间隔、累计值清零处断线，不补造数据。曲线平滑仅用于趋势连接，原始值和页面总计不变。

验证：后端22项相关测试通过；前端验证端点、静止区间、分类拒绝、均值、清零与缺测断线通过；小程序编译及产物验证通过。未生产部署与真机验收。后端与新小程序均需更新才能完整生效。
