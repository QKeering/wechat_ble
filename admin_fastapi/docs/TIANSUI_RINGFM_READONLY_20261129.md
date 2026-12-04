# 天岁 RingFM 只读接口

正式后端目录 E:/qkeer/code/wechat_ble/admin_fastapi；已实现，未部署或联调上游。

GET /openapi/v1/tiansui/ringfm/dashboard?user_id=ts_synthetic&days=7

经现有 /api 网关访问时使用 /api/openapi/v1/tiansui/ringfm/dashboard，具体以部署网关为准。
Authorization: Bearer <现有天岁服务端合作凭证>

user_id 必须是既有 verify-user 成功取得并关联的天岁外部用户标识，不是轻刻数据库数字ID，不传手机号、验证码或小轻用户token。days仅允许7、15、30、90，默认30。

复用 partner_identity.authenticate 与 partner_customer_access.authorize_health(...,daily)，使用现有已验证客户同步政策及有效合作访问校验，映射owner后以既有HMAC RingFM桥服务身份访问GET /v1/me/ringfm/dashboard。未关联/注销或失效客户不允许查询。不新增验证动作，不调用解释生成接口。现有RingFM桥base_url/secret配置需正常。仅服务端调用，携带Origin拒绝。Cache-Control:no-store；天岁自己的缓存必须按客户/窗口隔离并服从权限失效。

合成契约示例（data内字段仅示意，原有RingFM字段原样透传，不重命名不伪造）：
{"status":"ok","user_id":"ts_synthetic","days":7,"data":{"model_version":"synthetic-example","research_index":12,"insufficient_reason":null},"notice":"研究结果仅供参考，不用于诊断，也不代表未来患病概率。"}

HTTP401凭证无效，403客户无权或非服务端访问，422窗口非法；桥配置缺失503；上游错误保留400至599状态，其他协议异常502。错误不会返回正常空结果，不透传桥凭据及原始上游错误细节。

部署 app/api/partner_ringfm.py 和 app/main.py，重启后端，无新增表。依赖现有身份、客户访问、H5 RingFM代理模块；原版本缺少这些依赖时需先部署既有模块。

验证：4项单元测试覆盖可信owner映射与只读GET、Origin拒绝、客户拒绝不访问上游、上游503不返回200。合成环境测试，无生产健康资料。
