#!/usr/bin/env node
import { existsSync, mkdirSync, rmSync, writeFileSync, readFileSync, readdirSync, renameSync } from 'node:fs';
import { basename, dirname, join } from 'node:path';
import { transformSync } from 'esbuild';

const distRoot = join(process.cwd(), 'dist', 'build', 'mp-weixin');
const vitalSignsDetailDir = join(distRoot, 'homeDetail', 'vitalSignsHeartDetail');
const metricFallbackPath = join(vitalSignsDetailDir, 'metricFallback.js');

const metricFallbackSource = `"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
const getMetricNumber = (value, min = 0, max = Number.POSITIVE_INFINITY) => {
  if (value === null || value === undefined || value === "") return undefined;
  const numeric = Number(String(value).replace(/[^\\d.-]/g, ""));
  if (!Number.isFinite(numeric) || numeric <= 0) return undefined;
  if (numeric < min || numeric > max) return undefined;
  return numeric;
};
const pickMetricNumber = (values, min = 0, max = Number.POSITIVE_INFINITY) => {
  for (const value of values || []) {
    const metric = getMetricNumber(value, min, max);
    if (metric !== undefined) return metric;
  }
  return undefined;
};
const sanitizeMetricChartData = (chartData, min = 0, max = Number.POSITIVE_INFINITY) => {
  if (!Array.isArray(chartData)) return [];
  return chartData.map((item) => {
    const metric = getMetricNumber(item && item.value, min, max);
    return metric !== undefined ? { ...item, value: String(metric) } : undefined;
  }).filter(Boolean);
};
const getMetricText = (value, min = 0, max = Number.POSITIVE_INFINITY) => {
  const metric = getMetricNumber(value, min, max);
  return metric !== undefined ? String(metric) : undefined;
};
const withMetricDetailFallback = (source, fallbackValue, options = {}) => {
  const min = options.min ?? 0;
  const max = options.max ?? Number.POSITIVE_INFINITY;
  const sanitizedChartData = sanitizeMetricChartData(source && source.chartData, min, max);
  const latestChartMetric = sanitizedChartData.length > 0 ? sanitizedChartData[sanitizedChartData.length - 1].value : undefined;
  const metric = pickMetricNumber([source && source.newValue, source && source.avgValue, source && source.maxValue, fallbackValue, latestChartMetric], min, max);
  if (metric === undefined) {
    return {
      ...(source || {}),
      newValue: undefined,
      avgValue: undefined,
      maxValue: undefined,
      chartData: sanitizedChartData,
      ...(options.extra || {})
    };
  }
  return {
    ...(source || {}),
    newValue: getMetricText(source && source.newValue, min, max) ?? String(metric),
    avgValue: getMetricText(source && source.avgValue, min, max) ?? String(metric),
    maxValue: getMetricText(source && source.maxValue, min, max) ?? String(metric),
    chartData: sanitizedChartData.length > 0 ? sanitizedChartData : [{ time: "00:00", value: String(metric) }],
    ...(options.extra || {})
  };
};
exports.getMetricNumber = getMetricNumber;
exports.pickMetricNumber = pickMetricNumber;
exports.sanitizeMetricChartData = sanitizeMetricChartData;
exports.withMetricDetailFallback = withMetricDetailFallback;
`;

if (existsSync(vitalSignsDetailDir)) {
  mkdirSync(dirname(metricFallbackPath), { recursive: true });
  // This generated file bypasses Vite. Keep it on the same syntax target as
  // release bundles when DevTools' second ES6/Babel conversion is disabled.
  writeFileSync(metricFallbackPath, transformSync(metricFallbackSource, {
    target: 'es2015', minify: true, legalComments: 'none'
  }).code, 'utf8');
} else {
  console.log(`skip vital metric fallback: ${vitalSignsDetailDir} is not part of this release`);
}

