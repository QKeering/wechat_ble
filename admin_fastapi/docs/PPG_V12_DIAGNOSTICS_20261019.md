# 小轻2.0 PPG 1.2诊断适配

目标：业务后端 `E:/qkeer/code/wechat_ble/admin_fastapi`。依据用户提供 `APP_BIOAGE_V1_DELIVERY(2).zip`、`APP_PPG_DEBUG_FIX_20261019.html`。

本补丁在已部署建档／报告修复基础上应用，仅更新 h5_xiaoqing.py、bioage_client.py，并新增 scripts/diagnose_ppg_v12.py。不覆盖生活报告MySQL1412修复文件。

## 更新

- 返回 `ppgQuality`、`ppgSelection`、`ppgPolicy`、`ppgWindow`、`realOutputEnabled`；逐段诊断按OpenAPI字段裁剪，不输出原始samples。
- 整体以 `ppgStatus` 判断，旧记录的hardware排除标记不覆盖新合格结果；research_only不再等同关闭真实输出。
- 增加quality_insufficient、device_validation_required、disabled、no_ppg提示；硬件缺项显示实际missing_fields。
- sampledAt优先取选中组latest_window_end，避免把较老合格窗口误当成最新采集。
- 新增 GET `/h5/xiaoqing/bioage/capabilities`（同样有 `/app/h5/...` 别名），继续验证当前登录身份。
- PPG提交及重新评估日志增加 `PPG diagnostic` 和逐段 `PPG window diagnostic`，不记录波形或凭据。
- 保留此前 adc_counts、样本数推导窗口的修复。两路525 nm、positive按用户此前明确指定保留，仍属于临时参数，非硬件确认事实；本次不自动改写旧上游记录。

## 部署与测试

1. 备份服务器当前两个同名后端文件，把本补丁解压合并至 `/www/wwwroot/sh.qkeering.com`。
2. 重启宝塔原Python后端。小程序及H5无需重新编译。
3. 在项目虚拟环境和后端根目录运行：

```bash
python -m scripts.diagnose_ppg_v12 --env-file /www/server/python_project/vhost/env/sh_qkeering_com.env
```

脚本安全读取dotenv，不要执行shell source。先确认 processingVersion=ppg-age-research-1.2、perWindowDiagnostics=true；不符合则停止复算。配置缺失则使用宝塔实际运行服务的环境文件，禁止贴出文件全文。

4. 对日志中已存在且已授权的业务用户6复算一次：

```bash
python -m scripts.diagnose_ppg_v12 --env-file /www/server/python_project/vhost/env/sh_qkeering_com.env --user-id 6 --recalculate --request-key ppg-v12-check-20261019-01
```

该命令会POST真实分区的空observations，以服务器原用户映射复算已有波形，不创建授权或修改资料。输出评估ID、整体状态、允许展示的value、逐段quality、selection、policy、window，并核对latest评估ID。对同一次操作重试时保持原request-key；再次主动复算时换新key。脚本等待上游最长至少120秒。

可直接在H5点击原“检查最新状态”触发重新评估，再查看服务器新增诊断日志。GET latest本身不计算。

## 本地验证与限度

34项后端测试通过，包括旧硬件缺项不压制成功结果、整体状态优先、research_only提示纠正、选中组时间、诊断裁剪及capabilities字段映射。
本地上游服务凭据缺失，未调用真实capabilities或复算用户6；实际版本、波形质量和年龄值仍待服务器测试。525 nm和positive未取得硬件依据，出数也不代表参数真实性及设备有效性已验证。
