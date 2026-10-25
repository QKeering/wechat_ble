import assert from 'node:assert/strict';
import { build } from 'esbuild';

const shows = [];
globalThis.__appearanceShows = shows;
globalThis.getCurrentPages = () => [{ route: 'pages/mine/mine' }];
let stored;
let failStorage = false;
const tabs = new Map();
globalThis.uni = {
  getStorageSync: () => stored,
  setStorageSync: (key, value) => { if (failStorage) throw Error('disk unavailable'); stored = value; },
  setTabBarItem: item => tabs.set(item.index, item),
  setTabBarStyle: () => {}, setNavigationBarColor: () => {}
};
await build({
  entryPoints: ['src/appearance/useAppearance.ts'], bundle: true, platform: 'node', format: 'esm',
  outfile: 'node_modules/.cache/appearance-check.mjs',
  plugins: [{ name: 'uni-lifecycle', setup(builder) {
    builder.onResolve({ filter: /^@dcloudio\/uni-app$/ }, () => ({ path: 'uni', namespace: 'test' }));
    builder.onLoad({ filter: /.*/, namespace: 'test' }, () => ({ contents: 'export const onShow = fn => globalThis.__appearanceShows.push(fn);' }));
  } }]
});
const { useAppearancePage } = await import('../node_modules/.cache/appearance-check.mjs');
const state = useAppearancePage();
assert.equal(state.template.value, 'classic', 'Existing users retain their current appearance');
shows[0]();
assert.deepEqual([...tabs.values()].map(item => item.text), ['感知', '健康', '我的']);
state.applyTemplate('v13');
assert.equal(stored, 'v13');
assert.equal(state.isV13.value, true);
assert.deepEqual([...tabs.values()].map(item => item.text), ['今日', '身体', '我的']);
assert.equal(tabs.size, 3, 'No Xiaoqing tab is added');
assert.match(tabs.get(0).iconPath, /appearance-v13/);
failStorage = true;
assert.throws(() => state.applyTemplate('classic'));
assert.equal(state.template.value, 'v13', 'Failed persistence does not silently change the active template');
failStorage = false;
state.applyTemplate('classic');
assert.equal(tabs.get(0).iconPath, 'static/tabbar/awareness.png');
stored = 'unexpected-value'; shows[0]();
assert.equal(state.template.value, 'classic', 'Unknown stored versions fall back safely');
stored = 'v13';
const coldStart = await import(`../node_modules/.cache/appearance-check.mjs?cold=${Date.now()}`);
assert.equal(coldStart.useAppearance().template.value, 'v13', 'Selection survives a cold start');

await build({ entryPoints: ['src/appearance/preferences.ts'], bundle: true, platform: 'node', format: 'esm', outfile: 'node_modules/.cache/appearance-values-check.mjs' });
const { optionalNumber, durationText } = await import('../node_modules/.cache/appearance-values-check.mjs');
for (const value of [null, undefined, '', ' ', false, 'invalid', -1]) assert.equal(optionalNumber(value), null);
assert.equal(optionalNumber(0), 0, 'An explicit recorded zero is preserved');
assert.equal(durationText(380), '6小时20分');
assert.equal(durationText(null), '暂无睡眠记录');
assert.equal(durationText(0), '暂无睡眠记录');
console.log('Appearance persistence, rollback, three-tab navigation and missing-value checks passed.');
