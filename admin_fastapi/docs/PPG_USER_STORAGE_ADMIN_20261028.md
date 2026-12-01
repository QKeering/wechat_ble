# PPG按用户保存与后台展示 · 2026-10-28

正式产品范围：后端 E:/qkeer/code/wechat_ble/admin_fastapi；后台前端 E:/qkeer/code/wechat_ble/admin_frontend/znzh-frontend-admin。本次未修改小程序、封包APP、小轻1.0/2.0页面。

保存路径：通过登录授权、基本采样格式及时间窗校验后，25/50/100Hz等已接受采样率均保存到h5_ppg_source_capture。user_id只取登录用户，忽略客户端声明的用户ID。保存双PPG、三轴ACC、真实采样率、设备及固件、采集结束时刻和诊断信息。100Hz target_hz=100，不再遗漏本地保存；25Hz仍保留原始数据后另行转50Hz。原始记录先于上游调用提交，算法失败仍保留并标记upstream_failed；采集缺口被拒绝时保留并标记rejected。账号4真实提交也保存，评估结果标注demo，不调用实际算法。

范围限制：后台保存客户端实际提交的片段；小程序未上传的波形、筛除片段、历史漏存的100Hz数据不会自动补回。本功能不覆盖小程序本地尚未提交的采集。

后台：健康数据页顶部的PPG采集记录按钮，不依赖当天是否有健康汇总。支持用户ID过滤、分页、采集时间、设备、原始/目标采样率、点数、时长和算法状态；详情提供五个通道可缩放原始波形、结果及诊断、单条原始JSON下载。列表不返回波形数组。查询接口在现有/admin登录校验内；详情同时要求captureId及所属userId匹配，非该用户返回404。未添加公开下载或对外分享。

接口：GET /admin/user/healthData/ppgCaptures?userId=6&pageNum=1&pageSize=10；GET /admin/user/healthData/ppgCaptures/{captureId}?userId=6。

部署：先备份后端app/api/h5_xiaoqing.py、app/api/admin.py、app/services/ppg_sampling.py并按目录覆盖。app/main.py需保留initialize_ppg_sampling_schema启动调用（此前已包含），没有则同步当前main.py。保留之前的bioage_demo.py、bioage_display.py等依赖。重启Python项目；首次运行需建表权限，无需修改既有表结构。后台前端dist全部内容覆盖后台站点静态目录（不是/xiaoqing2/），刷新浏览器。

验收：非模拟账号分别提交25/50/100Hz片段，健康数据→PPG采集记录用相同userId过滤，核对原始点数、原始采样率、实际时长及波形。上游失败仍应有记录。其他userId列表不得混入该用户；详情传不匹配userId应404。账号4记录应标记模拟结果。

验证：45项后端回归通过，涵盖100Hz保留、用户隔离、列表不含波形、详情归属、失败留存、账号4实际采集留存及原有建档/展示；后台Vue生产构建通过。未部署、未连接线上数据库验收，浏览器真实账号操作待线上验证。

## 2026-10-29 账号4取消模拟

用户撤销固定36.5岁的模拟模式。bioage_demo.report_for现对全部账号返回None，保留模块仅兼容既有路由导入。账号4的overview/initialize/recalculate/ppg-assess/history恢复正常真实评估及bioage_display修正，新的采集按用户落库并记录真实评估状态。没有真实结果时不返回固定年龄。历史demo记录不删除、不伪装真实。部署仅需覆盖app/services/bioage_demo.py并重启后端；前提是既有真实评估和display模块已部署。45项回归测试通过，未部署。
