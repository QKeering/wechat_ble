import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
const result = await build({ entryPoints: ['src/composables/useRingMetricReadings.ts'], bundle: true, platform: 'node', format: 'cjs', write: false, define: { 'import.meta.env': '{}' } });
const module = { exports: {} };
new Function('module', 'exports', 'require', result.outputFiles[0].text)(module, module.exports, createRequire(import.meta.url));
const { getSubmitDeviceMac } = module.exports;
for (const ios of [false, true]) {
  const store = { deviceInfo: { protocol: 'legacy', deviceId: '2C:D0:28:D2:49:AF', mac: '2C:D0:28:D2:49:AF', uniMacId: 'B0:05:F0:01:07:9E' } };
  assert.equal(getSubmitDeviceMac(store, ios), 'B0:05:F0:01:07:9E');
  assert.equal(store.deviceInfo.deviceId, '2C:D0:28:D2:49:AF', 'BLE transport identity must not change');
}
assert.equal(getSubmitDeviceMac({ deviceInfo: { protocol: 'legacy', deviceId: 'B0:06:02:25:12:5D' } }, false), 'B0:06:02:25:12:5D');
assert.equal(getSubmitDeviceMac({ deviceInfo: { protocol: 'rw', deviceId: 'random', mac: '46:00:00:00:12:D9' } }, false), '46:00:00:00:12:D9');
assert.equal(getSubmitDeviceMac({ deviceInfo: { protocol: 'rw', deviceId: 'random' } }, false), '');
console.log('PASS: HarmonyOS/iOS stable submission MAC, L19 transport unchanged, RW unchanged');
