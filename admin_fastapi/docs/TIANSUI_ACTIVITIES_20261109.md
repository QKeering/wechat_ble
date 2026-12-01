# 活动图文与合作上传更新（2026-11-10）

范围仅正式后端与微信小程序；不修改独立CRM或全局轻刻品牌，不加入任何消息渠道。以下新契约覆盖旧文档的“暂无上传链路”说明。

## 更新文件与迁移
后端：app/services/activity_media.py（新增）、app/services/tiansui_activities.py、app/api/tiansui_activities.py、app/main.py；可选scripts/audit_activity_media.py。既有scripts/initialize_tiansui_activities.py会注册新tiansui_activity_media表；正文块存原content JSON，无原活动列变更。Pillow需在同一虚拟环境安装（原OCR requirements已声明）。
运行python scripts/initialize_tiansui_activities.py；确保项目进程可写uploads/activity_media；重启。务必保留活动路由在App兜底之前。新增/profile/activities静态挂载；若Nginx已有/profile/alias，请增加/profile/activities/优先匹配代理到Python或映射此目录，不能被旧alias截走。不要仅测试POST回执，必须测试返回图片GET。

小程序修改：src/pagesA/mines/activityPresentation.ts（新增）、tiansui-activities.vue、tiansui-activity-detail.vue。页面仍在现有分包，不新增照片/Logo资源；时间按上海时区，列表仅导航栏标题。封面16:9附近等比裁切，无封面纯色文字；长标题/摘要两行；正文原比例图片。图像失败有占位，不假造图。旧body活动保持可读。原未读与目标隔离不变。

## CRM上传契约
POST /openapi/v1/tiansui/activity-media
Authorization: 既有天岁专用Bearer凭据（不得进入浏览器/小程序）
X-Request-ID: 唯一8..64字符字母数字下划线连字符
Content-Type: image/jpeg 或 image/png 或 image/webp
请求正文为文件原始字节，非multipart、非URL。最大5MiB、单帧、2000万像素；内容格式必须与Content-Type一致。重新编码为JPEG，最长边2560，去EXIF（含定位等原元数据）。每分钟20次，需原TIANSUI_ACTIVITIES_ENABLED=true；失败413大小、422格式、409幂等冲突，鉴权和活动开关沿用既有规则。

成功为平铺JSON：
```json
{"id":"随机32位媒体标识","path":"/profile/activities/随机32位媒体标识.jpg","width":1600,"height":900,"size":123456}
```
上传重试必须同request_id及相同文件；返回原媒体，不重复创建。重复ID不同文件409。保存随机文件名，不读取用户文件名、不抓外部URL、不保存可执行原文件。并发重复上传可能返回409，此时同请求重试即可。媒体记录含partner/request_id/hash/created，可追踪。发布时cover和image block均检查登记的partner资源；其他合作方或伪造/profile路径不能引用。

这些是公开活动营销图片：获知随机路径者可访问，不适合存姓名证件、私有报告等敏感内容，禁止混用CRM private_reports。取消目标可见性只撤销活动正文API，不会撤回已知公开图片URL。若要私密图片需另行鉴权媒体设计。

## 图文发布
沿用原POST /openapi/v1/tiansui/activities：request_id/source_activity_id/version/action/target/renotify不变。content新增可选content_blocks，最多50块；原body继续兼容。示例content：
```json
{"title":"活动标题","summary":"列表摘要","body":"旧客户端备用正文","start_time":"2026-11-10T09:00:00+08:00","end_time":"2026-11-17T23:59:00+08:00","timezone":"Asia/Shanghai","format":"offline","location":"活动地点","organizer":"主办方","contact":"活动咨询方式","cover":"/profile/activities/上传返回的标识.jpg","content_blocks":[{"type":"text","text":"活动介绍\n这里填写已确认的活动内容。"},{"type":"image","path":"/profile/activities/上传返回的标识.jpg","alt":"活动场地说明"},{"type":"text","text":"活动安排\n时间与安排。\n\n参与须知\n已确认的参与要求。"}]}
```
text最多5000字、alt200字，path160字符。禁止html块、脚本或任意外链执行；文字里的尖括号仅作原生文本。blocks非空时优先显示，避免同时重复body。开始结束、普通修改不重新未读、显式新通知版本、目标隔离等规则不变。title上限120（建议60）、summary500（建议100）；CRM需自己的字数提示、目标人数确认及手机预览，不由本任务改其文件。

旧活动无blocks仍读取body。旧cover若非本合作上传登记资源，后续更新需重新上传后替换；原已经发布的旧图片展示不被迁移删除。

## 废弃上传与回滚
scripts/audit_activity_media.py只读列出媒体是否仍被任何活动（含草稿/下架）引用及创建时间。不自动删除，避免误删仍引用的素材；自动清理尚未实施。未引用文件可先审查，不能直接按创建时间批量删。上传事务失败会删除本次新文件，不影响已有引用。
关闭活动接收开关可停止上传/更新；回滚须保留原媒体目录及静态路径，否则已发布图片会丢。表和媒体不自动删除，原正文数据保留。

## 验证边界
后端3项媒体测试、6项活动测试、1项路由匹配测试通过；中文日期展示测试通过；小程序编译通过。真实Nginx图片链路、微信真机加载、视觉截图及生产MySQL并发未验收；没有自动上线、外部传真实附件或改CRM。不是完整上线验收。

---

# 天岁站内活动交付

范围：正式后端E:/qkeer/code/wechat_ble/admin_fastapi；正式小程序E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk。未改独立CRM、小轻或封包App。没有订阅消息、提醒按钮、短信或其他消息渠道，无需模板信息。

