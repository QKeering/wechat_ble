# Android / Google Play 发布手册

适用工程：`smart-wearable-devices-sdk`（uni-app App-vue，包名 `com.qkeer.smartring`）。
最后更新：2026-12-06。发布前先跑 `npm run check:android-packaging`。

## 1. 必须先满足的硬性要求

| 项目 | 要求 | 当前状态 |
|---|---|---|
| targetSdkVersion | Google Play 自 2026-08-31 起：新应用/更新 `>= 36` | manifest 已显式设 36 |
| minSdkVersion | Play 自动保护要求 `>= 24`（低于 24 上传会被拒） | manifest 已显式设 24 |
| 64 位 | 必须包含 `arm64-v8a` | `abiFilters` 已含 arm64-v8a + armeabi-v7a |
| 16 KB page size | targetSdk >= 35 的应用需支持 16 KB 内存页 | **未验证**，必须检查 AAB 里的 `.so` 对齐 |
| 产物格式 | 新应用必须上传 **AAB**（Android App Bundle） | 需在 HBuilderX 云打包选择 AAB/Google Play 渠道，或离线打包 |
| 隐私政策 URL | Play 后台必填，公开可访问 | **缺失可用 URL**（见第 3 节） |
| 账号删除 URL | 支持账号创建的应用需提供网页端删除入口 | **缺失**（App 内已有注销入口） |
| 目标 API 行为 | Android 15/16 强制 edge-to-edge | 需真机回归（见第 6 节） |

> `targetSdkVersion` 在 `src/manifest.json` 的
> `app-plus.distribute.android.targetSdkVersion`。不要只依赖云打包默认值，
> DCloud 默认值可能远低于 Play 要求。

## 2. Play Console 与签名

1. Play Console 创建应用，包名固定 `com.qkeer.smartring`（上架后不可改）。
2. 启用 **Play App Signing**（推荐）。本地上传密钥可用仓库外的
   `qkeer-smartring.keystore`（别名 `qkeer-smartring`，密码在 `.keystore-password.txt`，
   两者都不入库；务必离线备份）。
3. 上传密钥只用于上传 AAB，Play 会用应用签名密钥重新签名。
4. **Android 版本号与 iOS 完全分开**：
   - Android 版本以 `smart-wearable-devices-sdk/android-version.json` 为准；
     `src/manifest.json` 的 `versionName/versionCode` 只服务于 iOS 出包。
   - `npm run build:app:android` 用 `android-version.json` 构建，并把版本写入
     `dist/build/app/manifest.json` 的 `version`（HBuilderX 云打包读取它）；
     同时记录 `lastBuiltVersionCode`，构建成功后推进下一个 versionCode。
   - 正常构建会自动避开上一次构建用过的号，所以 `--no-bump` 的本地验证产物
     即使上传过，后续正常构建也不会复用同一个 versionCode。
   - 本地重复构建用 `npm run build:app:android -- --no-bump`，不消耗版本号；
     上传前 `npm run check:android-dist` 会核对 dist 与 `lastBuiltVersionCode`。
   - 改 Android 版本名称：`npm run android:version -- set-name 1.0.4`；
     手动指定下一个版本号：`npm run android:version -- set-code 10100`；
     查看当前值：`npm run android:version`。
   - `android-version.json` 的改动要随发版提交，否则下次会重复使用同一个
     versionCode，被 Play 拒绝。
   - 号段从 10000 起，与 iOS（当前 `1.0.3 / 14`）彻底分开；本地验证产物是
     10001，首次正式出包会自动使用 10002（Play 允许号段不连续）。
   - 旧的 `dist/build/app-plus` 是历史工具链产物，构建脚本会自动删除，
     `check:android-dist` 也会拦截。

## 3. 隐私政策与账号删除页

Google Play 后台必填两个公开 URL，后端已在 `master` 实现（2026-12-08）：

1. **隐私政策 URL**：`https://sh.qkeering.com/app/privacy-policy`
   （`GET /app/privacy-policy`，无需登录，中英文）。
   - 内容优先读取 `sys_configuration.APP_STORE_PRIVACY`，未配置时使用内置的
     App/小程序通用政策；与小程序 `APP_SYSTEM_PRIVACY` 分开维护。
   - App 登录页的《隐私政策》通过 `scope=app` 读取同一个 `APP_STORE_PRIVACY`，
     与公开页保持一致；小程序端不带 scope。
   - 《用户协议》同理：App 端读 `APP_STORE_USER_AGREEMENT`，小程序端读
     `APP_SYSTEM_USER`。
