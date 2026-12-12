# Google Play 上架资料准备包（QKeer 智能戒指）

适用工程：`smart-wearable-devices-sdk`（uni-app，Android 包名 `com.qkeer.smartring`）。
配套文档：`docs/ANDROID_PLAY_RELEASE_RUNBOOK.md`（出包/签名/16 KB 校验）。
最后更新：2026-12-11。

> 用法：按本文逐项准备，每节末尾有勾选框。带 **⚠** 的是当前已知阻塞项或高风险项，
> 提交审核前必须处理。

---

## 0. 基本信息（先定下来，后面所有资料都依赖）

| 项目 | 值 | 备注 |
|---|---|---|
| 包名（applicationId） | `com.qkeer.smartring` | Play 创建应用后永久不可改 |
| 商店应用名称 | 建议 `QKeer`（≤30 字符） | 可与 manifest 的 `qkeer-ring` 不同 |
| 默认语言 | 建议 `English (US)` 或 `中文（简体）` | 建议英文，审核员和海外用户可读；再补中文 |
| 应用类型 | App（非 Game） | |
| 收费模式 | 免费 | 改为免费后不可回退为付费 |
| 分类 | Health & Fitness（健康健美） | 不要选 Medical |
| 开发者联系邮箱 | ⚠ 待运营提供 | 与后端 `APP_PUBLIC_CONTACT_EMAIL` 保持一致 |
| 隐私政策 URL | `https://sh.qkeering.com/app/privacy-policy` | ⚠ 当前仍返回 501，必须部署后再提交 |
| 账号删除 URL | `https://sh.qkeering.com/app/account-deletion` | ⚠ 同上，当前 501 |
| 审核账号 | ⚠ 待配置 | 见 3.2，生产 `.env` 三项：`APP_REVIEW_LOGIN_ENABLED/PHONE/CODE` |

- [ ] 以上信息已确认并记录

---

## 1. 商店资料（Store listing）

### 1.1 文案

**应用名称（≤30 字符）**
- 中文：`QKeer 智能戒指`
- 英文：`QKeer Smart Ring`

**简短说明（≤80 字符）**

- 中文（约 30 字）：
  > 连接 QKeer 智能戒指，查看心率、血氧、体温、睡眠与活动数据。
- 英文：
  > Pair your QKeer smart ring to track heart rate, SpO2, temperature, sleep and activity.

**完整说明（≤4000 字符）草稿**

> QKeer 是 QKeer 智能戒指的配套应用。佩戴戒指并完成蓝牙连接后，可在手机中查看戒指采集的健康与生活数据。
>
> 主要功能：
> • 戒指连接与设备管理：搜索、配对、绑定、解绑、查找戒指、OTA 固件升级
> • 健康指标：心率、血氧、心率变异性（HRV）、皮肤温度
> • 睡眠：睡眠分期、时长、评分与趋势
> • 活动：步数、活动强度、站立与热量
> • 趋势与回顾：按日/周查看历史数据与变化
> • 女性健康与家人关怀（可选功能，需单独授权）
> • 中 / 繁 / 英界面，可跟随系统语言
>
> 隐私与权限：
> • 蓝牙（附近设备）权限仅用于发现并连接附近的智能戒指。
> • Android 12 以下及部分机型扫描蓝牙时需要定位权限；本应用不采集、不上传、不共享任何位置信息，也不使用后台定位。拒绝定位权限只影响戒指搜索。
> • 相机/相册仅在你主动提交问题反馈或进行戒号识别时使用。
> • 健康数据不会用于广告，应用内不含第三方广告。
>
> 账号与数据：
> • 可在应用内「我的 → 个人信息 → 注销账号」注销账号；也可通过
>   https://sh.qkeering.com/app/account-deletion 提交删除申请。
> • 隐私政策：https://sh.qkeering.com/app/privacy-policy
>
> 说明：本应用用于日常健康与生活方式参考，不用于医疗诊断、治疗或用药决策。如身体不适，请咨询专业医生。

**完整说明（英文版，可直接用于默认语言为 English (US) 的商店页）**

