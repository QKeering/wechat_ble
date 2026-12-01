# M29全量历史调试自锁修复

目标正式小程序E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk。
线上诊断显示historyAll先由bleCommandDebug.runCommand取得90秒外层锁，随后readLocalData的runWithReady等待该锁，36秒超时；锁会话与等待会话相同。普通历史读取有完成记录，不能由本次错误推断设备不支持全量。

修改src/pagesA/mines/bleCommandDebug.vue：historyAll初次和断连重试不预先领取外层锁，历史SDK自行管理互斥；其他调试命令锁不变。不强制释放仍在读取的数据，不修改协议或后端，不删除历史数据。

验证tests/legacy-history-debug-self-lock.test.mjs通过初次/重试及其他命令保留锁分支；小程序编译通过。未真机验证读取结果，未上传/发布。需更新小程序后在该设备复测全量历史，核对命令真正发送及数据返回；该调试按钮skipUpload=true，本身不上传健康数据，不能用其返回证明正式入库同步完成。
