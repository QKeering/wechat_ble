# 小轻2.0 PPG 上游建档修复 · 2026-10-19

目标：小轻2.0 H5 `E:/qkeer/code/xiaoqing2`；业务后端 `E:/qkeer/code/wechat_ble/admin_fastapi`。
依据用户提供的 APP_USER_PROFILE_ONBOARDING_20261019 交付包。本次没有修改小轻1.0、小程序、封包App或后台前端。

## 修复行为

- 原先只写本地授权，首次上游建档与波形上传共用一个事务；测量校验失败可使整个建档回滚。
- 授权确认后，后端先 POST `/api/app-bioage-v1/assessments`，`observations=[]`。只发送允许的 profile 字段和实际授权，不发送身高、体重等额外字段。
- H5重新进入时，通过独立 POST `/h5/xiaoqing/bioage/initialize` 补齐初始化；GET consent 本身不执行上游写操作。PPG提交与重新评估也先验证初始化成功。
- 校验 completed、用户、real 分区、assessment_id 和 profile_version 后才标记 ready。年龄可以为空，ready不表示已算出年龄。
- `h5_bioage_onboarding` 自动建表，保存冻结请求、请求哈希、幂等键、尝试次数与结果。服务租户、假名、分区及授权修订共同确定任务。同意时间不随重试变化；成功后不重复POST。
- 同一任务跨进程通过MySQL行锁串行，超时/进程中断由上游幂等键保证重放。暂时错误最多请求5次，资料/授权/映射冲突停止自动重试。再次进入或点击重试触发一次尝试，没有后台无限轮询建档。
- 波形提交省略 profile/consent，使用独立测量键，失败不会撤销已完成的初始化。测量422继续明确返回错误。
- 新版授权文本明确基础年龄计算、结果返回及存储用途，不含模型训练；旧1.0授权不能补推这些用途，需要用户在H5重新确认一次。保留原稳定HMAC用户映射和服务身份。

## 部署和验收

1. 将后端包中的 app、scripts、docs 合并到对应后端根目录，保留服务器现有配置。需允许创建 `h5_bioage_onboarding` 表。
2. 沿用服务器 RingFM 服务凭据，确认 `BIOAGE_BASE_URL=https://www.qkeering.com/research`、`BIOAGE_BASIC_USERNAME`、`BIOAGE_BASIC_PASSWORD`、`BIOAGE_USER_HASH_SECRET`。不要更换既有用户名或HMAC映射密钥。重启现有业务后端服务。
3. 将H5包内容部署到原 `/xiaoqing2/` 静态目录；包含新的授权说明和初始化调用，前后端应配套部署。
4. 用本人真实账号进入抗衰页，资料完整后主动确认新版用途。预期日志 `BioAge initialize completed ... status=200`，随后overview/latest可读。初始化时PPG年龄为空正常。
5. 完成真实检测，确认是先初始化后测量；测量失败应显示具体错误，不得伪装成计算中。硬件波长、波形方向及模型可展示状态仍按原规则判断。

本地环境上游凭据未配置，本次没有运行云端真实账号建档、批量补建、真机采集或部署。附件中的verification为交付方证据，未当成本次实测。

## 已有用户补建

从业务后端根目录运行 `python -m scripts.backfill_bioage_onboarding`，默认只盘点，最多100人。显式 `--execute` 才提交；`--after-id`、`--limit` 控制分页。标准输出只含计数和nextCursor。ready任务存库，重复运行不重复开户；需重试失败项时从原游标重跑，不跳过失败页。

缺资料计入waiting_profile、未同意新版用途计入waiting_consent，停用/删除用户跳过。脚本不伪造资料、不代替用户同意、不撤回授权。心理及代谢用途属于独立模块，本次不扩展授权或自动开户。

## 验证

- 19项后端单元/路由回归测试通过：空输入建档、年龄为空不重复开户、超时跨会话原内容重试、资料检查、旧授权阻断、授权时间稳定、冲突停止、用户/分区校验、测量失败隔离、路由调用顺序。
- H5 `npm run build:xiaoqing2` 通过，28个受保护运行时文件完整性检查通过；`npm run test:sites` 4项通过。
- 发布仍需服务器与本人账号端到端验收；以上本地检查不代表云端已接通。
