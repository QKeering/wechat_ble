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
 * 用法：
 *   npm run build:app:android               构建，成功后 versionCode +1
 *   npm run build:app:android -- --no-bump  用当前版本重复构建，不消耗版本号
 */
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { MAX_VERSION_CODE, readAndroidVersion, writeAndroidVersion } from './android-version.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const DIST_MANIFEST = path.join(root, 'dist/build/app/manifest.json');

const shouldBump = !process.argv.includes('--no-bump');
const { versionName, versionCode } = readAndroidVersion();
const nextVersionCode = versionCode + 1;
if (shouldBump && nextVersionCode > MAX_VERSION_CODE) {
  console.error(`versionCode ${versionCode} 已到 Play 上限 ${MAX_VERSION_CODE}，请先调大 versionName 并重置版本号。`);
  process.exit(1);
}

console.log(`Android 出包版本：${versionName} (${versionCode})${shouldBump ? '' : '（不递增）'}`);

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

const distManifest = JSON.parse(fs.readFileSync(DIST_MANIFEST, 'utf8'));
const stamped = {
  ...distManifest,
  version: { ...(distManifest.version || {}), name: versionName, code: `${versionCode}` }
};
fs.writeFileSync(DIST_MANIFEST, `${JSON.stringify(stamped, null, 2)}\n`, 'utf8');

const written = JSON.parse(fs.readFileSync(DIST_MANIFEST, 'utf8'));
if (written.version?.name !== versionName || written.version?.code !== `${versionCode}`) {
  console.error('写入 dist manifest 的 Android 版本号校验失败。');
  process.exit(1);
}

if (shouldBump) {
  const next = writeAndroidVersion({ versionName, versionCode: nextVersionCode });
  console.log(`下一次 Android 出包版本号：${next.versionCode}`);
} else {
  console.log(
    `提示：--no-bump 不会消耗版本号；若本次产物要上传 Play，请先执行 ` +
      `npm run android:version -- set-code ${nextVersionCode}`
  );
}

console.log(`
完成：
  产物目录：dist/build/app（已写入 ${versionName} / ${versionCode}）
  HBuilderX 云打包时确认「版本名称 ${versionName}、版本号 ${versionCode}」
  若从源码工程而非 dist 出包，源码版本仍属于 iOS，请手动填写上面的 Android 版本
`);
