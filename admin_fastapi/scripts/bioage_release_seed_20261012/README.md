# 生物年龄发布测试数据一次性注入包

目标：为 QKeer 测试账号 `user_id=4` 生成 **36.0 岁**、`user_id=6` 生成 **41.0 岁**的生物年龄模拟报告，供线上发布验收。

## 为什么不是 MySQL INSERT

小轻当前从 RingFM Research 的 `/api/app-bioage-v1` 读取报告。该服务使用独立 PostgreSQL、不可变快照、授权记录及 PDF 生成流程；QKeer MySQL 中直接插入数字不会被接口读取，也会绕过用户归属和撤回机制。因此本包只使用官方服务端 API，并明确写入 `data_kind=synthetic`。

## 发布配置

在 QKeer 后端生产环境配置真实值，不要写进脚本或提交仓库：

```text
BIOAGE_BASE_URL=https://www.qkeering.com/research
BIOAGE_BASIC_USERNAME=...
BIOAGE_BASIC_PASSWORD=...
BIOAGE_USER_HASH_SECRET=...
BIOAGE_SYNTHETIC_TEST_USER_IDS=4,6
```

`BIOAGE_USER_HASH_SECRET` 必须与 QKeer 线上后端完全相同。测试账号通过允许名单读取 `synthetic`；其他用户始终读取 `real`。

## 执行

将本目录放在后端的 `scripts/` 下。脚本会自动读取后端根目录现有的 `.env`，不会打印 Basic 密码或映射密钥。然后执行：

```powershell
python seed_bioage_test_users.py dry-run
python seed_bioage_test_users.py seed
python seed_bioage_test_users.py verify
```

脚本使用固定幂等键，重复执行不会重复生成相同候选报告。`seed` 以线上权威算法结果为准，在合理白细胞范围内对模拟快照进行二分校准；达到一位小数 36.0/41.0 后停止。`verify` 会检查用户归属、数据类型、方法、状态和最终年龄；结果不符合目标时返回非零状态，禁止继续发布。

## 回滚

仅删除这两个用户的 `synthetic` 数据，不影响真实数据：

```powershell
python seed_bioage_test_users.py rollback --confirm DELETE-SYNTHETIC-USERS-4-6
```

回滚后同时从生产环境删除 `BIOAGE_SYNTHETIC_TEST_USER_IDS` 或将其留空，并重启 QKeer 后端。

## 上线验收

1. 重启 QKeer FastAPI 后端。
2. 分别以小程序用户 4、6 获取新的 H5 ticket 进入小轻。
3. 用户 4 页面显示 `36.0 岁`，用户 6 显示 `41.0 岁`。
4. 页面仍应标识为演示/模拟数据，不得作为真实医学结果传播。
5. 验证报告解读、PDF、跨用户报告拒绝访问及回滚流程。
