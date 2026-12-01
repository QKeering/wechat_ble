# 五组独立测量测试（2026-11-02）

目标：微信小程序及 admin_fastapi；未上线，不含封包APP或小轻产品。

本轮后端更新（相对 E:/qkeer/code/wechat_ble/admin_fastapi）：
- app/api/metabolic.py
- app/services/metabolic_reference.py
- app/services/metabolic_client.py

必须先具备上一轮 main.py、profile_schema.py、app_auth.py、metabolic_business.py、metabolic_gateway.py 和配置等依赖；未部署上一轮时不能只更新本次三文件。

前端产物：E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk/dist/build/mp-weixin
入口：身体 → 代谢观察 → 五个独立测量按钮。

血脂四项、空腹血糖、尿酸：无需连接戒指或采集PPG，读取基础资料与真实身体测量时间。腰围可省略，保留上游默认假设标识。
血压、PPG血管年龄：进入相应采集页，点击开始，使用实际25/50/100Hz连续30–120秒PPG，不强制本次身高体重。
已有效代谢授权复用，本次点击保存五项用途授权快照，无二次弹窗。未知硬件参数不能伪造，可能导致本项无数值。
每组请求路径为 /metrics/{group}/assessments，独立幂等键，超时复用原请求；不会因为一组失败回滚其他已保存结果。

验证：五组分别检查上游路径、请求中仅携带所需输入、返回目标数量、用户归属、撤回及原请求重试。测试模块44次执行通过（含继承回归）；类型检查通过；小程序生产构建见本轮结果。

未使用真实戒指向线上上游计算，需部署后分别点击五项验证；记录评估编号、请求号和错误码，不发送原始波形或凭证。
