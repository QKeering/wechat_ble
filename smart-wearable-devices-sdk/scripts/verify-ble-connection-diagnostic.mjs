import assert from 'node:assert/strict';
import { build } from 'esbuild';
const bundle = await build({ entryPoints: ['src/utils/bleConnectionDiagnostic.ts'], bundle: true, platform: 'node', format: 'cjs', write: false });
const mod = { exports: {} };
new Function('module', 'exports', bundle.outputFiles[0].text)(mod, mod.exports);
const { describeBleConnectionError, probeBleConnectionState } = mod.exports;
const error = Object.assign(new Error('native failure'), { errCode: 10003, token: 'secret', data: { phone: 'secret' } });
const detail = describeBleConnectionError(error);
assert.equal(detail.errCode, 10003);
assert.equal(detail.message, 'native failure');
assert.ok(detail.stack.includes('native failure'));
assert.ok(!JSON.stringify(detail).includes('secret'));
for (const mode of ['success', 'failed', 'throw', 'timeout']) {
  let callbacks;
  globalThis.uni = { getBluetoothAdapterState(options) {
    callbacks = options;
    if (mode === 'success') options.success({ available: true, discovering: false });
    if (mode === 'failed') options.fail(error);
    if (mode === 'throw') throw error;
  } };
  const records = [];
  await new Promise(resolve => {
    assert.equal(probeBleConnectionState(result => { records.push(result); resolve(); }), undefined);
  });
  assert.equal(records[0].status, mode === 'throw' ? 'threw' : mode);
  callbacks.success({ available: false });
  assert.equal(records.length, 1);
}
console.log('PASS: raw error whitelist, stack, native state success/failure/throw/timeout, late callback ignored');
