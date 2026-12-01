# 账号注销后端流程

目标：E:/qkeer/code/wechat_ble/admin_fastapi。按用户要求本次不修改小程序或后台管理前端。

## 接口

`POST /app/user/cancelAccount`（经网关通常为 `/api/app/user/cancelAccount`）。使用现有Authorization或token请求头，无需请求体。只注销当前认证账号，忽略请求体中的userId等字段，不能指定其他用户。

成功响应：

```json
{"code":200,"msg":"账号已注销","data":{"accountStatus":"cancelled","dataRetained":true}}
```

前端以后接入时，在成功后清理本地登录状态、提示“账号已注销”。本次仅提供响应契约，没有增加前端入口或弹窗。

## 状态及保留数据

- 使用app_user.status=2表示已注销，del_flag保持原值。数据、手机号、OpenID、设备绑定及健康记录不删除；不自动解绑设备。
- 手机号登录、微信OpenID登录、微信手机号登录均阻止已注销身份，不自动创建替代账号；也不能通过重新关联另一手机号绕过注销身份。
- 当前认证每次读取账号状态，因此所有仍存在的旧App/H5 Token均被拒绝。待兑换的H5票据也不能签发新会话。Redis会话键按原TTL保留，但不能再获得本后端授权；无需扫描整个Redis库。
- 再次请求注销会在认证阶段返回“账号已注销”，不产生其他数据变更。服务函数自身重复调用也不会重复修改数据。

登录或旧Token访问的已注销响应（沿用本系统HTTP200加业务码约定）：

```json
{"code":410,"msg":"账号已注销","data":{"accountStatus":"cancelled"},"errorCode":"ACCOUNT_CANCELLED"}
```

前端应按errorCode识别已注销，不当成一般Token过期反复登录。普通认证错误保持原有行为。

## 部署及验证

更新并重启后端：
- app/services/app_auth.py
- app/api/app.py
- app/main.py

无需新增表或删改历史数据。新增status=2语义需在后续后台状态选项中保留；若管理员直接把status改回0，相当于人工恢复账号，本次没有新增恢复入口。

测试：注销只影响本人、资料与健康数据保留、重复调用、手机号/微信身份防重注册、旧App/H5 Token、待兑换票据、其他账号正常登录、响应码及HTTP认证链路。测试包含本次改动及相关登录、活动、睡眠回归。未连接生产执行注销，未部署。
