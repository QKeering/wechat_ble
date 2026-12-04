import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
const require = createRequire(import.meta.url);
const storage = new Map([['token', 'old-token'], ['userInfo', { id: 34, phone: '13800006736' }]]);
globalThis.uni = {
  getStorageSync: key => storage.get(key) || '',
  setStorageSync: (key, value) => storage.set(key, value),
  removeStorageSync: key => storage.delete(key),
  closeBluetoothAdapter: () => { throw new Error('Login must not close Bluetooth adapter'); }
};
globalThis.getApp = () => ({ globalData: {} });
let profileCalls = 0;
let profileOverride=null,updateOverride=null;
let disconnectCalls = 0;
const result = await build({ entryPoints: ['src/stores/user.ts'], bundle: true, platform: 'node', format: 'cjs', write: false,
  external: ['vue', 'pinia'], define: { 'import.meta.env': '{}' },
  plugins: [{ name: 'mock-api', setup(b) {
    b.onResolve({ filter: /^@\/common\/api\/(user|device)$/ }, args => ({ path: args.path, external: true }));
    b.onResolve({ filter: /^@\/utils\/accountRingDisconnect$/ }, args => ({ path: args.path, namespace: 'account-disconnect-mock' }));
    b.onLoad({ filter: /.*/, namespace: 'account-disconnect-mock' }, () => ({ contents: 'export const disconnectRingForAccountSwitch = () => globalThis.__disconnectAccountTest();', loader: 'js' }));
  } }] });
const module = { exports: {} };
new Function('module', 'exports', 'require', result.outputFiles[0].text)(module, module.exports, name => {
  if (name === '@/common/api/user') return { getUserInfo: async () => {
    profileCalls++;
    if(profileOverride)return profileOverride();
    assert.equal(storage.get('token'), 'new-token');
    return { id: 99, phone: '13800002019' };
  }, updateUserInfo: async params => updateOverride?updateOverride(params):({}) };
  if (name === '@/common/api/device') return { clearRemoteBindInfoCache() {}, reportDeviceBatteryLog: async () => ({}) };
  return require(name);
});
const { createPinia, setActivePinia } = require('pinia');
setActivePinia(createPinia());
const store = module.exports.useUserStore();
globalThis.__disconnectAccountTest = async () => {
  disconnectCalls++;
  assert.notEqual(storage.get('token'), 'new-token');
};
await store.applyLoginResponse({ token: 'new-token' }, { resetAccountContext: true });
assert.equal(store.token, 'new-token');
assert.equal(storage.get('token'), 'new-token');
assert.equal(store.userInfo.id, 99);
assert.equal(profileCalls, 1);
assert.equal(disconnectCalls, 1);
await store.applyLoginResponse({ token: 'new-token' });
assert.equal(disconnectCalls, 1, 'ordinary login must not disconnect');
console.log('PASS: account reset precedes new token, profile loads under new account, login persists');

const controllerSource = readFileSync('src/composables/useRingBusinessController.ts', 'utf8');
const helper = controllerSource.match(/export const disconnectRingForAccountSwitch = async \(\) => \{[\s\S]*?\n\};/)[0];
const calls = [];
const runDisconnect = new Function('defaultBusinessController', helper.replace('export const ', 'const ') + '\nreturn disconnectRingForAccountSwitch();');
await runDisconnect(null);
await runDisconnect({
  pauseBusinessAutoRefresh: () => calls.push('pause'),
  stopScan: async () => calls.push('stop-scan'),
  disconnect: async () => calls.push('device-disconnect')
});
assert.deepEqual(calls, ['pause', 'stop-scan', 'device-disconnect']);
console.log('PASS: existing controller pause/stop/device-disconnect order; no controller is a no-op');

{
 let rejectOld;store.updateToken('qa-session-A');profileOverride=()=>new Promise((resolve,reject)=>rejectOld=reject);const checking=store.ensureValidLogin();store.updateToken('qa-session-B');store.setUserInfo({id:2,nickName:'QA B'});rejectOld(Error('old request failed'));assert.equal(await checking,false);assert.equal(store.token,'qa-session-B');assert.equal(store.userInfo.id,2);
}
{
 let finish;const old={id:1,nickName:'用户1111',phone:'13800001111'};profileOverride=async()=>old;updateOverride=()=>new Promise(resolve=>finish=resolve);const login=store.applyLoginResponse({token:'qa-session-A',userInfo:old},{wxNickName:'QA nickname'});for(let i=0;i<10&&!finish;i++)await new Promise(setImmediate);assert.equal(typeof finish,'function');store.updateToken('qa-session-B');store.setUserInfo({id:2,nickName:'QA B'});finish({});await login;assert.equal(store.token,'qa-session-B');assert.equal(store.userInfo.id,2);assert.equal(store.userInfo.nickName,'QA B');
}
console.log('PASS actual login races: old validation failure cannot log out new session; delayed nickname completion cannot restore old profile');

{
 let release;globalThis.__disconnectAccountTest=()=>new Promise(resolve=>release=resolve);profileOverride=async()=>({id:3,nickName:'QA new'});updateOverride=null;const oldLogin=store.applyLoginResponse({token:'qa-old-pending'},{resetAccountContext:true});assert.equal(typeof release,'function');await store.applyLoginResponse({token:'qa-new-complete'});release();await oldLogin;assert.equal(store.token,'qa-new-complete');assert.equal(store.userInfo.id,3);
}
{
 let release;globalThis.__disconnectAccountTest=()=>new Promise(resolve=>release=resolve);const oldLogin=store.applyLoginResponse({token:'qa-cancelled-login'},{resetAccountContext:true});store.logout();release();await oldLogin;assert.equal(store.token,'');assert.deepEqual(store.userInfo,{});
}
console.log('PASS actual overlapping login: late disconnect cannot replace newer login or resurrect explicit logout');

for(const payload of [{token:'qa-no-profile'},{token:'qa-no-profile',userInfo:{id:'qa-no-profile',nickName:'bad fallback'}}]){profileOverride=async()=>{throw Error('offline')};await store.applyLoginResponse(payload);assert.equal(store.token,'qa-no-profile');assert.equal(store.userInfo.id,undefined);assert.equal(JSON.stringify(storage.get('userInfo')).includes('qa-no-profile'),false);}
for(const profile of [null,{},[],{id:false},{id:''},{id:0},{id:'qa-no-profile'}]){profileOverride=async()=>profile;await assert.rejects(store.fetchUserInfo(),/用户标识/);assert.equal(store.userInfo.id,undefined);}
profileOverride=async()=>({id:4,nickName:'QA recovered'});await store.fetchUserInfo();assert.equal(store.userInfo.id,4);
console.log('PASS actual profile fallback: credential never becomes user ID, invalid profiles rejected, authoritative profile recovers identity');