> QKeer is the companion app for the QKeer smart ring. After pairing the ring over Bluetooth, you can view the health and lifestyle data collected by the ring on your phone.
>
> Key features:
> • Ring connection and device management: scan, pair, bind, unbind, find my ring and OTA firmware updates
> • Health metrics: heart rate, blood oxygen (SpO2), heart rate variability (HRV) and skin temperature
> • Sleep: sleep stages, duration, score and trends
> • Activity: steps, activity intensity, standing time and calories
> • Trends and reviews: daily and weekly history
> • Women's health and family care (optional features that require separate authorization)
> • Simplified Chinese, Traditional Chinese and English UI that follows the system language
>
> Privacy and permissions:
> • Bluetooth (Nearby devices) is used only to discover and connect nearby QKeer rings.
> • On Android 12 and below, and on some devices, scanning for Bluetooth devices requires location permission. The app does not collect, upload or share location data and does not use background location. Denying location permission only affects ring discovery.
> • Camera and photo library are used only when you choose to attach photos to a problem report or use ring-size recognition.
> • Health data is never used for advertising, and the app contains no third-party ads.
>
> Account and data:
> • You can delete your account in the app (Me → Profile → Delete account) or request deletion at https://sh.qkeering.com/app/account-deletion.
> • Privacy Policy: https://sh.qkeering.com/app/privacy-policy
>
> Note: This app is intended for general wellness and lifestyle reference only. It is not intended for medical diagnosis, treatment or medication decisions. If you feel unwell, please consult a healthcare professional.

英文版建议人工校对一遍术语（SpO2、HRV、ring-size recognition 等），不要机翻直出。

- [ ] 中文文案完成
- [ ] 英文文案完成

### 1.2 图标 / 特色图片

| 素材 | 规格 | 要求 |
|---|---|---|
| 应用图标 | 512×512 px，32-bit PNG，≤1 MB | 正方形、不要自带圆角/阴影/透明留白；Play 会统一裁切 |
| 特色图片（Feature graphic） | 1024×500 px，JPEG/24-bit PNG，无 alpha | 必须上传；不要放关键文字在边缘，可能被裁切 |
| 宣传视频（可选） | YouTube 链接 | 非必填，与 2 节的操作演示不是一回事 |

- [ ] 512×512 图标
- [ ] 1024×500 特色图片

### 1.3 手机截图（2–8 张，必填）

规格：
- 每边 320–3840 px，长边不超过短边 2 倍（1:1 ~ 2:1）
- JPEG 或 24-bit PNG，**无 alpha 透明**
- 建议 1080×1920（9:16）竖屏；单张 ≤8 MB
- 必须是**真实 App 界面**，不要套虚假手机外框、不要伪造功能、不要出现排名/诱导下载字样

建议顺序（8 张）：
1. 今日 / 首页（戒指连接状态、睡眠与活动概览）
2. 心率详情（实时或当日曲线）
3. 血氧 / 体温 / HRV 指标页
4. 睡眠详情（分期图 + 评分）
5. 活动 / 运动详情（步数、热量、强度）
6. 设备连接 / 戒指管理（搜索、绑定、电量、固件）
7. 家人关怀或女性健康（可选功能展示）
8. 我的 / 设置（语言切换、隐私、注销入口）

注意：
- 截图语言与应用默认商店语言一致（英文商店用英文界面，中文商店用中文界面）
- 不要出现真实手机号、真实 MAC 完整地址、调试入口、测试数据、「内部测试」字样
- 如不上架平板，**不要上传平板截图**；同时在 Play「支持的设备」里排除平板，避免审核质疑大屏适配

- [ ] 手机截图 2–8 张（英文）
- [ ] 手机截图 2–8 张（中文，如做中文商店页）

---

## 2. 操作演示视频

### 2.1 什么时候需要

Google Play **没有统一的“上传演示视频”入口**，多数应用不需要。以下情况会被要求或建议提供：

| 场景 | 是否必须 | 说明 |
|---|---|---|
| 声明**后台定位** | 必须 | Play 的 Location Permissions Declaration 要求视频，且视频里必须出现 prominent disclosure 和后台使用演示。**本应用不使用后台定位，不适用** |
| 声明前台服务（`FOREGROUND_SERVICE*`） | 必须 | 本应用未使用，不适用 |
| 审核员无法在无硬件情况下体验核心功能 | 建议提供 | 本应用依赖智能戒指，审核大概率需要视频或详细说明 |
| 审核被拒「功能无法验证 / functionality not demonstrated」 | 必须补交 | 回复审核邮件时提供链接 |

放置位置：
- Play Console → App content → **App access**：在登录说明里附上视频链接
- 敏感权限声明表单（如位置权限）如果出现视频字段，填同一链接
- 审核邮件要求时，直接回复链接

