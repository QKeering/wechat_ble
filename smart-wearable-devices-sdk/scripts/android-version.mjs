#!/usr/bin/env node
/**
 * Android App 独立版本号读写（与 iOS 出包用的 src/manifest.json 版本完全分开）。
 *
 * 源文件 android-version.json：
 * - versionName：Android 商店展示版本，可与 iOS 不同。
 * - versionCode：下一次正常出包使用的版本号。`build:app:android` 构建成功后
 *   会把它推进到下一个号，保证 Play 每次上传不重复。
 * - lastBuiltVersionCode：最近一次构建实际写入 dist 的版本号，用于上传前
 *   校验 dist 是否对得上；--no-bump 本地验证构建也会记录。
 *
 * 用法：
 *   npm run android:version                    查看当前 Android 版本
 *   npm run android:version -- set-name 1.0.4  修改 Android 版本名称
 *   npm run android:version -- set-code 10100  手动指定下一个 versionCode
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const ANDROID_VERSION_FILE = path.join(root, 'android-version.json');

/** Google Play 允许的最大 versionCode（2100000000 以内，留出安全余量）。 */
export const MAX_VERSION_CODE = 2100000000;

const fail = (message) => {
  console.error(`[android-version] ${message}`);
  process.exit(1);
};

const normalizeLastBuilt = (value) => {
  if (value === undefined || value === null || value === '') return null;
  const code = Number(value);
  if (!Number.isInteger(code) || code <= 0) fail(`lastBuiltVersionCode 必须是正整数，当前为 ${value}`);
  return code;
};

export function readAndroidVersion() {
  let raw;
  try {
    raw = JSON.parse(fs.readFileSync(ANDROID_VERSION_FILE, 'utf8'));
  } catch (error) {
    fail(`无法读取 ${ANDROID_VERSION_FILE}: ${error.message}`);
  }
  if (!raw || typeof raw !== 'object') fail('android-version.json 必须是 JSON 对象');

  const versionName = `${raw.versionName || ''}`.trim();
  const versionCode = Number(raw.versionCode);
  const lastBuiltVersionCode = normalizeLastBuilt(raw.lastBuiltVersionCode);
  if (!versionName) fail('android-version.json 缺少 versionName');
  if (!Number.isInteger(versionCode) || versionCode <= 0) {
    fail(`android-version.json 的 versionCode 必须是正整数，当前为 ${raw.versionCode}`);
  }
  if (versionCode > MAX_VERSION_CODE) {
    fail(`android-version.json 的 versionCode 超过 Play 上限 ${MAX_VERSION_CODE}`);
  }

  return { versionName, versionCode, lastBuiltVersionCode };
}

/** 写入新版本（返回新对象，不修改入参）。 */
export function writeAndroidVersion({ versionName, versionCode, lastBuiltVersionCode = null }) {
  const next = {
    versionName: `${versionName}`.trim(),
    versionCode: Number(versionCode),
    lastBuiltVersionCode: normalizeLastBuilt(lastBuiltVersionCode)
  };
  if (!next.versionName) fail('versionName 不能为空');
  if (!Number.isInteger(next.versionCode) || next.versionCode <= 0) {
    fail(`versionCode 必须是正整数，当前为 ${versionCode}`);
  }
  if (next.versionCode > MAX_VERSION_CODE) {
    fail(`versionCode 超过 Play 上限 ${MAX_VERSION_CODE}`);
  }
  fs.writeFileSync(ANDROID_VERSION_FILE, `${JSON.stringify(next, null, 2)}\n`, 'utf8');
  return next;
}

function main(argv) {
  const [command, value] = argv;

  if (!command || command === 'show') {
    const { versionName, versionCode, lastBuiltVersionCode } = readAndroidVersion();
    const lastBuilt = lastBuiltVersionCode === null ? '(无)' : lastBuiltVersionCode;
    console.log(`Android 出包版本：${versionName}（下一个 versionCode ${versionCode}，上次构建 ${lastBuilt}）`);
    return;
  }

  if (command === 'set-name') {
    if (!value) fail('用法：npm run android:version -- set-name 1.0.4');
    const current = readAndroidVersion();
    const next = writeAndroidVersion({ ...current, versionName: value });
    console.log(`Android 版本名称已更新：${next.versionName} (${next.versionCode})`);
    return;
  }

  if (command === 'set-code') {
    if (!value) fail('用法：npm run android:version -- set-code 10100');
    const current = readAndroidVersion();
    const nextCode = Number(value);
    if (!Number.isInteger(nextCode) || nextCode <= 0) fail(`versionCode 必须是正整数，当前传入 ${value}`);
    if (nextCode < current.versionCode) {
      fail(`versionCode 只能调大（当前下一个可用值 ${current.versionCode}），避免与已上传版本冲突`);
    }
    const next = writeAndroidVersion({ ...current, versionCode: nextCode });
    console.log(`Android versionCode 已更新：${next.versionName} (${next.versionCode})`);
    return;
  }

  fail(`未知命令：${command}（支持 show / set-name / set-code）`);
}

const invokedDirectly = process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url;
if (invokedDirectly) main(process.argv.slice(2));