2. **账号删除 URL**：`https://sh.qkeering.com/app/account-deletion`
   （`GET /app/account-deletion`，无需登录，中英文），说明 App 内注销路径
   （我的 → 个人信息 → 注销账号）、无法登录时的申请方式、15 个工作日处理
   时限与删除范围。

部署前需运营方提供并在后端 `.env` 配置：**运营方法定名称、联系邮箱**
（`APP_PUBLIC_OPERATOR_NAME`、`APP_PUBLIC_CONTACT_EMAIL`）；隐私政策正文可在
管理后台 `sys_configuration.APP_STORE_PRIVACY` 覆盖。`APP_STORE_PRIVACY` 只填
**正文**：公开页会自动加标题、运营方/联系信息和英文摘要，配置值里不要再放
`<h1>` 或第二段英文，否则页面重复。未配置邮箱时删除页会回退到「应用商店页面
公示的开发者联系方式」（不能用需要登录的 App 内反馈），Play 审核前必须配置真实
邮箱。

审核专用账号（固定验证码）与上述页面的运维说明见
`admin_fastapi/docs/APP_STORE_REVIEW_AND_DELETION_20261208.md`。注意固定码必须是
**6 位数字**、手机号必须是 **`1[3-9]` 开头的 11 位大陆号码**（App 登录页会先做
这两项校验），且必须使用专门号码。

## 4. 权限与 Play 政策

- `BLUETOOTH_SCAN` / `BLUETOOTH_CONNECT`：核心功能（连接智能戒指）。
- `ACCESS_FINE_LOCATION` / `ACCESS_COARSE_LOCATION`：因为 uni-app 云打包无法给
  `BLUETOOTH_SCAN` 加 `neverForLocation`（会与自动注入的同名声明冲突），
  Android 12+ 仍把 BLE 扫描视为可推导位置，必须保留定位权限和定位服务。
  - Play Console 需要完成 **Location permissions declaration**，说明用途是
    「发现并连接附近的智能戒指」，不用于定位、不采集位置、无后台定位。
  - Data safety 中不要勾选「收集位置」，但需如实说明 BLE 扫描与设备标识。
  - 若审核因此受阻，唯一彻底方案是离线打包，在 `AndroidManifest.xml` 给
    `BLUETOOTH_SCAN` 加 `android:usesPermissionFlags="neverForLocation"`，
    同时移除定位权限，并真机验证戒指广播不被过滤。
- 不使用后台定位、不使用前台服务；不要在 Play 声明 `FOREGROUND_SERVICE*`。
- 相机/相册：反馈图片、戒号识别；麦克风仅 Record 模块预留（语音页当前路由注释）。
  若不上线录音，应同时移除 Record 模块、iOS 麦克风文案和打包预检断言，减少审核面。
- 照片/视频权限：`READ_MEDIA_IMAGES` / `READ_MEDIA_VIDEO` /
  `READ_MEDIA_VISUAL_USER_SELECTED` 已通过 `excludePermissions` 强制移除（Play
  照片和视频权限政策）。注意：经典 uni-app 的 `uni.chooseImage` 和 `uni.chooseMedia`
  在 Android 13+ 都走 DCloud 自定义相册、都需要 `READ_MEDIA_IMAGES`，移除权限后相册
  必然选不了图；已接入官方插件 `uni-chooseSystemImage`（`uni-chooseSystemMedia`，
  系统 Photo Picker），由 `src/utils/systemImagePicker.ts` 在 Android App 分流
  （相册走插件、拍照走系统相机）。CLI 构建 UTS 插件依赖 dev 依赖
  `@dcloudio/uni-uts-v1`，缺失会直接构建失败。云打包后必须用
  `aapt dump permissions` 复核，并在 Android 13/14 真机回归头像、反馈附图、戒号识别选图。

## 5. Data safety / 健康数据

Play Console 的 Data safety 必须如实填写（建议先与产品/法务核对）：

- 收集：手机号、账号标识、设备信息（MAC/型号/固件）、健康与健身数据
  （心率、血氧、体温、睡眠、活动）、诊断日志（BLE 调试日志）。
- 用途：账号登录、设备连接、健康数据展示与同步、故障排查。
- 是否共享：如仅用于自身服务，选择「不共享」；第三方 SDK 需逐个核对。
- 传输加密：HTTPS（App 接口为 `https://sh.qkeering.com`）；BLE 为本地链路。
- 删除机制：App 内注销账号 + 第 3 节的网页删除入口。

健康类应用还需完成 Play 的 Health apps declaration；健康数据不得用于广告。

