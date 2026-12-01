# 睡眠评分独立指标取数修复

正式后端本地修改：app/api/app.py、app/services/sleep_algorithm_score.py、app/core/config.py。未部署、未提交真实用户数据。

查明账号362的夜间175条记录中，HRV15条、血氧13条；大多数指标在sleep_state=0的独立记录，旧请求只取有效分期行，因此漏取。该事实不意味着这些指标全部处于真实睡眠起止内，不能强行算成睡眠测量。

本次将夜间窗口中的HRV与血氧独立提取，保留时间戳；不以均值复制、不最近邻插值、不为指标行伪造分期。若存在真实时间戳完全相同的有效分期与HRV，允许合并该时间戳的真实测量。没有相同时间戳则不往原records硬塞。只使用既有HRV1..200、SpO2 70..100有效筛选，未更改临床解释。algorithm.metricCoverage显示独立序列数量，不代表已参与算法。

已重新只读核对上游OpenAPI：SleepScoreRequest只有records，SleepRecord只有ts/hrv/activity/sleepType。尚无血氧或独立指标序列。上游需要确认/实现：hrvRecords:[{ts,hrv}]、spo2Records:[{ts,spo2}]（这两个名称是对接提案，并非已支持字段）；明确夜间窗口与实际睡眠区间筛选、稀疏指标覆盖要求、质量过滤、缺失与低血氧事件规则，响应应回传实际使用指标数及是否采用默认贡献，不能仅HTTP200就认为字段已消费。

新增SLEEP_SCORE_INDEPENDENT_METRICS_ENABLED默认false。默认只发送原契约records，独立序列保留本地取数及诊断，independentMetricsStatus=upstream_contract_pending。仅在上游正式确认相同字段及统计口径后置true并重启；此时将两个独立序列加入请求。不能现在开启尝试后就宣布已参与评分，Pydantic默认可能静默忽略未知字段。

缓存键已增加本次取数版本、血氧输入及开关，避免复用旧输入签名缓存。原评分单用户重算脚本保留。8项隔离测试通过，覆盖独立时间点、不制造分期、默认不发未知字段、明确开启时序列格式、已有接口失败无回退及缓存隔离。未进行真实上游消费验收，因此“HRV/血氧完整参与评分”尚未完成，受上游契约阻塞。