### 2.2 视频内容（建议 2–3 分钟，竖屏录屏 + 戒指实物入镜）

| 时间 | 内容 | 要点 |
|---|---|---|
| 0:00–0:10 | 片头 | 应用名 QKeer、版本号、测试机型与 Android 版本、戒指实物出镜 |
| 0:10–0:30 | 登录 | 用**审核专用手机号**登录，展示固定验证码输入、勾选协议；说明无需点击「获取验证码」 |
| 0:30–0:55 | 权限 | 点击「连接戒指」触发附近设备/蓝牙权限弹窗；如系统弹定位权限，明确展示并配字幕说明：仅用于 BLE 扫描，不采集位置、无后台定位 |
| 0:55–1:25 | 连接与绑定 | 搜索到戒指 → 选择设备 → 建立连接 → 绑定成功；展示设备信息（MAC 打码） |
| 1:25–2:05 | 核心功能 | 心率测量全过程（点击测量 → 等待 → 显示结果）；血氧/体温；睡眠与活动数据同步后的图表 |
| 2:05–2:25 | 设备管理 | 查找戒指（戒指振动/亮灯）、电量与固件信息；可演示解绑（可选） |
| 2:25–2:45 | 账号与隐私 | 我的 → 个人信息 → 注销账号（展示二次确认弹窗后取消，不要真的注销）；打开隐私政策/用户协议；演示中/繁/英语言切换 |
| 2:45–3:00 | 结尾 | 字幕：审核账号、固定验证码、无戒指时可查看的功能范围、联系邮箱 |

硬性要求：
- 视频必须**公开可访问**：用 YouTube「不公开（Unlisted）」或 Google Drive「知道链接的人可查看」，**不能用 Private / 需登录**
- 不要剪辑掉权限弹窗、登录步骤或任何关键确认框；审核员要看到真实完整流程
- 分辨率建议 1080×1920，画面清晰可读；无个人隐私信息
- 建议配英文字幕（审核员未必读中文）；口播可选
- 提交前用无痕窗口打开链接验证一次

### 2.3 建议同时准备的文字说明（填在 App access）

> 1. 打开 App，输入手机号 `<审核手机号>`，输入固定验证码 `<6 位固定码>`，勾选用户协议后登录（无需点击“获取验证码”）。
> 2. 核心功能需要 QKeer 智能戒指真机：进入「连接戒指」，允许附近设备/蓝牙权限后搜索并连接戒指。
> 3. 如审核环境没有戒指，可跳过绑定，查看历史数据、设置、隐私政策、语言切换与账号删除流程。
> 4. 操作演示视频：`<视频链接>`
> 5. 请勿在审核账号内执行「注销账号」，否则该账号会失效。

英文版（Play Console 是英文界面时直接填这段）：

> 1. Open the app. Enter phone number `<review phone>` and the fixed verification code `<6-digit code>`, accept the user agreement, then sign in. You do not need to tap "Get code".
> 2. Core features require a physical QKeer smart ring: open "Connect ring", allow the Nearby devices / Bluetooth permission, then scan for and connect to the ring.
> 3. If no ring is available, you can skip pairing and review history, settings, the privacy policy, language switching and the account deletion flow.
> 4. Demo video: `<video link>`
> 5. Please do not use "Delete account" with the review account, or the account will become unusable.

- [ ] 演示视频录制完成
- [ ] 视频链接可公开访问（无痕验证）
- [ ] App access 说明写好

---

## 3. App content 逐项（Play Console → Policy → App content）

### 3.1 隐私政策

- URL：`https://sh.qkeering.com/app/privacy-policy`
- ⚠ 当前返回 `{"code":501}`，必须先部署 `master` 后端
- 页面需包含：收集的数据类型、用途、共享情况、保留期限、用户权利、联系方式、儿童政策

- [ ] URL 可从无痕浏览器打开且为完整政策页
- [ ] 运营方法定名称、联系邮箱已在生产 `.env` 配置

### 3.2 App access（登录限制）

选择「所有或部分功能受限」，填写：

| 字段 | 内容 |
|---|---|
| 登录类型 | 手机号 + 短信验证码（审核用固定码） |
| 手机号 | 生产 `.env` 的 `APP_REVIEW_LOGIN_PHONE`（`1[3-9]` 开头 11 位） |
| 固定验证码 | `APP_REVIEW_LOGIN_CODE`（恰好 6 位数字） |
| 步骤说明 | 见 2.3 |
| 备注 | 核心 BLE 功能需戒指真机；无硬件时请观看演示视频 |

