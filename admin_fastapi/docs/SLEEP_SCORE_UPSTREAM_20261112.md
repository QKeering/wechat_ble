# 全站统一追加说明

本次新增部署app/services/health.py，连同app/api/app.py与app/services/sleep_algorithm_score.py共三文件。首页/亲友睡眠汇总、睡眠overview/summary、日汇总计算、平衡分睡眠项、趋势汇总读取均复用resolve_score；两处本地calculate_sleep_score定义仍保留兼容但已无运行时调用。来源仅上游；缺失不使用本地分数，雷达睡眠项保持null。历史汇总读取覆盖旧sleepScore，不作为上游结果。

进程内缓存上限1024项，成功5分钟/失败30秒；按数据库、用户、日期、上游地址及输入快照签名隔离；HRV/分期更新立即换键，旧数据库分数不能混用。多worker缓存分别持有；未提供分布式单飞或持久缓存。历史趋势首次逐日请求可能较慢（每次上游超时8秒），生产上线需监控并考虑异步预计算，不声称已做性能验收。

数据库历史sleep_score仍是旧数据；若有后台导出直接读表，需备份后将旧列清空并按统一入口重算，不能把旧列当上游评分。此次未自动修改线上历史数据。聚合health_score等复合历史值也未批量回算。

7项评分隔离测试、3项睡眠体温回归通过；原raw fallback测试8项中7通过，另1项步数测试FakeRow缺get方法失败，非评分逻辑，尚未处理。代码语法检查通过。未部署、未发送真实健康数据；全站真机与MySQL、上游性能验收仍待完成。

以下旧“仅overview”范围说明由以上更新覆盖。

# 睡眠页评分改为上游接口

本地修改，未部署。正式后端app/api/app.py、app/services/sleep_algorithm_score.py（新增）。无需数据库迁移或新增依赖。设置OTHER_API_BASE_URL=http://43.139.178.169:8001/api，重启后端；不要再追加/api造成重复前缀。此配置影响既有其他算法调用，上线前核对现有值。

GET /app/data/sleep/sleepOverview的sleepScore改为调用POST /physicalHealth/sleepScore。以指定日期前夜21:00到当天11:00查询该用户health_raw，筛选已知有效睡眠分期，截取首末非清醒睡眠采样点之间的记录，保留中间清醒，不把白天或睡前清醒混入。不提交姓名、电话；沿用现有算法调用的userId上下文处理。没有有效分期返回null/insufficient_data，不用本地猜分。

请求records:[{ts, sleepType, hrv可选, activity可选}]。未知分期和NAP不当作夜间分期；缺HRV不补0，并在algorithm.missingHrvCount显示缺失数量。注意上游文档模型默认HRV=0，省略时上游仍可能以其默认规则处理；此语义需上游算法方确认，不能声称省略就完全不影响评分。状态映射沿用后端规范状态：清醒0、浅睡1、深睡2、REM3。响应score需是0..100有限数；0为真实合法返回，不按缺失处理。

algorithm元数据包含source=upstream、status、recordCount、missingHrvCount、endpoint，成功时可含level。未配置not_configured、无数据insufficient_data、超时/无效响应unavailable，sleepScore=null，不静默回退本地公式。原前端normalizeSleepScore可处理null；实际显示需真机验收。时长/效率仍来自本地记录统计，与接口评分可能有数据窗口差异。

这次只切换睡眠页overview评分；health_daily_summary写入、首页读取汇总和其他本地评分调用仍保留原逻辑，尚未全站统一，不应宣称全站已经使用上游。上游返回仅score/level，不公开因子贡献；因此不能从本地旧权重推断上游最大扣分项。需要实际用户日期样本及上游分项诊断才能确认。

已只读获取该服务/openapi.json，确认版本描述含HRV纳入评分及OSA筛查；未提交真实健康数据，未验证真实评分准确性。5项本地隔离测试验证接口分数、失败无回退、空数据、合法零分及页面请求窗口/分期映射/缺HRV。未部署，未更改历史分数。

部署仅上传以上两文件，语法导入成功后重启宝塔Python项目。在用户授权范围选定日期验证响应algorithm.status=success及score；失败必须核对日志，不用缓存旧本地分数冒充。回滚恢复原app.py，保留新增服务模块无副作用；数据库无变更。