// Preserve source assets for development, but keep unreferenced files out of
// the generated mini-program package.
const unusedArtifactPaths = [
  ...['logo.png', 'images/bg02.png', 'images/bg03.png', 'images/icon03.png', 'images/icon05.png', 'images/icon07.png', 'images/iconFirst.png', 'images/iconSecound.png', 'images/iconThird.png', 'images/homeDetail/orArrowBottom.png', 'images/mine/copy.png', 'images/mine/scan.png'].map(name => join(distRoot, 'static', name)),
  join(distRoot, 'static', 'images', 'homeDetail', 'Measuring2.png'),
  // Replaced by ai-health-agent-blue.png; no runtime references remain.
  join(distRoot, 'static', 'images', 'ai-health-agent-robot.png'),
  join(distRoot, 'static', 'images', 'homeDetail', 'checkReport.png'),
  join(distRoot, 'static', 'images', 'bg04.png'),
  join(distRoot, 'static', 'images', 'brain-2.png'),
  join(distRoot, 'static', 'images', 'mine', 'logo.png'),
  join(distRoot, 'static', 'images', 'mine', 'warning.png'),
  // No source or compiled references; retain originals for development.
  join(distRoot, 'static', 'images', 'homeDetail', 'walkeIcon.png'),
  join(distRoot, 'static', 'images', 'homeDetail', 'pressureIcon.png'),
  join(distRoot, 'static', 'images', 'homeDetail', 'addCircleFill.png'),
  join(distRoot, 'static', 'images', 'homeDetail', 'runIcon.png'),
  join(distRoot, 'static', 'images', 'homeDetail', 'fire.png'),
  join(distRoot, 'static', 'images', 'homeDetail', 'closeCircleFill.png'),
  join(distRoot, 'static', 'images', 'homeDetail', 'sleepIcon.png'),
  join(distRoot, 'static', 'images', 'homeDetail', 'setting.png'),
  join(distRoot, 'static', 'images', 'homeDetail', 'arrowGreenBottom.png'),
  join(distRoot, 'static', 'images', 'edit-pen.png'),
];

const artifactTextFiles = [];
const collectArtifactText = (directory) => {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) collectArtifactText(path);
    else if (/\.(js|json|wxml|wxss)$/.test(entry.name)) artifactTextFiles.push(path);
  }
};
collectArtifactText(distRoot);
const artifactText = artifactTextFiles.map(path => readFileSync(path, 'utf8'));
for (const unusedPath of unusedArtifactPaths) {
  const name = basename(unusedPath);
  if (artifactText.some(text => text.includes(name))) {
    throw new Error(`Asset scheduled for pruning is referenced by current build: ${name}`);
  }
  if (existsSync(unusedPath)) {
    rmSync(unusedPath);
    console.log(`pruned unused mp-weixin asset: ${unusedPath}`);
  }
}

if (existsSync(metricFallbackPath)) console.log(`patched mp-weixin artifact: ${metricFallbackPath}`);

// The ring-size demonstration is only used after the mines subpackage loads.
// Keep its bytes out of the main package; the image contents are unchanged.
const sharedAssetsPath = join(distRoot, 'common', 'assets.js');
const sharedAssetsDir = join(distRoot, 'assets');
if (existsSync(sharedAssetsPath) && existsSync(sharedAssetsDir)) {
  let sharedAssets = readFileSync(sharedAssetsPath, 'utf8');
  for (const filename of readdirSync(sharedAssetsDir).filter(name => /^(ring-size-photo-card-example\..+\.jpg|xiaoqing-identity\..+\.png)$/.test(name))) {
    const originalPath = join(sharedAssetsDir, filename);
    const targetDir = join(distRoot, 'pagesA', 'mines', 'assets');
    mkdirSync(targetDir, { recursive: true });
    sharedAssets = sharedAssets.replaceAll(`/assets/${filename}`, `/pagesA/mines/assets/${filename}`);
    renameSync(originalPath, join(targetDir, filename));
  }
  writeFileSync(sharedAssetsPath, sharedAssets, 'utf8');
}

// Critical brand images must not depend on compiler-assigned render field slots.
for (const [relative, marker, asset] of [
 ['appearance/V13Today.wxml','v13-today__lake','/static/appearance-v13/morning-lake.jpg'],
 ['appearance/V13Mine.wxml','v13-mine__ring-image','/static/images/mine/logo3.png'],
 ['pages/awareness/aiLab.wxml','mode="aspectFit"','/static/images/ai-health-agent-blue.png']
]) {
 const file=join(distRoot,relative);
 if(!existsSync(file)) continue;
 const source=readFileSync(file,'utf8');
 let changed=false;
 const output=source.replace(/<image\b[^>]*>/g,tag=>{
  if(!tag.includes(marker))return tag;
  if(relative.includes('aiLab')&&!tag.includes('src='))return tag;
  changed=true;return tag.replace(/src="[^"]*"/,'src="'+asset+'"');
 });
 if(!changed)throw Error('Missing critical image in '+relative);
 writeFileSync(file,output,'utf8');
}

await import('./optimize-mp-subpackages.mjs');
