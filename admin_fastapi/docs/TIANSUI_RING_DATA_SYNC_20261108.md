> 最新规则：手机号改为现有有效账号记录一致性匹配，不要求SMS/微信proof；客户准入仍必须有效。以 TIANSUI_RECORD_CONSISTENCY_20261108.md 为准，旧proof/客户端授权/旧grant回落说明已被覆盖。

# 天岁客户合作准入与戒指数据同步 V1（2026-11-08）

正式后端：E:/qkeer/code/wechat_ble/admin_fastapi。本次仅本地实现、隔离测试与交付；未部署、未访问真实客户数据、未修改小程序/CRM、未更换线上凭据或手机号证明秘密。

## 1. 确认的业务流程与权限
业务员在CRM当前客户行输入手机号或完整设备标识，POST既有verify-user；唯一匹配且服务端合作准入有效后，CRM保存ts_标识并按健康scope同步。没有新增客户端确认页。

身份核验不是健康授权。新增可信管理员维护的partner_customer_access，逐客户配置实际访问依据、用途、期限、identity:verify、各健康scope、字段白名单、实际设备归属时段。配置不是用户同意记录，不调用record_identity_grant伪造consent_ref。
- cooperation_contract：管理员核实真实机构合作访问依据后登记文档引用。
- existing_user_authorization：只复用现有openapi_partner_user_authorization中同天岁、同用户、同用途、同consent_revision的有效记录，并在每次读取重新核对撤回/到期。既有collected_data:read仅映射health:samples，raw_frames:read仅映射health:raw；不自动扩大到daily/sleep/ppg。身份专用旧grant不成为健康依据。
- documented_other_basis：必须有真实、经机构确认的访问依据和引用，由可信管理员负责核定，不由CRM自行宣称。
没有准入、已到期或撤回时，不返回合作用户标识或健康明细。旧身份grant仅用于管理员开通时保留原ts_映射，不再绕过客户准入；健康scope仍单独校验。

手机号按当前有效app_user.phone精确匹配唯一账号，只记录信息一致性，不要求短信/微信proof，不声称实名核验。客户准入、健康scope和撤回仍由可信后端控制。缺少准入时返回customer_cooperation_access_not_configured；不新增客户端确认步骤。

设备匹配沿用完整MAC/序列号/id:<稳定设备ID>。sn:前缀可明确完整纯数字序列号；无前缀纯数字不猜测。拒绝全零/全FF MAC。当前唯一有效绑定、账号状态、双输入一致性仍校验，解绑、停用、多绑定/候选不会按最近记录猜测。

## 2. 准入配置（只在轻刻可信后台运行）
不改当前TIANSUI_IDENTITY_TOKEN_SHA256、TIANSUI_IDENTITY_SCOPE=crm_identity_verification及PARTNER_IDENTITY_HASH_SECRET。健康权限保存在逐客户准入记录，不通过CRM请求参数或前端authorized字段决定。

先部署模块，再运行既有初始化脚本：
```bash
python scripts/initialize_partner_identity.py
```
新增两表：partner_customer_access、partner_health_read_audit。旧四张identity表不删除、不变更密钥。DDL采用SQLAlchemy create_all，仅建缺失表，不读取客户健康数据。

在受保护的服务器私有目录准备配置JSON，以下是**不可直接执行的占位模板**；owner=0会被拒绝，须换成管理员已核对的获准测试账号内部ID，不能让业务员填写。示例MAC和引用必须替换成真实可追溯依据，不能为获得结果伪造。
```json
{
  "owner": 0,
  "scopes": ["identity:verify", "health:samples", "health:daily", "health:sleep", "health:raw", "health:ppg"],
  "purpose": "经确认的天岁客户戒指记录服务用途",
  "basis_type": "cooperation_contract",
  "basis_ref": "替换为经核对的合作访问依据引用",
  "effective_at": "2026-11-08T00:00:00+08:00",
  "expires_at": "2026-11-15T00:00:00+08:00",
  "fields": {
    "samples": ["heart_rate", "spo2", "hrv", "temperature", "step_count", "stress", "sleep_state", "motion_intensity", "perfusion_index", "rr_intervals"],
    "daily": ["heart_rate_avg", "hrv_avg", "spo2_avg", "temperature_avg", "total_steps", "active_time", "sleep_total_time", "sleep_awake_time", "sleep_awake_count", "sleep_deep_time", "sleep_light_time", "sleep_rem_time", "stress_avg", "sleep_score"],
    "sleep": ["type", "start_time", "end_time", "sleep_time", "date_ref"],
    "raw_frames": ["raw_hex", "raw_byte_length", "parse_status", "parsed_record_count"],
    "ppg": ["infrared_samples", "source_hz"]
  },
  "device_periods": [{
    "mac": "替换为完整真实MAC",
    "serial": null,
    "valid_from": "2026-11-01T00:00:00+08:00",
    "valid_to": "2026-11-08T00:00:00+08:00",
    "evidence_ref": "替换为真实绑定日志或已核实归属记录引用"
  }]
}
```
字段必须按实际合作用途最小化选择，不要求全部开通。device_periods是实际采集时归属的半开区间[from,to)，不是依据当前设备主人猜出的整个历史。跨换绑必须按真实日志拆分；无证据宁可不导出样本。管理员配置不接受phone_verification字段，不写入手机号证明或consent；一致性追溯由verify接口独立记录。

