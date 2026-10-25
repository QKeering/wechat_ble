import { readFileSync } from 'node:fs';
import { resolve, dirname } from 'node:path';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const root = resolve('dist/build/mp-weixin');
const noop = () => {};
const vendor = { defineComponent: x => x, ref: value => ({ value }), computed: fn => ({ get value() { return fn(); } }),
  watch: () => noop, onHide: noop, onBeforeUnmount: noop, _export_sfc: x => x,
  t: String, e: (...args) => Object.assign({}, ...args), f: (rows, fn) => (rows || []).map(fn),
  o: fn => fn, n: String, unref: x => x?.value ?? x, index: {} };
const store = { deviceInfo: {}, receivedData: [], normalizedData: [] };
const sdk = { deviceInfo: { value: {} }, isConnected: { value: false }, adapter: { protocol: 'rw' } };
const cache = new Map();
let page;
const load = path => {
  path = path.replaceAll('\\', '/');
  if (path.endsWith('/common/vendor.js')) return vendor;
  if (path.endsWith('/composables/useRingBLE.js')) return { useRingBLE: () => ({}) };
  if (path.endsWith('/composables/useRingBleStoreSdk.js')) return { useRingBleStoreSdk: () => sdk };
  if (path.endsWith('/stores/ring.js')) return { useRingStore: () => store };
  if (path.endsWith('/stores/user.js')) return { useUserStore: () => store };
  if (path.endsWith('/utils/ringDiagnosticLog.js')) return { appendRingDiagnosticLog: noop };
  if (cache.has(path)) return cache.get(path);
  const exports = {}; cache.set(path, exports);
  vm.runInNewContext(readFileSync(path, 'utf8'), { exports, require: name => load(resolve(dirname(path), name)),
    wx: { createPage: value => { page = value; } }, uni: {}, console, setTimeout, clearTimeout,
    ArrayBuffer, Uint8Array, Date }, { filename: path });
  return exports;
};
load(resolve(root, 'pagesA/mines/bleCommandDebug.js'));
assert(page);
const render = page.setup({});
const first = render({}, {});
assert(first && Object.keys(first).length);
const heartModule = load(resolve(root, 'pagesA/mines/rwHeartHistoryDebug.js'));
assert.equal(typeof heartModule.createRwHeartHistoryDiagnostic, 'function');
const pageCode = readFileSync(resolve(root, 'pagesA/mines/bleCommandDebug.js'), 'utf8');
assert(!/await\s*["']\.\/rwHeartHistoryDebug\.js["']/.test(pageCode), 'dynamic import must not compile to a path string');
assert(/require\(["']\.\/rwHeartHistoryDebug\.js["']\)/.test(pageCode), 'page must load the actual module');
assert.equal(typeof heartModule.createRwHeartHistoryDiagnostic({}).run, 'function');
console.log('Compiled BLE page first render + real heart-history export and construction: PASS');
