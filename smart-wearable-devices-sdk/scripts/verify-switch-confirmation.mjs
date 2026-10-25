import assert from 'node:assert/strict';
import { build } from 'esbuild';
const result = await build({ entryPoints: ['src/pages/login/switchConfirmation.ts'], bundle: true,
  platform: 'node', format: 'cjs', write: false });
const module = { exports: {} };
let timers;
const resetTimers = () => { timers = new Map(); };
new Function('module', 'exports', 'setTimeout', 'clearTimeout', result.outputFiles[0].text)(
  module, module.exports,
  (fn, delay) => { const id = Symbol(); timers.set(id, { fn, delay }); return id; },
  id => timers.delete(id)
);
const confirm = module.exports.confirmWechatAccountSwitch;
const fire = delay => {
  const entry = [...timers].find(([, timer]) => timer.delay === delay);
  assert.ok(entry, `timer ${delay}`);
  timers.delete(entry[0]); entry[1].fn();
};
for (const outcome of ['confirm', 'cancel', 'fail', 'throw', 'timeout']) {
  resetTimers();
  const events = [];
  globalThis.uni = { showModal() { throw new Error('native wx API should be preferred'); } };
  globalThis.wx = { showModal(options) {
    if (outcome === 'throw') throw new Error('native failure');
    if (outcome === 'fail') options.fail({});
    if (outcome === 'confirm' || outcome === 'cancel') {
      options.success({ confirm: outcome === 'confirm' });
      options.fail({}); // Duplicate late callback must not change the result.
    }
    // Real callback APIs need not return a Promise.
    return undefined;
  } };
  const pending = confirm('159****6736', '159****2019', event => events.push(event));
  const rejection = ['fail', 'throw', 'timeout'].includes(outcome)
    ? assert.rejects(pending, /确认/) : null;
  fire(100);
  if (outcome === 'timeout') fire(120000);
  if (rejection) await rejection;
  else assert.equal(await pending, outcome === 'confirm');
  assert.equal(events.length, 2);
  assert.equal(timers.size, 0);
  assert.ok(!JSON.stringify(events).includes('159'));
}
delete globalThis.wx;
resetTimers();
globalThis.uni = { showModal: options => options.success({ confirm: true }) };
const fallback = confirm('old', 'new');
fire(100);
assert.equal(await fallback, true);
console.log('PASS: native callback confirm/cancel/fail/throw/timeout, duplicate callbacks, uni fallback');