执行：
```bash
python scripts/manage_tiansui_customer_access.py --config-file /受保护目录/已核对测试客户.json
```
续期或调整scope保留既有ts_，每次产生新access revision使旧游标失效。初次如旧identity_grant已有ts_，复用它；否则生成天岁范围内稳定随机标识，CRM不接触内部ID。
撤销：
```bash
python scripts/manage_tiansui_customer_access.py --revoke-external-id ts_客户既有标识 --reason-reference 实际撤回依据引用
```
立即停止后续身份/健康读取，不删除业务记录，也不声称删除CRM已经缓存的副本。手机号证明和已有用户共享依据的撤回仍分别生效。

## 3. 身份接口及兼容
POST https://sh.qkeering.com/openapi/v1/tiansui/verify-user
Authorization: Bearer <当前天岁服务凭据>
```json
{"phone":"完整已验证手机号","device_id":"","request_id":"crm_identity_1234"}
```
成功仍是平铺结构，兼容现有matched && authorized===true && user_id：
```json
{"status":"matched","authorized":true,"user_id":"ts_合作范围稳定标识","request_id":"crm_identity_1234","access_basis":"server_managed_cooperation","health_scopes":["health:samples","health:daily"]}
```
缺少配置/证明示例：
```json
{"status":"authorization_required","authorized":false,"request_id":"crm_identity_1234","reason":"customer_cooperation_access_not_configured","next_action":"Contact the trusted QKeer cooperation administrator; no client confirmation page is required."}
```
其他reason：verified_phone_evidence_missing_or_expired、customer_cooperation_access_inactive_or_revoked。其余not_found/ambiguous/conflict及400/401/403/429/503保持原契约。服务端不无条件authorized=true。

## 4. 健康取数接口
GET https://sh.qkeering.com/openapi/v1/tiansui/users/{ts_标识}/ring-data
Authorization: Bearer <同一现有天岁服务凭据>

参数：dataset必填；start_time/end_time必填、带时区、起含止不含，每窗口最多366天；limit=1..200（raw_frames/ppg实际上限10）；updated_since可选、带时区；cursor可选。拒绝内部user_id和其他额外/重复参数。daily窗口必须上海时区整日边界。
- samples → health:samples
- daily → health:daily
- sleep → health:sleep
- raw_frames → health:raw
- ppg → health:ppg

首次历史按dataset与时间窗口分别分页，必要时分多个366天窗口覆盖全部获准历史，不一次返回全库。示例URL的+号必须URL编码；使用curl --data-urlencode可以避免+被解析为空格。
```bash
curl --get 'https://sh.qkeering.com/openapi/v1/tiansui/users/实际ts_标识/ring-data'   -H "Authorization: Bearer $QKEER_PARTNER_TOKEN"   --data-urlencode 'dataset=samples'   --data-urlencode 'start_time=2026-11-01T00:00:00+08:00'   --data-urlencode 'end_time=2026-11-09T00:00:00+08:00'   --data-urlencode 'limit=100'
```
每项结构（数字仅说明契约）：
```json
{
 "record_id":"health_raw:源记录ID", "revision":"源内容和时间的SHA256摘要", "dataset":"samples", "source":"health_raw",
 "record_time":"2026-11-08T01:00:00+08:00", "timezone":"Asia/Shanghai",
 "uploaded_at":"2026-11-08T08:00:00+08:00", "updated_at":"2026-11-08T08:00:00+08:00",
 "device":{"mac":"完整规范化MAC","serial":null,"binding_valid_from":"带时区时间","binding_valid_to":"带时区时间","attribution":"documented_record_time_binding_period"},
 "algorithm_version":null, "protocol":null, "origin":"device", "deleted":false,
 "values":{"heart_rate":{"value":60,"unit":"bpm","kind":"stored_source","quality":"source_quality_unconfirmed"}},
 "quality":[]
}
```
外层status=ok，含user_id/dataset/items/has_more/next_cursor/sync_watermark/scanned_records/excluded_records/source_fields_available/source_fields_missing/incremental_mode/deletion_support/window_basis/request_id。无数据为ok+空items；表/必要列/同步时间未接入为HTTP200 status=not_integrated+reason；客户准入/健康scope缺失为403；参数400；凭据401；限流429；游标到期410；异常503。均no-store。异常和审计不输出健康内容、手机号、设备或密钥。

