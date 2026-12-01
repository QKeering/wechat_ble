# 睡眠血氧正式契约重新接入

依据APP字段说明.md及APP睡眠评分血氧接入包_20261112.zip，版本sleep-v2-spo2-20261112。只修改正式后端，未部署未重算真实用户。

## 部署
上传app/api/app.py、app/core/config.py、app/services/sleep_algorithm_score.py，保留上一轮已部署app/services/health.py统一评分实现。新增配置SLEEP_SCORE_BASE_URL=https://www.qkeering.com/api（代码默认也是此地址），睡眠评分独立走www HTTPS，不能填api.qkeering.com。OTHER_API_BASE_URL保留其他算法原配置，不受新配置影响。旧SLEEP_SCORE_INDEPENDENT_METRICS_ENABLED不再控制此次血氧发送，不用开启它；绝不发送未经支持的hrvRecords。无数据库迁移或新增依赖。导入检查后宝塔重启。

## 请求
沿用records中ts（Unix秒）、sleepType（清醒0浅睡1深睡2 REM3）、同刻真实HRV与活动值。新增独立spo2Records，取完整夜间窗口中真实时间戳血氧，不与分期同频插值，不用均值替代。原生有效值50..100均保留，不能旧筛选70下限丢弃低氧；0保留为valid:false中断，错误单位/非有限值以null/valid:false标记中断，不补正常值。源库NULL若只是其他指标行缺列值，不制造一次血氧测量。当前源表没有统一测量质量字段，不能假装已通过佩戴质量验证。有效范围内点按源数据提交valid:true，仅代表未发现格式无效。

血氧不在本地过滤清醒或分期缺口，由上游根据真实分期窗口处理。请求不发送内部hrvRecords；HRV仍只能放records[].hrv，同一真实秒时间戳合并，不最近邻、不复制。账号362那15条独立HRV不保证会参与，仍需按hrvCoverage/hrvDegraded判断；此次包没有新增独立HRV支持。

## 返回与留档
algorithm字段保留algorithmVersion、scoreBreakdown、spo2、hrvCoverage、hrvDegraded、dataQuality、interpretation。metricCoverage是APP找到的点数，不是上游实际使用数；以spo2.assessed/validSamples/coverage为准。缺失血氧默认5分不是实际评估正常。缺少连续点对eventAnalysisAvailable=false时不得把代理null显示为0或解读为无事件。

既有logs/algorithm_calls.log会记录sleepOverview上下文用户、日期、callId、请求及完整response（含版本及分项），用于留档和定位，文件含健康信息须按原生产私有日志权限保管，不在前端暴露原始日志。health_daily_summary只保存总分；本次未新增数据库分项列，需分项时由API algorithm返回，不能把旧数据库分数当成新版本结果。新缓存版本与血氧数据签名会使旧缓存失效。单用户重算脚本输出元数据同样保留这些分项。

## 验证
10项本地隔离测试通过；包含请求字段、不发hrvRecords、低氧和中断保留、真实同刻HRV、不伪造分期、失败无回退、缓存隔离和元数据保留。使用包内合成样例真实联调正式HTTPS：正常98（spo2=5，assessed=true）、下降96（spo2=3，assessed=true）、错误单位422。未发送任何真实客户数据。新版score由上游计算，未修改其医学阈值。

## 运维验收
部署重启后再执行python scripts/recalculate_sleep_score.py --user-id 362 --date 2026-11-12 --apply；该命令会发送该用户真实评分数据到已确认的算法服务并更新当天总分，应由已获授权操作人员执行。核对algorithmVersion=sleep-v2-spo2-20261112、spo2.provided、receivedSamples、validSamples、assessed和coverage，不以分数是否变化判断接入成功。

回滚需成套回退以上三文件并重启；不能仅替换服务模块而保留旧app.py。上游继续兼容旧records请求，但回滚后旧分数不代表含血氧实测。