⚠ 生产必须配置 `APP_REVIEW_LOGIN_ENABLED=true` 并重启后端，否则审核员无法登录。

- [ ] 审核账号三项已配置并实测登录成功
- [ ] 审核期间不会误注销审核账号

### 3.3 广告

- 是否包含广告：**否**
- 应用内无第三方广告 SDK（如后续接入需重新申报）

- [ ] 已确认

### 3.4 内容分级（IARC 问卷）

- 分类：Health & Fitness / 参考类
- 暴力、性、恐怖、赌博、毒品、粗俗语言：全部「无」
- 用户生成内容：**无公开 UGC**（在线反馈只提交给开发者，不公开）
- 是否分享位置：否
- 是否允许用户互动/交易：否

- [ ] 问卷完成并拿到分级

### 3.5 目标受众

- 目标年龄段：**18 岁以上**
- 不面向儿童，不参与 Families 计划
- 如选择包含未成年人，会触发 Families 政策与额外审核，不建议

- [ ] 已选择 18+

### 3.6 Data safety（数据安全表单）

按当前代码与正式包实际情况填写；下表是建议口径：

| 数据类别 | 具体项 | 收集 | 共享 | 用途 | 必填/可选 | 传输加密 |
|---|---|---|---|---|---|---|
| 个人信息 | 手机号 | 是 | 否* | 账号管理、登录 | 必填 | 是（HTTPS） |
| 健康与健身 | 心率、血氧、体温、HRV、睡眠、活动 | 是 | 否* | 应用功能、数据展示与同步 | 必填 | 是 |
| 设备或其他 ID | 戒指 MAC/设备标识、型号、固件版本 | 是 | 否* | 设备连接、账号绑定、故障排查 | 必填 | 是 |
| 照片 | 问题反馈图片、戒号识别照片 | 是 | 否* | 用户主动提交反馈/识别 | 可选 | 是 |
| 诊断信息 | 崩溃日志、BLE 诊断日志 | 是 | 否* | 故障排查、安全 | 必填 | 是 |
| 位置 | — | **否** | 否 | 不采集位置 | — | — |

\* 若 AI/短信/云服务等第三方按处理者接收数据，按 Play 定义可能需要申报为「共享」；
⚠ 需与产品/法务确认 AI 服务商与短信服务商的口径后再提交。

同时确认：
- 数据是否加密传输：**是**
- 是否提供删除机制：**是**（应用内注销 + 网页申请）
- 健康数据是否用于广告：**否**
- 是否收集应用内搜索记录/浏览历史：按实际，当前无

- [ ] Data safety 按上表填写
- [ ] AI/短信服务商的“共享”口径已确认

### 3.7 健康应用声明（Health apps declaration）

- 属于健康类应用：**是**（健康与健身数据）
- 数据类型：心率、血氧、体温、睡眠、活动
- 是否用于广告：**否**
- 是否为医疗器械/用于诊断治疗：**否**（定位为日常健康与生活方式参考）
- 商店文案不要出现“诊断、治疗、替代就医”等医疗声称

- [ ] 声明完成
- [ ] 商店文案已移除医疗声称

### 3.8 位置权限声明（Location permissions declaration）

应用声明了 `ACCESS_FINE_LOCATION` / `ACCESS_COARSE_LOCATION`（Android 12 以下 BLE 扫描所需），
Play Console 会要求填写用途。建议文案：

> 本应用使用蓝牙发现并连接附近的 QKeer 智能戒指。Android 12 以下及部分厂商系统在执行
> BLE 扫描时要求定位权限，因此声明 ACCESS_FINE_LOCATION / ACCESS_COARSE_LOCATION。
> 应用不读取、不采集、不上传、不共享任何位置信息，不使用后台定位，也不根据扫描结果
> 推导位置。用户拒绝定位权限时仅影响戒指搜索与连接，其他功能仍可使用。

英文版：

> This app uses Bluetooth to discover and connect to nearby QKeer smart rings. On Android 12 and below, and on some manufacturer systems, Bluetooth LE scanning requires location permission, so ACCESS_FINE_LOCATION and ACCESS_COARSE_LOCATION are declared. The app does not read, collect, upload or share any location information, does not use background location, and does not derive location from scan results. If the user denies location permission, only ring discovery and connection are affected; other features remain available.

