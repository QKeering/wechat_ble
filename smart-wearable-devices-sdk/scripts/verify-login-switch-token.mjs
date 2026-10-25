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
    assert.equal(storage.get('token'), 'new-token');
    return { id: 99, phone: '13800002019' };
  }, updateUserInfo: async () => ({}) };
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