## 6. Android 15/16（edge-to-edge）回归清单

targetSdk 36 会强制 edge-to-edge，状态栏/导航栏不再自动留白。真机（Android 15/16）
至少回归：

- 首页/健康/我的 tab：底部 tabBar 是否被系统导航条遮挡；自定义页头是否压状态栏。
- 经期详情/问卷：底部固定按钮、编辑弹窗（滚动 + 键盘）、安全区留白。
- 连接设备页、OTA 页、在线反馈页：底部按钮与输入框（键盘弹起）。
- V13 页头 `V13Header`、`uv-navbar`、`uv-status-bar` 的标题位置。
- 弹窗/遮罩层：`uv-popup` 底部弹层是否被导航条遮挡。
- canvas/图表：经期圆环、睡眠/生命体征图表是否正常绘制。

若出现遮挡，优先用 `uni.getWindowInfo().safeAreaInsets` / `env(safe-area-inset-*)`
补 padding，而不是关闭 edge-to-edge（target 36 已无法通过 opt-out 关闭）。

## 7. 16 KB page size 验证

DCloud 引擎与第三方 `.so` 必须按 16 KB 对齐，否则 Android 15+ 设备可能无法安装/启动。
出 AAB 后执行（需 Android SDK build-tools）：

```bash
# 1) AAB 转 APK（bundletool）
bundletool build-apks --bundle=app-release.aab --output=app.apks --mode=universal
unzip -o app.apks universal.apk

# 2) 检查 zip 对齐（-P 16）
zipalign -c -P 16 -v 4 universal.apk

# 3) 检查原生库 LOAD 段对齐（应为 0x4000）
unzip -o universal.apk 'lib/*/*.so' -d native-libs
find native-libs -name '*.so' -exec readelf -l {} \; | grep -E 'LOAD|Align'
```

任一处不是 16 KB 对齐，需要升级 HBuilderX/DCloud 基座或替换不兼容的第三方 SDK。

## 8. 出包流程

1. `npm run type-check && npm run i18n:check && npm run check:android-packaging`
2. `npm run build:app:android`（会自动再跑一遍预检；打印本次 Android 版本；成功后 versionCode 自动 +1）
3. 上传前执行 `npm run check:android-dist`，确认 `dist/build/app` 的
   versionName/versionCode 属于 Android 版本（防止误传 iOS 版本或过期产物）。
4. HBuilderX 导入 `dist/build/app`，发行 → 原生 App-云打包：
   - 脚本已把 `unpackage/res/icons` 复制到 `dist/build/app/unpackage/res`；
     不要在 HBuilderX 里直接打开工程根目录替代 dist，否则版本号又会回到 iOS 的 14。
   - 若 HBuilderX 报 `plus.distribute.icons.android.* 文件不存在`，说明 dist 不是
     用当前脚本构建的，重新执行第 2 步，不要手动改图标路径。
   - 确认打包界面的版本名称/版本号与第 2 步打印的一致（dist manifest 已写入）。
   - 选择 Google Play / AAB 渠道（没有该选项时升级 HBuilderX；4.87 已支持较新 targetSdk）。
   - 使用上传密钥 `qkeer-smartring.keystore`（别名、密码见本地文件）。
   - 确认打包参数里 `targetSdkVersion=36`、`minSdkVersion=24`、`arm64-v8a`。
5. 解包/`aapt dump badging` 核对：
   - `targetSdkVersion='36'`
   - `sdkVersion='24'`（Play 自动保护要求 >= 24，低于会被拒收）
   - `native-code: 'arm64-v8a' 'armeabi-v7a'`
   - 权限清单与 manifest 一致
   - 路由表不含 `bleCommandDebug`
6. 内测轨道上传 AAB → 真机回归（BLE 搜索/连接/测量/历史同步/OTA/查找/解绑 + 第 6 节 UI）。
7. 正式轨道发布。

## 9. 已知限制（不阻塞上架，但需产品知情）

- Android 没有前台服务：切后台/锁屏后 JS 定时器可能冻结，OTA、测量、历史同步
  不保证后台完成；回前台由 `App.vue` 的恢复逻辑补偿。
- tabBar 原生分隔线只能设为 `white`（实际编译为 `rgba(255,255,255,0.4)`），
  无法完全去掉；要彻底无线需自定义 tabBar。
- BLE 写回调在部分 Android 基座可能丢失；SDK 已有 JS 超时与幂等命令兜底，
  但破坏性命令（删除全部数据、恢复出厂）仍不能靠回包推断是否执行。