## 后端部署
app/services/tiansui_activities.py、app/api/tiansui_activities.py、app/core/config.py、app/main.py；scripts/initialize_tiansui_activities.py。
运行python scripts/initialize_tiansui_activities.py创建tiansui_activity、tiansui_activity_target、tiansui_activity_read、tiansui_activity_receipt，并确保原partner_identity表存在。不创建活动或目标。设置TIANSUI_ACTIVITIES_ENABLED=true并重启。服务凭据沿用既有天岁专用凭据，普通用户token不可用于接收。接收30次/分钟，全局合作方限流；成功审计与回执在同事务持久化。失败事务不发布。无新的第三方依赖。

## CRM契约（CRM代码未改，需其独立接入）
POST /openapi/v1/tiansui/activities，服务端Bearer专用凭据；禁止浏览器Origin。JSON：
```json
{"request_id":"activity-publish-001","source_activity_id":"crm-001","version":1,"action":"publish","renotify":false,"target":["ts_00000000000000000000000000000000"],"content":{"title":"活动标题","summary":"摘要","body":"纯文本正文","start_time":"2026-11-10T09:00:00+08:00","end_time":"2026-11-10T12:00:00+08:00","timezone":"Asia/Shanghai","format":"offline","location":"地点或线上说明","organizer":"主办方","contact":"必要联系信息","cover":""}}
```
示例ts_仅占位，必须替换真实已匹配关联标识，禁止任意内部user_id。target最多1000，标题120、摘要500、正文20000、地点500、主办方/联系120、cover500字符。仅支持明确目标列表，不接受所有轻刻用户默认广播。天岁CRM应保存request_id、接收回执版本与状态、通知版本、目标ts_快照、同步失败状态。按钮为保存草稿、发布到小程序、更新同步、下架。保存草稿可留CRM本地；同步draft同样传完整content形状，时间可为空但发布必须有效。首次发布需要起止时间，带时区且开始早于结束。

action=draft/publish/update/withdraw。所有动作version递增。相同request_id相同完整请求返回原回执，不重复改变状态；同request_id不同内容或旧version返回409。超限/非法字段422，鉴权401/503，未开放403，限流429。网络失败用完全相同请求重试；409应重新核对版本，不自行覆盖。withdraw保留原正文与目标，由服务端设置下架，传入content不覆盖旧正文。update为完整快照，包括target，移除目标立即失去可见性。普通update不新增通知版本；明确renotify=true才使已读用户再次未读。重新从非published状态发布也新增通知版本。

回执例：{"source_activity_id":"crm-001","version":1,"state":"published","notification_version":1}。只有拿到成功回执才显示同步完成。旧请求重试回执反映该请求当时实际持久化版本；不代表它是当前最新版本。

内容按纯文本渲染，不接受HTML富文本。cover只允许当前轻刻已有可信上传的/profile/相对路径，禁止外部URL、路径穿越和查询串；本接口不抓取图片、不新增图片上传能力，CRM可先留空。无批准的图片上传流程不得直接填CRM本地私有路径。线上链接只作location文本显示，不提供任意外链跳转。

## 小程序接口与入口
GET /app/tiansui-activities?offset=0&limit=20（1..100），返回既有success envelope data:{eligible,unread,items,has_more}。当前有效关联且有目标活动的账号才显示入口，草稿不显示；列表未读优先、发布时间倒序，含过期/下架状态。0隐藏红色数字，大于99显示99+。入口使用组件TiansuiActivityEntry.vue，两种外观均接入；未登录不发个人请求，账户切换清空旧值。
GET /app/tiansui-activities/{id}；无目标或无有效关联404不返回正文，下架仅返回id/status。详情成功加载后POST /app/tiansui-activities/{id}/read?notice=1记录用户+活动+通知版本；列表读取不标已读。回执重复幂等，跨设备共用数据库。已结束/下架不计未读。
详情直达路径：/pagesA/mines/tiansui-activity-detail?id=crm-001；列表/pagesA/mines/tiansui-activities。不配置微信消息入口。所有用户接口从原session解析账号，不采信客户端user_id。

有效关联当前依赖partner_identity_link与app_user有效状态；撤销关联必须移除该partner/owner link或停用用户，单纯撤销旧health准入不会删除身份关联。历史成功但尚无link的账号需重新verify以建立link；不凭手机号/设备由活动接口自动推导目标。

## 验证、限制与回滚
6项隔离数据库测试通过，覆盖多目标隔离、版本幂等、普通修改/重新通知、下架/过期、目标变化、101未读和详情回执。小程序编译通过，本地主包检查2093593字节，余量3559字节；不是微信实际上传验收。没有生产MySQL/跨设备真机/视觉验收，不能视为已上线。列表目前按账号取目标集合再排序分页，大规模活动需后续数据库侧分页优化。

小程序受影响文件：src/pages/mine/mine.vue、src/appearance/V13Mine.vue、src/components/TiansuiActivityEntry.vue、src/common/tiansuiActivities.ts、src/pagesA/mines/tiansui-activities.vue、src/pagesA/mines/tiansui-activity-detail.vue、src/pages.json。

宝塔部署后端并初始化表/开关，CRM接入后先用两个合成目标账号和一个非目标账号验证，再构建小程序预览验收；不自动发布。回滚关闭合作接收开关阻止新增发布；该开关不隐藏既有活动，若需全部隐藏请将活动下架或回退小程序入口与后端路由注册。保留数据库表与已读历史，不删真实数据。
