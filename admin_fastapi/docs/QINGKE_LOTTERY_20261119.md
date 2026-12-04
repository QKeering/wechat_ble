# 轻客活动与转盘抽奖交付说明

## 目标目录

- 小程序前端：E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk。
- 后端接口：E:/qkeer/code/wechat_ble/admin_fastapi。
- 后台前端：E:/qkeer/code/wechat_ble/admin_frontend/znzh-frontend-admin。
- 未修改封包App、小轻1.0/2.0或天岁CRM；未部署、未创建线上活动。

## 行为与规则

“我的”入口更名为“轻客活动”。原活动列表路径保留，改为调用 GET /app/activities；天岁仍按原身份关联及指定目标权限展示，轻客支持全部登录账号或指定账号。两类活动以卡片展示。天岁活动详情及已读接口保留。

后台入口 /activities/index：创建转盘草稿，填写真实优惠券用途、门槛和兑换规则，选择可见范围，确认后手动发布。可手动结束或下架；结束、下架不能重新发布，已有中奖订单仍可查询与核销。默认不设时间截止；如通过接口设置时间，必须含时区。

固定奖池共302张：1500元4张、1600元6张、1700元12张、1800元20张、1900元120张、2000元120张、2100元20张。按剩余库存随机抽，不设谢谢参与；精确概率为各奖项剩余数/剩余总数。抽完最后一张将活动置为已结束。不能在前端指定奖项。

每账号每活动一次，数据库唯一键 activity_id + user_id 防重复。MySQL表使用InnoDB，抽奖锁定活动行和库存行；扣库存与生成中奖订单在同一事务提交。请求重试返回原订单，不重复扣券。订单独立保存奖品名称及面额快照。

订单包含随机32位十六进制兑换码；用户可复制给客服，后台先预览奖品及账号，确认交付权益后核销。核销加锁并条件更新，记录核销人及时间；禁止二次核销。中奖订单是兑换权益凭证，不接入支付、物流或现有商品订单。

## 扫码与登录

抽奖页：pagesA/mines/activity-lottery，参数 id 为活动ID；小程序码 scene 直接传32位活动ID。页面会重新校验登录、可见权限及活动状态。未登录时引导登录，登录后30分钟内可回到原活动页。普通分享使用相同活动ID。

后台“小程序码”调用微信接口生成正式版码，需要 wx_miniapp_appid / wx_miniapp_secret 正确配置，且正式版小程序已包含新页面。生成失败不返回访问凭据，仅提示检查配置/页面。尚未实调微信生成接口；未发布页面时不能把普通路径二维码当作可直接进入小程序的码。

## 后端文件及接口

新增 app/services/activity_lottery.py、app/api/qkeer_activities.py；app/main.py 注册新路由，位于通用admin和App兜底路由之前。新增4张表：qkeer_activity、qkeer_activity_target、qkeer_activity_prize、qkeer_activity_order。第一次访问相关接口时按项目现有模式创建缺失表，需要DDL权限；不改动已有活动/业务表。

- GET /app/activities：统一活动卡片列表。
- GET /app/activity-lottery/{id}：活动详情与当前账号订单。
- POST /app/activity-lottery/{id}/draw：服务器抽奖。
- GET/POST /admin/qkeer-activities：后台列表、新建草稿。
- POST /admin/qkeer-activities/{id}/state：发布、结束、下架。
- GET /admin/qkeer-activities/{id}/orders：中奖订单分页。
- GET /admin/qkeer-activities/redemption-preview：兑换码预览。
- POST /admin/qkeer-activities/redeem：核销。
- GET /admin/qkeer-activities/{id}/qrcode：正式版小程序码。

App接口使用现有app_user登录身份；后台接口受现有admin登录会话中间件保护，当前与其他后台运营接口一致，面向已登录后台操作员。未新增独立客服角色/菜单授权体系。

## 验证与发布顺序

运行 `.venv/Scripts/python.exe -m unittest tests.test_activity_lottery tests.test_qkeer_activities`，10项测试通过：重复请求、库存精确耗尽、单次核销、结束后凭证保留、权限、订单隔离及路由顺序。测试为SQLite；真实MySQL并发压测尚未执行。

小程序 npm run build:mp-weixin、产物验证、体积检查通过：主包1,913,919字节，余量183,233字节。后台 npm run build:prod 通过。未真机逐页验收、未实调微信码、未部署。

上线时先部署后端文件并重启，再部署后台前端构建产物，最后上传/发布小程序构建产物。后台创建活动草稿、填写真实使用规则后再人工发布。二维码应在正式版新页面可访问后生成。验收：授权/无权限账号、扫码未登录回跳、抽奖后刷新仍同一订单、重复点击、库存耗尽、手动结束/下架、核销前预览及重复核销拦截。
