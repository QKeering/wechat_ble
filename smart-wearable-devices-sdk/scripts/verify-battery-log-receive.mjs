import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
const calls = [];
let fail = false;
const result = await build({ entryPoints: ['src/utils/deviceBatteryLog.ts'], bundle: true, platform: 'node', format: 'cjs', write: false,
  plugins: [{ name: 'mock-report', setup(b) { b.onResolve({ filter: /common\/api\/device$/ }, () => ({ path: 'mock-api', external: true })); } }] });
const module = { exports: {} }, require = createRequire(import.meta.url);
new Function('module', 'exports', 'require', result.outputFiles[0].text)(module, module.exports, name => name === 'mock-api'
  ? { reportDeviceBatteryLog: async p => { calls.push(p); if (fail) throw new Error('network'); } } : require(name));
let storedUser = { id: 34 };
const storage = {};
globalThis.uni = {
  getStorageSync: key => key === 'token' ? 'test-token' : key === 'userInfo' ? storedUser : storage[key],
  setStorageSync: (key, value) => { storage[key] = value; },
  removeStorageSync: key => { delete storage[key]; }
};
const { reportReceivedBatteryLog, reportRealBatteryLog } = module.exports;
const tick = () => new Promise(resolve => setTimeout(resolve, 0));
const device = { protocol: 'rw', deviceId: 'random', mac: '46:00:00:00:12:D9' };
reportReceivedBatteryLog({ type: 'battery', protocol: 'rw', battery: 45 }, device);
reportReceivedBatteryLog({ type: 'battery', protocol: 'rw', battery: 45 }, device);
await tick();
assert.equal(calls.length, 1);
assert.equal(calls[0].deviceMac, '46:00:00:00:12:D9');
reportReceivedBatteryLog({ type: 'battery', battery: 44 }, device);
await tick();
assert.equal(calls.length, 2);
reportReceivedBatteryLog({
  type: 'qkeer_v2_last_data',
  protocol: 'rw',
  batteryLevel: 43,
  receivedAt: Date.now()
}, device);
await tick();
assert.equal(calls.length, 3);
assert.equal(calls[2].realBattery, 43);
assert.equal(calls[2].source, 'rw-battery-embedded');
reportReceivedBatteryLog({ type: 'battery', battery: 101 }, device);
reportReceivedBatteryLog({ type: 'heart_rate', battery: 30 }, device);
reportReceivedBatteryLog({ type: 'battery', battery: 40 }, { deviceId: 'random' });
await tick();
assert.equal(calls.length, 3);
reportReceivedBatteryLog(
  { type: 'battery', protocol: 'legacy', battery: 0 },
  { mac: 'B0:05:F0:01:07:9E', name: 'QKeerL19_9527', protocol: 'legacy' }
);
await tick();
assert.equal(calls[3].realBattery, 0);
assert.equal(calls[3].source, 'l19-battery-received');
storedUser = { user_id: 35 };
await reportReceivedBatteryLog({ type: 'battery', protocol: 'rw', battery: 33 }, { protocol: 'rw', deviceId: '46:00:00:00:12:D9' });
assert.equal(calls[4].userId, '35');
assert.equal(calls[4].deviceMac, '46:00:00:00:12:D9');
storedUser = {};
await reportReceivedBatteryLog({ type: 'battery', protocol: 'rw', battery: 36 }, { protocol: 'rw', deviceId: '46:00:00:00:12:D9' });
assert.equal(calls[5].realBattery, 36);
assert.equal('userId' in calls[5], false);
storedUser = { id: 34 };
fail = true;
let failures = 0;
const options = { userId: 34, mac: device.mac, battery: 20, onFailure: () => failures++ };
const failureStart = calls.length;
assert.equal(await reportRealBatteryLog(options), false);
assert.equal(failures, 1);
assert.equal(storage['qkeer:device-battery-log-outbox'].length, 1, 'failed uploads must be retained locally');
fail = false;
assert.equal(await reportRealBatteryLog(options), true, 'failed writes must be retryable');
assert.equal(storage['qkeer:device-battery-log-outbox'], undefined, 'a later live packet must replay the retained upload');
assert.equal(calls.slice(failureStart).filter(call => call.realBattery === 20).length, 3, 'failed, replayed and current uploads are all attempted');
console.log('PASS: RW/L19 received battery, stable MAC, dedup, changed/zero battery, status rejection and persisted retry');
