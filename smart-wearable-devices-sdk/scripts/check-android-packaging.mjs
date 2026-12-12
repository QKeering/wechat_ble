#!/usr/bin/env node
/**
 * Android / Google Play 发布预检。
 *
 * 目标：在出包前拦住「配置回退」类问题，而不是替代真机/云打包验证。
 * - Google Play 自 2026-08-31 起要求新应用和更新 targetSdk >= 36。
 * - Google Play 只接受 64 位（必须包含 arm64-v8a）。
 * - 生产包不能重新带回 BLE 命令调试页。
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const manifestPath = path.join(root, 'src/manifest.json');
const pagesPath = path.join(root, 'src/pages.json');
const packagePath = path.join(root, 'package.json');

const failures = [];
const warnings = [];

const readJson = (file) => JSON.parse(fs.readFileSync(file, 'utf8'));
const fail = (message) => failures.push(message);
const warn = (message) => warnings.push(message);

let manifest;
try {
  manifest = readJson(manifestPath);
} catch (error) {
  console.error(`无法解析 ${manifestPath}: ${error.message}`);
  process.exit(1);
}

const appPlus = manifest['app-plus'] || {};
const android = appPlus.distribute?.android || {};
const permissions = Array.isArray(android.permissions) ? android.permissions : [];
const versionName = `${manifest.versionName || ''}`;
const versionCode = Number(manifest.versionCode);

if (android.package !== 'com.qkeer.smartring') {
  fail(`Android 包名必须是 com.qkeer.smartring，当前为 ${android.package || '(缺失)'}`);
}

const targetSdk = Number(android.targetSdkVersion);
if (!Number.isFinite(targetSdk) || targetSdk < 36) {
  fail(`targetSdkVersion 必须 >= 36（Google Play 2026-08-31 起要求），当前为 ${android.targetSdkVersion || '(缺失，云打包默认值可能远低于 36)'}`);
}

const minSdk = Number(android.minSdkVersion);
if (!Number.isFinite(minSdk) || minSdk < 24) {
  fail(`minSdkVersion 必须显式声明且 >= 24（Play 自动保护要求，低于 24 会被拒收），当前为 ${android.minSdkVersion || '(缺失)'}`);
}

const abiFilters = Array.isArray(android.abiFilters) ? android.abiFilters : [];
if (!abiFilters.includes('arm64-v8a')) {
  fail(`abiFilters 必须包含 arm64-v8a（Google Play 要求 64 位），当前为 ${JSON.stringify(abiFilters)}`);
}

if (!versionName) fail('versionName 缺失');
if (!Number.isInteger(versionCode) || versionCode <= 0) fail(`versionCode 必须是正整数，当前为 ${manifest.versionCode}`);

const androidVersionPath = path.join(root, 'android-version.json');
let androidVersion;
try {
  androidVersion = readJson(androidVersionPath);
} catch (error) {
  console.error(
    `缺少或无法解析 android-version.json（Android 必须使用独立版本号，与 iOS 分开递增）: ${error.message}`
  );
  process.exit(1);
}
if (!androidVersion || typeof androidVersion !== 'object') {
  console.error('android-version.json 必须是 JSON 对象');
  process.exit(1);
}
const androidVersionName = `${androidVersion.versionName || ''}`;
const androidVersionCode = Number(androidVersion.versionCode);
const androidLastBuilt = androidVersion.lastBuiltVersionCode;
let androidLastBuiltCode = null;
if (androidLastBuilt !== undefined && androidLastBuilt !== null && androidLastBuilt !== '') {
  androidLastBuiltCode = Number(androidLastBuilt);
  if (!Number.isInteger(androidLastBuiltCode) || androidLastBuiltCode <= 0) {
    fail(`android-version.json 的 lastBuiltVersionCode 必须是正整数，当前为 ${androidLastBuilt}`);
  }
}
if (!androidVersionName) fail('android-version.json 缺少 versionName');
if (!Number.isInteger(androidVersionCode) || androidVersionCode <= 0) {
  fail(`android-version.json 的 versionCode 必须是正整数，当前为 ${androidVersion.versionCode}`);
}
if (androidVersionCode <= versionCode) {
  fail(
    `android-version.json 的 versionCode (${androidVersionCode}) 必须大于 src/manifest.json 的 ${versionCode}，` +
      '否则 Android 会在 iOS 用完的号段里递增，无法保证独立'
  );
}

const legacyDistDir = path.join(root, 'dist/build/app-plus');
if (fs.existsSync(legacyDistDir)) {
  warn(
    '发现遗留的 dist/build/app-plus（旧工具链产物，版本与当前 Android 包不一致）；' +
      '请删除，构建脚本也会在下次成功构建后自动清理。'
  );
}

const checkDist = process.argv.includes('--dist');
if (checkDist) {
  if (fs.existsSync(legacyDistDir)) {
    fail(
      '发现遗留的 dist/build/app-plus（旧工具链产物），可能被误导入 HBuilderX；' +
        '请删除后重新运行 npm run build:app:android'
    );
  }
  const distManifestPath = path.join(root, 'dist/build/app/manifest.json');
  if (!fs.existsSync(distManifestPath)) {
    fail('dist/build/app/manifest.json 不存在，请先运行 npm run build:app:android');
  } else {
    let distManifest;
    try {
      distManifest = readJson(distManifestPath);
    } catch (error) {
      fail(`无法解析 ${distManifestPath}: ${error.message}`);
    }
    const distVersion = distManifest?.version || {};
    const distCode = Number(distVersion.code);
    if (!Number.isInteger(androidLastBuiltCode)) {
      fail('android-version.json 缺少 lastBuiltVersionCode，请先运行 npm run build:app:android');
    } else if (distCode !== androidLastBuiltCode) {
      fail(
        `dist/build/app 的 versionCode 为 ${distVersion.code || '(缺失)'}，期望上次构建的 ${androidLastBuiltCode}；` +
          '请用 npm run build:app:android 重新出包（不要上传 iOS 版本或过期产物）'
      );
    }
    if (`${distVersion.name || ''}` !== androidVersionName) {
      fail(
        `dist/build/app 的 versionName 为 ${distVersion.name || '(缺失)'}，期望 ${androidVersionName}`
      );
    }
  }
}

const requiredPermissions = [
  'android.permission.BLUETOOTH_SCAN',
  'android.permission.BLUETOOTH_CONNECT',
  'android.permission.ACCESS_FINE_LOCATION',
  'android.permission.ACCESS_COARSE_LOCATION',
  'android.permission.CAMERA',
  'android.permission.INTERNET'
];
for (const permission of requiredPermissions) {
  if (!permissions.some((item) => item.includes(permission))) {
    fail(`缺少权限声明：${permission}`);
  }
}

if (!permissions.some((item) => item.includes('android.hardware.bluetooth_le'))) {
  fail('缺少 <uses-feature android:name="android.hardware.bluetooth_le" android:required="true"/>');
}

// Google Play「照片和视频权限」政策：只需要用户单选图片的 App 必须走系统选择器，
// READ_MEDIA_IMAGES / READ_MEDIA_VIDEO 会被 Play 判为宽泛访问并拒收（除非有核心用途声明）。
// uni-app 云打包会由基础库自动注入这两个权限，必须用 excludePermissions 强制移除。
const forbiddenMediaPermissions = ['READ_MEDIA_IMAGES', 'READ_MEDIA_VIDEO', 'READ_MEDIA_VISUAL_USER_SELECTED'];
const excludePermissions = Array.isArray(android.excludePermissions) ? android.excludePermissions : [];
for (const permission of forbiddenMediaPermissions) {
  if (permissions.some((item) => item.includes(`android.permission.${permission}`))) {
    fail(`manifest 的 permissions 不应声明 android.permission.${permission}（Play 照片和视频权限政策）`);
  }
  if (!excludePermissions.some((item) => item.includes(`android.permission.${permission}`))) {
    fail(`manifest 的 excludePermissions 缺少 android.permission.${permission}（云打包会自动注入，必须强制移除）`);
  }
}

// 移除媒体权限后，Android App 相册只能靠官方插件调起系统 Photo Picker。
if (!fs.existsSync(path.join(root, 'src/uni_modules/uni-chooseSystemImage/package.json'))) {
  fail('缺少 uni-chooseSystemImage 插件：Android 相册选择将无法使用（系统 Photo Picker）');
}

if (!appPlus.modules?.Bluetooth) {
  fail('app-plus.modules.Bluetooth 缺失，App 端 BLE 无法工作');
}

const pagesContent = fs.readFileSync(pagesPath, 'utf8');
if (pagesContent.includes('bleCommandDebug')) {
  fail('pages.json 仍包含 bleCommandDebug 调试页路由，禁止进入生产包');
}

const packageJson = readJson(packagePath);
if (!packageJson.scripts?.['check:android-packaging']) {
  warn('package.json 未注册 check:android-packaging 脚本');
}

const scanPermission = permissions.find((item) => item.includes('android.permission.BLUETOOTH_SCAN'));
if (scanPermission && !scanPermission.includes('neverForLocation')) {
  warn(
    'BLUETOOTH_SCAN 未声明 neverForLocation（uni-app 云打包会自动注入普通声明，手写带属性会冲突）。' +
      '因此 Android 12+ 仍会要求定位权限与定位服务；Google Play 需在后台完成 Location 权限声明，' +
      '并确认审核认可“蓝牙设备连接”用途。'
  );
}

if (!fs.existsSync(path.join(root, 'androidPrivacy.json'))) {
  warn('未配置 androidPrivacy.json：国内商店/Google Play 的隐私政策首次确认需要单独处理（Play 需要公开可访问的隐私政策 URL）。');
}

if (appPlus.modules?.Record && pagesContent.includes('//   "path": "pages/health/growth-girlfriend"')) {
  warn('manifest 仍打入 Record 模块，但语音页路由处于注释状态；若确定不上线录音，应同时移除模块、麦克风文案和 check:ios-packaging 的对应断言。');
}

warn('16 KB page size（Google Play 对 targetSdk >= 35 的要求）无法在 JS 构建阶段验证，必须在 AAB 上用 zipalign/readelf 检查 DCloud 原生库的对齐。');

console.log('Android / Google Play 发布预检');
console.log(`  manifest: ${manifestPath}`);
console.log(`  包名: ${android.package || '(缺失)'}`);
console.log(`  versionName: ${versionName || '(缺失)'}, versionCode: ${manifest.versionCode || '(缺失)'}（iOS 出包用）`);
console.log(
  `  Android 出包版本: ${androidVersionName} (下一个 ${androidVersionCode}，上次构建 ${androidLastBuiltCode ?? '(无)'})`
);
console.log(`  targetSdkVersion: ${android.targetSdkVersion || '(缺失)'}, minSdkVersion: ${android.minSdkVersion || '(缺失)'}`);
console.log(`  abiFilters: ${JSON.stringify(abiFilters)}`);
console.log(`  权限数: ${permissions.length}`);

if (warnings.length) {
  console.log('\n警告：');
  for (const message of warnings) console.log(`  WARN ${message}`);
}
if (failures.length) {
  console.log('\n失败：');
  for (const message of failures) console.log(`  FAIL ${message}`);
  console.log(`\n${failures.length} 个错误，发布前必须修复。`);
  process.exit(1);
}

console.log('\nAndroid / Google Play 预检通过。');
