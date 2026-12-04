import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';
import { transform } from 'esbuild';

const source = readFileSync('src/pages/health/health.vue', 'utf8').split('<script setup lang="ts">')[1].split('</script>')[0];
const ast = ts.createSourceFile('health.ts', source, ts.ScriptTarget.Latest, true);
let initializer;
for (const statement of ast.statements) {
  if (!ts.isVariableStatement(statement)) continue;
  for (const declaration of statement.declarationList.declarations) {
    if (declaration.name.getText(ast) === 'jumpMeasureDetail') initializer = declaration.initializer.getText(ast);
  }
}
assert.ok(initializer, 'Test must execute the production measurement entry function');
const compiled = await transform(`const entry=${initializer};`, { loader: 'ts', target: 'es2022' });
const names = ['userStore', 'getBindInfo', 'hasBoundRingIdentity', 'clearFrontendRingBindingState', 'ringStore', 'uni', 'connectedDeviceId', 'normalMac', 'iosMacId'];
const create = new Function(...names, `${compiled.code};return entry;`);

async function scenario(fetch) {
  const user = { token: 'account-a', deviceInfo: {} };
  const effects = { clears: 0, routes: [], toasts: [] };
  const entry = create(user, () => fetch(user), value => Boolean(value?.mac), async () => { effects.clears++; }, {},
    { showToast: value => effects.toasts.push(value.title), $uv: { route: value => effects.routes.push(value) } },
    { value: '' }, { value: '' }, { value: '' });
  await entry();
  return effects;
}

const unavailable = await scenario(async () => { throw Error('offline'); });
assert.equal(unavailable.clears, 0, 'Network failure must not clear a binding');
assert.deepEqual(unavailable.routes, []);
assert.equal(unavailable.toasts.length, 1);

const unbound = await scenario(async () => null);
assert.equal(unbound.clears, 1, 'Confirmed unbound response retains explicit cleanup');
assert.deepEqual(unbound.routes, []);

const bound = await scenario(async () => ({ mac: 'SYNTHETIC' }));
assert.equal(bound.clears, 0);
assert.deepEqual(bound.routes, ['/pagesA/healths/deviceData']);

for (const failure of [false, true]) {
  const changed = await scenario(async user => { user.token = 'account-b'; if (failure) throw Error('offline'); return null; });
  assert.deepEqual(changed, { clears: 0, routes: [], toasts: [] }, 'A previous account response must have no current-account effects');
}
console.log('PASS: production measurement entry preserves binding on failure, cleans confirmed unbound, opens bound flow, and ignores switched-account results');
