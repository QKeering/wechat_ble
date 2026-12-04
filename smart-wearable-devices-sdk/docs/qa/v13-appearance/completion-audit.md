# V13 外观模板验收

范围：正式微信小程序 `E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk`，参照 PM V13 的视觉与数据展示规范；按用户后续限定仅保留「今日、身体、我的」，小轻及其计划、提醒、日记数据服务不在本次改造范围。

| 要求 | 当前证据 | 结论 |
| --- | --- | --- |
| 与经典版共存，原版默认 | preferences/useAppearance；verify-appearance；原生保存/经典回退 | 通过 |
| 我的菜单选择并持久化 | 两套我的入口、appearance页；原生读回唯一外观键 | 通过 |
| 三个原生Tab | pages.json保持三项；V13动态名称/首页图标；模拟器画面 | 通过 |
| V13首页、身体、我的视觉 | PM原湖面及令牌；390/320离线截图；原生首页/外观页 | 通过 |
| 身体记录/趋势与7晚回顾 | V13SleepReview；verify-sleep-review；浏览器行选择；原生日期交接 | 通过 |
| 睡眠总量、时间带、夜间信号 | V13SleepRecord/sleepBand；明确分段/缺失测试；原生10月24日详情 | 通过 |
| 活动事实、自定目标、明细入口 | V13Activity；浏览器目标入口/展开；原生历史日期 | 通过 |
| 习惯报告与返回状态 | V13HabitReport；身体组件保持挂载；原生返回后仍为10月24日趋势 | 通过 |
| 保留原有功能 | 原生经典回退；设备/目标/关怀/指南/周期原入口与原处理函数保留 | 通过 |
| 数据与目标正确、缺测不补零 | verify-body-records、verify-sleep-factors、verify-sleep-review | 通过 |
| 历史日期不变成今天 | 身体索引3；睡眠页接受自选索引；原生组件date断言 | 通过 |
| 小屏无横向溢出，点击可完成 | verify-appearance-browser，390/320，浏览器零错误 | 通过 |
| 模板切回和重新进入 | native-classic-rollback/native-v13-final-selection/native-v13-relaunch | 通过 |
| 类型与编译，主包小于2MiB | type-check、build:mp-weixin、verify:mp-weixin-artifact；63fd6ef构建2000458字节 | 通过 |
| 日历不被原生底栏遮挡，离开恢复 | 2026-10-25原生无遮挡截图复核：打开日历无底栏遮挡；离开返回后三个Tab恢复，仍保留10月24日趋势 | 通过 |

原生测试使用用户授权的开发者工具。组件公开事件测试与浏览器指针测试相互补充；不能把CLI成功当成物理触控或完整视觉通过。测试不写凭据或健康记录；临时mock在finally恢复。

物理手机、BLE硬件、不同微信渲染器为上线前回归；本次没有修改BLE协议、上传体验版或发布小程序。GitHub远端推送仍等待本机认证，当前代码提交不代表上线。

