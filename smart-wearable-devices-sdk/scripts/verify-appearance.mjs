import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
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
    builder.onLoad({filter:/useAppearance\.ts$/},args=>({contents:readFileSync(args.path,'utf8').replace(/\/\/ #ifdef H5[\s\S]*?\/\/ #endif/g,''),loader:'ts'}));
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

const fs=await import('node:fs'),ts=(await import('typescript')).default,{transform}=await import('esbuild');
const page=fs.readFileSync('src/pagesA/mines/appearance.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0],ast=ts.createSourceFile('appearance.ts',page,ts.ScriptTarget.Latest,true);
const refs={dirty:{value:false},saving:{value:false},selected:{value:'classic'},template:{value:'v13'}};
async function actual(name){const fn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text===name),code=(await transform(fn.getText(ast),{loader:'ts'})).code;return new Function(...Object.keys(refs),code+';return '+name+';')(...Object.values(refs));}
const restore=await actual('restoreSelection'),choose=await actual('chooseTemplate');restore();assert.equal(refs.selected.value,'v13');choose('classic');restore();assert.equal(refs.selected.value,'classic','Returning from text settings preserves unsaved template');refs.saving.value=true;choose('v13');assert.equal(refs.selected.value,'classic','Saving prevents competing template selection');
console.log('PASS actual appearance page: clean refresh follows saved template; dirty selection survives return and save lock');

{
 const source=readFileSync('src/appearance/useAppearance.ts','utf8');const start=source.indexOf('const tabAssetPath='),end=source.indexOf('const updateNativeNavigation',start);assert.ok(end>start);
 for(const h5 of [false,true]){const code=(await transform(h5?source.slice(start,end):source.slice(start,end).replace(/\/\/ #ifdef H5[\s\S]*?\/\/ #endif/g,''),{loader:'ts'})).code;const path=new Function(code+';return tabAssetPath;')();assert.equal(path('static/appearance-v13/today.png'),(h5?'/':'')+'static/appearance-v13/today.png');}
}
console.log('PASS platform-specific tab assets: Mini project-relative paths unchanged, H5 root paths avoid nested-page image resolution');

state.applyTemplate('v13');const previousRead=uni.getStorageSync;uni.getStorageSync=()=>{throw Error('storage read failure');};shows[0]();assert.equal(state.template.value,'v13');assert.deepEqual([...tabs.values()].map(item=>item.text),['今日','身体','我的']);uni.getStorageSync=previousRead;
console.log('PASS transient appearance read failure preserves active template and three-tab labels');

{
 const declarations=ast.statements.filter(ts.isVariableStatement).flatMap(n=>[...n.declarationList.declarations]);
 const logic=(await transform(['back','save'].map(name=>{const fn=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text===name);return fn?fn.getText(ast):'const '+declarations.find(n=>n.name.getText(ast)===name).getText(ast)+';'}).join('\n'),{loader:'ts'})).code;
 for(const scenario of ['saved','failed','no-stack']){const calls=[],saving={value:false},dirty={value:true},selected={value:'v13'};
 const result=new Function('uni','applyTemplate','saving','dirty','selected','const getCurrentPages=()=>[{},{}];'+logic+';return {save,back};')({showToast:o=>calls.push(o.title),navigateBack:o=>{calls.push('back');if(scenario==='no-stack')o.fail();},switchTab:o=>calls.push(o.url)},value=>{calls.push(value);if(scenario==='failed')throw Error('disk');},saving,dirty,selected);
 result.save();assert.equal(saving.value,false);assert.equal(selected.value,'v13');assert.equal(dirty.value,scenario==='failed');assert.deepEqual(calls,scenario==='failed'?['v13','外观保存失败，请重试']:scenario==='no-stack'?['v13','外观已切换','back','/pages/mine/mine']:['v13','外观已切换','back']);
 }
 assert.match(fs.readFileSync('src/pagesA/mines/appearance.vue','utf8'),/<V13Header[^>]*:back-action="back"/);
}
console.log('PASS actual appearance save/return: failed write retains choice, successful write returns, missing stack recovers to Mine');

{const get=uni.getStorageSync,set=uni.setStorageSync;state.applyTemplate('v13');const before=state.template.value;try{uni.setStorageSync=()=>{};assert.throws(()=>state.applyTemplate('classic'));assert.equal(state.template.value,before);uni.setStorageSync=set;uni.getStorageSync=()=>{throw Error('readback failed');};assert.throws(()=>state.applyTemplate('classic'));assert.equal(state.template.value,before);assert.throws(()=>state.applyTemplate('invalid'));}finally{uni.getStorageSync=get;uni.setStorageSync=set;state.applyTemplate('classic');}}
console.log('PASS silent appearance write/readback failure never applies unconfirmed template; invalid choice rejected');
