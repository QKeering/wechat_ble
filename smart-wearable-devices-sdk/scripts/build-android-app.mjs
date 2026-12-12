#!/usr/bin/env node
/**
 * Android 出包：用独立版本号构建 App 产物，并写入 dist manifest。
 *
 * 为什么不在构建时改 src/manifest.json：
 * - src/manifest.json 的 versionName/versionCode 服务于 iOS 出包，两边不能共用；
 * - Android 版本以 android-version.json 为准，构建期间不改源码；
 * - HBuilderX 导入 dist/build/app 云打包时读取 dist manifest 的
 *   version.name / version.code，所以构建成功后把 Android 版本写进去。
 *
 * 版本号规则：
 * - 正常构建会避开「上一次构建已用过的号」，因此 --no-bump 产物即使被上传，
 *   后续正常构建也不会复用同一个 versionCode。
 * - --no-bump 只用于本地验证，可重复构建同一个号。
 *
 * 用法：
 *   npm run build:app:android               正常出包（消耗一个 versionCode）
 *   npm run build:app:android -- --no-bump  本地验证构建，不消耗版本号
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { MAX_VERSION_CODE, readAndroidVersion, writeAndroidVersion } from './android-version.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DIST_DIR = path.join(root, 'dist/build/app');
const DIST_MANIFEST = path.join(DIST_DIR, 'manifest.json');
const LEGACY_DIST_DIR = path.join(root, 'dist/build/app-plus');

const shouldBump = !process.argv.includes('--no-bump');
const { versionName, versionCode, lastBuiltVersionCode } = readAndroidVersion();

let buildVersionCode = versionCode;
if (shouldBump && lastBuiltVersionCode !== null && buildVersionCode <= lastBuiltVersionCode) {
  buildVersionCode = lastBuiltVersionCode + 1;
}
const nextVersionCode = shouldBump ? buildVersionCode + 1 : versionCode;
if (shouldBump && nextVersionCode > MAX_VERSION_CODE) {
  console.error(
    `versionCode ${buildVersionCode} 已到 Play 上限 ${MAX_VERSION_CODE}，请先调大 versionName 并重置版本号。`
  );
  process.exit(1);
}

const bumpHint = buildVersionCode !== versionCode ? `（上次构建已用 ${versionCode}，本次顺延）` : '';
console.log(
  `Android 出包版本：${versionName} (${buildVersionCode})${shouldBump ? '' : '（本地验证，不消耗版本号）'}${bumpHint}`
);

const precheck = spawnSync('node scripts/check-android-packaging.mjs', {
  cwd: root,
  stdio: 'inherit',
  shell: true
});
if (precheck.status !== 0) {
  console.error('打包预检未通过，已中止构建。');
  process.exit(precheck.status || 1);
}

const build = spawnSync('npm run build:app', { cwd: root, stdio: 'inherit', shell: true });
if (build.status !== 0) {
  console.error(`构建失败（exit ${build.status}），Android 版本号保持不变。`);
  process.exit(build.status || 1);
}

if (!fs.existsSync(DIST_MANIFEST)) {
  console.error(`构建产物缺少 ${DIST_MANIFEST}，无法写入 Android 版本号。`);
  process.exit(1);
}

// 旧版工具链可能留下 dist/build/app-plus（iOS 版本），它不是本次构建产物，
// 保留会被误当成本次 App 包，直接清掉。
if (fs.existsSync(LEGACY_DIST_DIR)) {
  fs.rmSync(LEGACY_DIST_DIR, { recursive: true, force: true });
  console.log('已删除遗留的 dist/build/app-plus（不是本次构建产物）。');
}

const distManifest = JSON.parse(fs.readFileSync(DIST_MANIFEST, 'utf8'));
const stamped = {
  ...distManifest,
  version: { ...(distManifest.version || {}), name: versionName, code: `${buildVersionCode}` }
};
fs.writeFileSync(DIST_MANIFEST, `${JSON.stringify(stamped, null, 2)}\n`, 'utf8');

const written = JSON.parse(fs.readFileSync(DIST_MANIFEST, 'utf8'));
if (written.version?.name !== versionName || written.version?.code !== `${buildVersionCode}`) {
  console.error('写入 dist manifest 的 Android 版本号校验失败，状态文件保持不变。');
  process.exit(1);
}

// HBuilderX 从 dist/build/app 导入时，manifest 里的 icons 路径是按「导入目录」解析的
// （unpackage/res/icons/*.png）。CLI 构建只产出 www 资源，不含 unpackage/res，
// 不复制的话云打包会报 plus.distribute.icons.android.* 文件不存在。
const RES_SOURCE = path.join(root, 'unpackage/res');
const RES_TARGET = path.join(DIST_DIR, 'unpackage/res');
if (!fs.existsSync(RES_SOURCE)) {
  console.error(`缺少图标资源目录 ${RES_SOURCE}，无法补齐 dist 的启动图标。`);
  process.exit(1);
}
fs.cpSync(RES_SOURCE, RES_TARGET, { recursive: true });

const distIcons = written['app-plus']?.distribute?.icons || written.plus?.distribute?.icons;
const androidIcons = Object.values(distIcons?.android || {});
const missingIcons = androidIcons.filter(
  (relativePath) => typeof relativePath === 'string' && !fs.existsSync(path.join(DIST_DIR, relativePath))
);
if (missingIcons.length) {
  console.error(`dist 缺少 manifest 引用的 Android 图标：${missingIcons.join(', ')}`);
  process.exit(1);
}
console.log(`已补齐图标资源：unpackage/res → dist/build/app/unpackage/res（${androidIcons.length} 个 Android 图标）`);

const next = writeAndroidVersion({
  versionName,
  versionCode: nextVersionCode,
  lastBuiltVersionCode: buildVersionCode
});

if (shouldBump) {
  console.log(`下一次 Android 出包版本号：${next.versionCode}`);
} else {
  console.log(
    `提示：本次为本地验证构建（versionCode ${buildVersionCode} 不消耗）；` +
      '之后的正常构建会自动跳过这个号，不会与已上传版本冲突。'
  );
}

console.log(`
完成：
  产物目录：dist/build/app（已写入 ${versionName} / ${buildVersionCode}）
  HBuilderX 云打包时确认「版本名称 ${versionName}、版本号 ${buildVersionCode}」
  若从源码工程而非 dist 出包，源码版本仍属于 iOS，请手动填写上面的 Android 版本
`);