若表单要求视频：录制 30–60 秒，展示点击「搜索戒指」→ 系统定位权限弹窗 → 扫描结果列表，
并字幕说明不采集位置；无需展示后台使用（本应用没有）。

⚠ 已知限制：uni-app 云打包无法给 `BLUETOOTH_SCAN` 加 `neverForLocation`，所以必须保留
定位权限并如实声明；彻底移除只能在离线打包中处理并真机验证广播。

- [ ] 声明填写完成
- [ ] （如需）权限演示短视频已准备

### 3.9 照片和视频权限

应用只在用户主动操作时选择单张图片：问题反馈附图、戒号识别拍照、头像上传。
系统 Photo Picker 完全覆盖这些场景，因此**按 Play 政策必须移除宽泛的相册权限**，
不要提交「为什么 Photo Picker 不够用」的说明——应用不属于需要持久/广泛访问的
核心用途，填了也会被拒。

处理方式（2026-12-12 已实施）：

- `src/manifest.json` 的 `app-plus.distribute.android.excludePermissions` 强制移除：
  `READ_MEDIA_IMAGES`、`READ_MEDIA_VIDEO`、`READ_MEDIA_VISUAL_USER_SELECTED`；
  同时不再在 `permissions` 里声明 `READ_MEDIA_IMAGES`。
- 重新云打包后必须核对 AAB 里确实没有这些权限：
  `aapt dump permissions app-release.apk` 或 bundletool 解出的 manifest。
- Play Console 的「照片和视频权限」声明：重新上传后该提示应消失；若仍出现，
  按「移除权限并重新上传」处理，不要填写 justification。

⚠ 运行时注意（2026-12-12 实测）：经典 uni-app（非 uni-app x）的 `uni.chooseImage`
和 `uni.chooseMedia` 在 Android 13+ 都使用 DCloud 自定义相册，底层读 MediaStore，
**仍然需要** `READ_MEDIA_IMAGES`。移除权限后相册会选不了图（相机可以用，因为走系统
相机 Intent），系统设置里也不会出现相册权限项。`uni.chooseMedia` 只在 uni-app x 里
才走系统 Photo Picker。

可选方案：

1. **已实施**：接入 DCloud 官方免费插件 `uni-chooseSystemMedia`
   （https://ext.dcloud.net.cn/plugin?id=20744 ，Vue2/Vue3 均支持，Android only，
   返回 `filePaths`），通过系统 Photo Picker 选图，无需宽泛权限。
   `src/utils/systemImagePicker.ts` 的 `pickImages()` 在 Android App 上：
   相册走插件，拍照走 `uni.chooseImage({sourceType:['camera']})`；插件返回的
   `file://` 路径会转成裸路径，并用 `uni.getFileInfo` 补齐 size。
   工程需保留 `@dcloudio/uni-uts-v1` 开发依赖（UTS 插件编译所需）。
2. 不推荐：把 `READ_MEDIA_IMAGES` / `READ_MEDIA_VIDEO` 加回来，并在 Play 声明宽泛
   访问。应用属于「偶发选单图」场景，声明大概率被拒。

- [x] 插件 `uni-chooseSystemMedia` 已导入工程并接入 `pickImages()`
- [ ] 新 AAB 已确认不含 `READ_MEDIA_IMAGES` / `READ_MEDIA_VIDEO`
- [ ] Android 13+ 真机验证头像、反馈附图、戒号识别选图正常

### 3.10 账号删除

- 应用内路径：我的 → 个人信息 → 注销账号
- 网页入口：`https://sh.qkeering.com/app/account-deletion`（⚠ 当前 501）
- 页面需说明：处理时限（15 个工作日）、删除范围、无法登录时的申请方式

⚠ **口径风险**：后端 `cancel_account` 目前是软删除（只改 `app_user.status`，返回
`dataRetained: true`，保留身份关联与健康数据），而 App 内二次确认文案写“个人数据将被清除”。
提交前需二选一：
1. 后端补齐删除/匿名化；或
2. 统一改成如实说明“注销后停用账号，部分数据按法律要求保留，可另行申请删除”

- [ ] 删除 URL 可访问
- [ ] 前后端删除口径一致

### 3.11 其他声明