分页按(同步/更正时间, 源记录ID)稳定排序，不按自然日去重。cursor HMAC绑定客户、准入revision、dataset、时间窗、updated_since和limit，24小时到期；更改任一条件或准入修订后不能复用。到期/配置变化后用上次**完整完成**的watermark重新开始，允许重放后去重。cursor只表达固定时间截止和位置，不是冻结数据库快照；分页期间改到截止点之后的记录在下一轮增量取得。

每轮完整拉完has_more=false后保存sync_watermark。后续同一历史窗口增加updated_since=上轮watermark（边界包含），继续分页。以(ts_标识,dataset,record_id)作本地唯一键，revision相同跳过，不同则覆盖/版本化。迟传旧采集时间的新记录按新的上传时间入增量；更正按update_time入增量。不能只拉“今天”然后丢掉旧日期迟传。分页中断不能提前提交整轮watermark。

若表无update_time/last_seen_at，仅有create_time，返回inserts_only_reconcile_history_for_corrections：只保证新增增量，不能承诺发现原地更正，须定期重扫已获准历史按revision核对。源写入方必须实际维护更新时间；接口不伪造更新时间或修复源库。

## 5. 真实来源盘点及限制
| dataset | 存储来源 | 可提供内容 | 明确限制 |
|---|---|---|---|
| samples | health_raw | 心率bpm、SpO2百分比、HRV毫秒、温度摄氏、步数、压力原码/刻度待确认、睡眠状态、活动强度、灌注、若实际有列则RR | HRV可能设备上报或RR派生，不命名为已验证RMSSD；压力不称直接实测；温度不称核心体温；RR口径/单位未确认时明确标记 |
| daily | health_daily_summary | 源库实际存在且管理员允许的日均/极值、累计步数、活动、睡眠时长/清醒/分期汇总、已有评分 | 均为平台派生日汇总，不是单次实测；睡眠汇总可能包含人工小睡，不冒充纯戒指原始数据；缺列返回missing |
| sleep | sleep_record | 已存分期原码、开始结束、时长、日期 | AWAKE/LIGHT/DEEP/REM不补造；来源未标记的小睡NAP/5可能人工添加，保守排除；原始表缺设备列时设备归属无法细化，保留用户归属并标注限制 |
| raw_frames | ring_history_raw_frame | 有采集时间的完整历史原始hex帧、长度和解析状态 | 需实际采集时设备归属；只原样导出，不假装已解析全部PPG/RR；单帧超过262144字节时不返回波形并标明oversized；不以接收时间冒充采集时间 |
| ppg | h5_ppg_source_capture | 原始infrared_samples和source_hz | 仅payload明确data_kind=real、带captured_at/完整device_mac且归属可证时导出；未知/demo/合成排除。既有表可能没有这些凭据，届时为空并计入excluded，不补real标记。只导原始源样本，不导转50Hz结果、用户资料或代谢assessment。单条最多50000点 |

samples/raw_frames/ppg必须同时满足持久化user_id和有文档依据的采集时设备区间，换绑不按当前device.user_id重分旧记录。daily/sleep是持久化账号归属的派生记录，可能没有设备列或混合多个来源，device=null并给出DEVICE_BINDING_PERIOD_UNAVAILABLE_AGGREGATE_OWNER_ONLY；不编造完整MAC、序列号或绑定期。若业务必须所有层都具有单一设备证明，则当前这两层不能作为具备此证明的数据使用，需要源库补追溯链。

未存储/未上传/无采集时间/无法归属/超出合作配置的数据不造出。字段质量未知不填正常分或默认值；可识别的心率/SpO2/HRV/温度非正占位值返回value=null、保留raw_value并标invalid_or_source_placeholder；真实零步保留。算法版本缺失为null。source_fields_available表示源表列存在，不表示该客户一定有值或验证通过。

血压、血糖、尿酸、血脂和生物年龄等模型或外部测量不在本次戒指直接采集数据白名单内，不混入samples。PPG资料若缺真实标记、RR若仅在不透明帧内、以及未保存的波形/版本/质量信息，不能宣称已提供规范化完整数据。

## 6. 删除、撤销与CRM缓存
对归属与时间仍可核对的记录，源表有del_flag时返回deleted=true tombstone，values为空；检测依赖源库维护同步时间。源硬删除没有统一变更日志，接口不提供虚构删除事件，也不能保证历史缓存与源库完全一致。当前没有跨页不可变快照，不应仅凭某一页缺失就删除CRM记录。需要权威删除对账流时必须另接源变更日志。

