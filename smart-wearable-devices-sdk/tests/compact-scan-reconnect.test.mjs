import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
import ts from 'typescript';
const source = fs.readFileSync('src/utils/scanIdentityCompatibility.ts', 'utf8');
const load = () => {
  const exports = {};
  vm.runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText, { exports });
  return exports;
};
const id = '61:77:E6:D8:FA:E8', mac = '64:61:77:E6:D8:FA';
const args = [id, mac, mac, id, '10FFE8FAD8E6776164', 1000, 1100, 500];
let api = load();
assert.equal(api.matchesScanIdentityPair(id, mac, id), false);
assert.equal(api.restoreCompactScanIdentityPair(...args), true);
assert.equal(api.matchesScanIdentityPair(id, mac, id), true);
// A cold process reconstructs from fresh broadcast evidence, not saved aliases.
api = load();
assert.equal(api.matchesScanIdentityPair(id, mac, id), false);
assert.equal(api.restoreCompactScanIdentityPair(...args), true);
for (const [index, value] of [[0,'61:77:E6:D8:FA:E9'],[1,'64:61:77:E6:D8:FB'],
  [2,id],[3,mac],[4,'11FFE8FAD8E6776164'],[4,'10FFE8FAD8E677616400'],
  [4,''],[5,0],[5,2000],[6,2000]]) {
  const changed = [...args]; changed[index] = value;
  const isolated = load();
  assert.equal(isolated.restoreCompactScanIdentityPair(...changed), false, String([index,value]));
  assert.equal(isolated.matchesScanIdentityPair(id, mac, id), false);
}
const sdk = fs.readFileSync('src/composables/useRingBleSdk.ts', 'utf8');
assert(sdk.includes('const candidateStableMac = getTrustedScannedAdvertisedMac(candidate) || strictBoundMac'));
console.log('PASS compact broadcast cold-start reconstruction and mismatched/stale evidence rejection');
