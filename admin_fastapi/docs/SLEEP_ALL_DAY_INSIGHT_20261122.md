# 全天睡眠识别、评分依据与近7天AI解读

目标：小程序前端 E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk；后端 E:/qkeer/code/wechat_ble/admin_fastapi。未修改封包App或其他小轻前端。

## 用户确认的规则

- 有效睡眠<=20分钟不展示，保留原始数据。
- >20分钟且<=120分钟为疑似小睡；用户确认后计入，否认后不计入。
- >120分钟为长睡眠，自动识别；白天同样适用。
- 按醒来日期归属；通过实际区间判断同次睡眠。

实现默认：已记录的清醒间隔<=60分钟可保留在同一次睡眠，清醒不计入睡眠；未知间隔>5分钟分开，未知不补为睡眠；单次最长24小时。上述间隔为产品分段参数，尚需结合真实佩戴样本验证。

后续按用户截图修正：21:00—次日11:00属于同一夜间归属窗口时，相邻已记录睡眠片段的未知间隔<=60分钟可归在同一睡眠区间，但缺失分钟仍不计入睡眠、仍影响评分覆盖率。夜间累计不足2小时标记为待补齐夜间片段，不逐段提示小睡确认。白天小睡仍需本人确认。未变化的白天候选继续兼容原确认指纹。

最新用户确认已取消上述夜间时钟窗口分支（识别版本 all-day-sleep-v3-continuity）：全天统一按分期、清醒与缺失间隔识别，间隔超过60分钟拆分；保留缺失分钟而不补算睡眠，单次最多24小时。短睡眠确认和长睡眠阈值不依赖起止钟点。醒来日期只用于展示归属，不是睡眠识别窗口。新增同一组区间平移到白天后识别结果一致的回归测试。

## 数据与一致性

新服务 app/services/sleep_sessions.py 从规范化分期区间识别全部会话，去重同类重叠，存在不同分期冲突时不自动采纳冲突区间。支持全天，不再只取21:00—11:00。

app/api/sleep_insight.py 优先使用 sleep_record 实际起止区间；未覆盖时读取 health_raw 相同设备相邻已记录边界，间隔必须<=5分钟，沿用规范化sleep_state。没有尾点延长或补齐未知区间。不从心率/静止推断睡眠。该输入仍是设备算法估计；不能仅靠时长识别未佩戴。

新增 sleep_episode_confirmation，联合主键 user_id + episode_id；启动时建立缺失表，不在数据同步事务内执行建表。记录变化导致指纹改变时要求重新确认。直接访问确认接口也校验本人、日期及当前候选。

睡眠概览、详情、分期、活动总结、睡眠期生命体征窗口、通用评分resolve_score及每日汇总已接入同一识别源。主图/总分对应当日醒来的最长长睡眠；新增全天面板另列其他长睡眠和已确认小睡，合计口径明确。活动总结的7天均值按有效记录日计算，不再复用当天时长；缺失日期不是0。

旧的手动小睡维护入口保留；其中<=20分钟记录也不展示。旧手工记录没有自动转成已确认分期会话，避免将不明来源的NAP枚举冒充已验证分期；全天面板的确认针对新识别候选。

## 评分依据

仍调用既有 /physicalHealth/sleepScore；提交当前主睡眠真实分段及同窗口血氧。无有效主睡眠/上游条件未满足时返回空分，不使用本地公式替代。展示主睡眠起止、有效睡眠、清醒、未知分钟和区间覆盖率，展示接口实际scoreBreakdown中的duration/deepRem/efficiency/wake/hrv/spo2；缺项不补数值。HRV不足或默认处理需明确说明，不代表实测正常。

原评分因素弹窗也展示实际分项得分，其余仍为参考指标。区间覆盖率不是整晚/全天同步完成率。

## AI

用户在新增面板点击“结合近7天记录，生成AI解读”后调用。范围仅当前登录账号、所选日及此前6天；不带昵称手机号或原始波形。提供原始数值、来源、分项、有效日数及缺项。先前6天少于3个有效记录日时不做稳定趋势结论；白天长睡眠不因时段被判差；覆盖率不足或评分不可用时只解释已记录部分。

展示已按最新要求精简：评分依据区仅展示评分接口的分项结果，不再展示区间/覆盖率说明；近7天记录仍作为AI输入，界面不再展开周表和均值，AI仅输出一个简短结论。按钮更名为“看看今天睡得怎么样”。

使用已有DashScope配置 dashscope_api_key / dashscope_chat_model / dashscope_compatible_url；AI未配置或调用失败时明确返回不可用。缓存按数据库、账号和证据快照隔离；不伪造AI结果。真实模型输出及真实设备识别准确率未在此次本地验证。

## 接口与文件

- GET /app/data/sleep/insight?day=YYYY-MM-DD。
- POST /app/data/sleep/insight/confirm?day=...，body: episode_id, confirmed。
- POST /app/data/sleep/insight/analyze?day=...。
- 后端新增：app/services/sleep_sessions.py、app/api/sleep_insight.py。
- 后端修改：app/main.py、app/api/app.py、app/services/health.py、app/services/sleep_algorithm_score.py。
- 前端新增：src/homeDetail/sleepPage/components/SleepInsight.vue。
- 前端修改：src/homeDetail/sleepPage/sleepPage.vue、components/sleepNap.vue、sleepFactors.ts。

先部署后端并重启，确认新表建立与AI配置，再上传小程序构建。没有改写历史原始数据或批量重算已保存的汇总；读接口可按新口径展示，旧汇总需按既有流程重算。

## 验证

31项目标测试通过：test_sleep_sessions、test_sleep_insight、test_sleep_algorithm_score、test_recalculate_sleep_score、test_sleep_temperature_detail。覆盖阈值、白天长睡眠、跨日归属、清醒/缺口、重复和冲突、确认及账号隔离、晚到数据、评分缓存失效、旧图表契约、AI未配置与按账号证据生成。AI与评分外部调用在测试中模拟；不等于线上验证。

scripts/verify-sleep-factors.mjs通过；小程序编译/产物包体检查通过。尚未部署或真机验收。宽范围额外回归 test_rw_sleep_raw_fallback 中有一个旧步数测试桩因_FakeRow缺少get失败，该失败不在新睡眠路径，本次未修改步数代码。