| 项目 | 选择 |
|---|---|
| News app | 否 |
| COVID-19 接触追踪 | 否 |
| 金融功能 | 否 |
| 政府应用 | 否 |
| 无障碍相关 | 无 |
| 安装其他应用（REQUEST_INSTALL_PACKAGES） | 未使用（确认正式包无此权限） |
| 前台服务 | 未使用（不要声明） |

- [ ] 全部确认

---

## 4. 上传前工程检查

1. 版本与产物
   - [ ] `android-version.json` 的 versionCode 已递增（首次正式包为 10002）
   - [ ] `npm run build:app:android` 完成，`npm run check:android-dist` 通过
   - [ ] AAB 由 HBuilderX 云打包「打包格式 → AAB安装包」生成（4.31+；本机 4.87）
2. 签名
   - [ ] 使用 `qkeer-smartring.keystore`（别名 `qkeer-smartring`）作为上传密钥
   - [ ] keystore 与密码已离线备份；不要上传证书文件给 Google
   - [ ] Play Console 启用 Play App Signing
3. 兼容性
   - [ ] targetSdkVersion = 36、minSdkVersion = 24、包含 `arm64-v8a`
   - [ ] 16 KB page size 校验通过（bundletool + zipalign -P 16 + readelf，见 runbook 第 7 节）
4. 包内容
   - [ ] 正式包无 `bleCommandDebug` 等调试路由/入口
   - [ ] 无测试账号、测试数据、内网地址
5. 权限
   - [ ] 权限清单与声明一致（蓝牙、定位、相机/相册）
   - [ ] 无 `REQUEST_INSTALL_PACKAGES`、无 `QUERY_ALL_PACKAGES`
6. 公开页面
   - [ ] 隐私政策 URL 200 且内容完整
   - [ ] 账号删除 URL 200 且内容完整

---

## 5. 高风险点与应对（提交前逐条确认）

| # | 风险 | 应对 |
|---|---|---|
| 1 | 隐私/删除 URL 501 | ⚠ 先部署 `master` 后端并验证 |
| 2 | 审核账号无法登录 | ⚠ 配 `APP_REVIEW_LOGIN_*` 并实测；固定码 6 位数字、手机号 11 位 |
| 3 | Data safety 与实际不符 | 按 3.6 核对；AI/短信共享口径先确认 |
| 4 | 定位权限被质疑 | 按 3.8 文案声明；准备权限演示视频 |
| 5 | 健康数据被判定医疗用途 | 文案只写日常健康参考，不写诊断/治疗 |
| 6 | 照片权限过宽 | 已用 `excludePermissions` 移除 READ_MEDIA_*（见 3.9）；新 AAB 用 aapt 复核 |
| 7 | 注销口径不一致 | 按 3.10 统一前后端文案或补删除逻辑 |
| 8 | versionCode 重复 | 每次出包自动递增；上传前 `check:android-dist` |
| 9 | AAB 签名/上传密钥错误 | 全程使用同一个 keystore；开启 Play App Signing |
| 10 | 审核员无戒指无法体验 | 提供演示视频 + App access 说明；保留免绑定可查看的功能 |

---

## 6. 资料清单（直接照着勾）

- [ ] 应用名称（中/英）
- [ ] 简短说明（中/英，≤80 字符）
- [ ] 完整说明（中/英，≤4000 字符）
- [ ] 512×512 应用图标
- [ ] 1024×500 特色图片
- [ ] 2–8 张手机截图（英文）
- [ ] 2–8 张手机截图（中文，可选）
- [ ] 操作演示视频（2–3 分钟，Unlisted/Drive 公开链接）
- [ ] 审核账号（手机号 + 固定验证码 + 登录步骤）
- [ ] 隐私政策 URL 可访问
- [ ] 账号删除 URL 可访问
- [ ] Data safety 表单答案
- [ ] 健康应用声明
- [ ] 位置权限声明文案
- [ ] 内容分级问卷答案
- [ ] 目标受众 18+
- [ ] AAB（versionCode 已递增、16 KB 校验通过）
- [ ] Play App Signing 已启用
- [ ] 内部测试轨道真机回归完成

---

## 7. 参考

- Google Play 预览资源规格：https://support.google.com/googleplay/android-developer/answer/9866151
- 后台定位权限与演示视频要求：https://support.google.com/googleplay/android-developer/answer/9799150
- 本项目出包手册：`docs/ANDROID_PLAY_RELEASE_RUNBOOK.md`
- 审核登录与删除页实现：`admin_fastapi/docs/APP_STORE_REVIEW_AND_DELETION_20261208.md`