合作访问撤回/到期/账号停用后，下一次读取立即403；新准入记录存在但已撤回时，不回落到旧identity grant。CRM必须停止轮询、停止继续使用/展示未获准缓存，并按双方既定保留/删除要求治理已接收副本；后端不会声称能远程删除CRM所有副本。客户关联和缓存治理需CRM执行。

## 7. CRM需修改清单（本任务未覆盖文件）
只读检查qkeer_link.py：当前仅处理身份verify，尚未实现数据同步。建议后续由CRM任务修改qkeer_link.py/phase1.py，必要时frontend/v2.html：
1. 保留QKEER_VERIFY_URL、QKEER_PARTNER_TOKEN；新增QKEER_DATA_BASE_URL=https://sh.qkeering.com/openapi/v1/tiansui（建议配置项，不是后端新增秘密）。
2. 匹配成功后保存ts_；读取health_scopes，仅请求获准dataset，不把authorized=true当全字段权限。
3. authorization_required优先按reason提示“联系轻刻合作管理员配置客户准入/补真实手机号证明”，移除“用户去不存在的客户端入口授权”的旧文案。不能只隐藏提示或强行关联。
4. 加入历史分页与更新时间增量任务、重试/续传、record_id+revision去重、分层存储与质量/缺失展示，不按日期覆盖同日样本。
5. 区分not_integrated/空数据/403/429/503/410，撤回后停止读取与处理缓存；10秒网络超时不得误标为已同步。
6. 不把服务凭据放进HTML或浏览器，不新增让业务员填写任何用户ID的字段。
本次没有执行CRM修改，不代表CRM已经自动同步或线上联调通过。

## 8. 部署文件、迁移及回滚
新增：app/services/partner_customer_access.py、app/services/partner_health_sync.py、scripts/manage_tiansui_customer_access.py、tests/test_tiansui_health_sync.py、本说明。
修改：app/services/partner_identity.py、app/api/partner_identity.py。已有main.py路由注册保持，不新增或更换配置项/线上密钥。初始化脚本原样调用identity.initialize_schema即可注册新表；新增模块必须与修改文件同时上传，否则导入失败。不得覆盖CRM目录。

宝塔维护步骤（本次未执行）：备份本次文件及DB→上传新增模块和修改文件→正式虚拟环境py_compile→运行initialize_partner_identity.py建缺失表→配置唯一已获准测试客户（文档/字段/归属/真实手机号证明）→重启正确Python项目→先本机端口再HTTPS路由联调。前次verify-user域名代理/密钥已经生效的现场信息为用户提供，本次没有重新测试线上服务，也不索取凭据。

回滚：先暂停CRM同步并临时阻断新增health路由，必要时维护期间阻断整个/tiansui/入口；恢复备份文件并重启。新增表保留审计和撤回信息，禁止自动DROP。若回滚到不认识partner_customer_access的旧身份代码，须保持入口关闭，避免撤回客户又落回旧identity grant；确认撤回策略迁移后才能重开。无需更换线上密钥或手机号证明秘密。已发送缓存的治理仍由CRM负责。

## 9. 隔离验证与尚未完成
本地：新增17项健康/准入测试、既有16项身份测试、4项原固定用户OpenAPI回归，共37项不同用例通过。SQLite内存fixture覆盖唯一/冲突/多候选、准入/scope/字段隔离、到期/撤回/旧共享依据撤回、手机号证据、换绑与历史归属、同日多样本、分页重放、迟传更正、游标修改/到期/跨准入失效、缺失/原始与日汇总分层、PPG真假来源过滤及异常最小返回。没有真实客户、生产DB写入或线上调用。

仍需现场确认：实际源表字段与时间维护、真实设备归属区间依据、可复用的访问依据/手机号证明、当前PPG真实标记是否保存、CRM同步任务接入、HTTPS/宝塔部署和真实许可测试客户联调。完整设备归属和硬删除日志的缺项如上，不以本地fixture当生产已具备。


完整可配置字段/单位清单见 TIANSUI_RING_DATA_FIELDS_20261108.json，由实际白名单生成；只在源列真实存在并有客户值时提供值。新增日汇总还支持源库实际保存的极值、距离/热量公式汇总、各项评分与压力时段，全部标为派生汇总、可能含源默认/补值，绝不当成直接实测。raw帧仅接受偶数字节hex；RR仅接受有界有限正数数组，口径/单位仍待源确认。


部署日志要求：本模块应用日志不含凭据/手机号/设备/健康内容；还需检查现有Nginx和Uvicorn访问日志配置，禁止记录Authorization或请求体，对健康URL中的ts_外部标识与游标作脱敏或使用规范化路由名。业务审计表保留受控的准入revision/用途/依据引用，不能用公开访问日志替代。当前未调整线上日志配置。
