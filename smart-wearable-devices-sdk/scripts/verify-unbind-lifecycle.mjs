import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { mkdir } from 'node:fs/promises';
import { build } from 'esbuild';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';

const directory = resolve('node_modules/.cache/unbind-lifecycle');
await mkdir(directory, { recursive: true });
const outfile = resolve(directory, 'workflows.mjs');
await build({ entryPoints: ['src/sdk/ring-ble/legacy/workflows.ts'], bundle: true, platform: 'node', format: 'esm', outfile, logLevel: 'silent' });
const { disconnectLegacyRing } = await import(pathToFileURL(outfile));
for (const result of [{ deferred: true }, { errCode: 10008, errMsg: 'closeBLEConnection:fail' }]) {
  let cleared = false;
  await assert.rejects(disconnectLegacyRing({ disconnect: async () => result }, { onDeviceReady: () => { cleared = true; } }, 'fixture'));
  assert.equal(cleared, false, 'A deferred/failed native disconnect must retain runtime identity');
}
let cleared = false;
await disconnectLegacyRing({ disconnect: async () => ({ errCode: 10006 }) }, { onDeviceReady: () => { cleared = true; } }, 'fixture');
assert.equal(cleared, true, 'Already disconnected can safely clear runtime');

// Execute the actual page handler with controlled native/network outcomes.
const page = readFileSync('src/pagesA/mines/device.vue', 'utf8').replace(/\r\n/g, '\n');
const handler = page.match(/const confirmBind = async \(\) => \{([\s\S]*?)\n\};\n\nconst formatMetricValue/);
assert.ok(handler, 'Actual unbind handler is available');
const makeHandler = new Function('deps', `const {devicePageOwner,devicePageActive,busyText,userStore,ringStore,boundInfo,singleReadResults,lastActionText,controller,unbind,clearFrontendRingBindingState,getBoundRingIdentity,getDeviceIdentityCacheMacFromDevice,appendRingDiagnosticLog,formatBleErrorMessage,uni}=deps;return async()=>{${handler[1]}}`);
for (const failure of ['disconnect', 'backend', null]) {
  const calls = [], notifications = [];
  const deps = {
    devicePageOwner:()=> 'qa-owner',devicePageActive:true,busyText: { value: '' }, userStore: { normalMac: 'fixture-mac', updateIsUnbinding: value => calls.push(['unbinding', value]) }, ringStore: {},
    boundInfo: { value: { mac: 'fixture-mac' } }, singleReadResults: { value: {} }, lastActionText: { value: '' },
    controller: { stopScan: async () => calls.push(['stop']), disconnect: async () => { calls.push(['disconnect']); if (failure === 'disconnect') throw Error('sync-active'); deps.userStore.normalMac = ''; } },
    unbind: async ({ mac }) => { assert.equal(mac, 'fixture-mac', 'Identity survives runtime reset'); calls.push(['backend']); if (failure === 'backend') throw Error('network'); },
    clearFrontendRingBindingState: async () => calls.push(['clear']), getBoundRingIdentity: device => device?.mac || '', getDeviceIdentityCacheMacFromDevice: () => '',
    appendRingDiagnosticLog: () => {}, formatBleErrorMessage: error => error.message,
    uni: { showToast: value => notifications.push(value.title), showModal: value => notifications.push(value.title) }
  };
  await makeHandler(deps)();
  assert.equal(calls.some(([event]) => event === 'clear'), !failure);
  assert.deepEqual(notifications, [failure ? '解绑未完成' : '已解绑']);
  assert.deepEqual(calls.at(-1), ['unbinding', false], 'Completion releases unbinding immediately');
  if (failure === 'disconnect') assert.equal(calls.some(([event]) => event === 'backend'), false);
}
console.log('PASS: deferred/failed disconnect preserves runtime; unbind errors retain binding; successful unbind releases immediately and preserves captured identity');
for(const changeAt of ['stop','disconnect','backend','backend-error']){
 let owner='A';const calls=[],notices=[];const change=()=>{owner='B';};
 const deps={devicePageOwner:()=>owner,devicePageActive:true,busyText:{value:''},userStore:{normalMac:'old-device',updateIsUnbinding:value=>calls.push(['flag',owner,value])},ringStore:{},boundInfo:{value:{mac:'old-device'}},singleReadResults:{value:{}},lastActionText:{value:''},controller:{stopScan:async()=>{calls.push(['stop']);if(changeAt==='stop')change();},disconnect:async()=>{calls.push(['disconnect']);if(changeAt==='disconnect')change();}},unbind:async()=>{calls.push(['backend']);if(changeAt.startsWith('backend'))change();if(changeAt==='backend-error')throw Error('old failure');},clearFrontendRingBindingState:async()=>calls.push(['clear']),getBoundRingIdentity:value=>value.mac,getDeviceIdentityCacheMacFromDevice:()=>'',appendRingDiagnosticLog:()=>{},formatBleErrorMessage:error=>error.message,uni:{showToast:()=>notices.push('toast'),showModal:()=>notices.push('modal')}};
 await makeHandler(deps)();assert.equal(owner,'B');assert.ok(!calls.some(([type])=>type==='clear'));assert.deepEqual(notices,[]);assert.equal(deps.boundInfo.value.mac,'old-device');assert.ok(!calls.some(([type,session])=>type==='flag'&&session==='B'));
 assert.equal(calls.some(([type])=>type==='backend'),changeAt.startsWith('backend'));
 if(changeAt==='stop')assert.ok(!calls.some(([type])=>type==='disconnect'));
}
console.log('PASS actual unbind account races: switched owner after stop/disconnect/backend/old failure cannot continue next stage, clear current binding, show stale result or change new owner flag');
