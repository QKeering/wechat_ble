import { build } from 'esbuild';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { spawnSync } from 'node:child_process';

const directory = resolve('node_modules/.cache/unified-battery-display-verify');
await mkdir(directory, { recursive: true });
const outfile = resolve(directory, 'unified-battery-display.mjs');
await build({
  entryPoints: ['tests/unified-battery-display.test.ts'],
  bundle: true,
  platform: 'node',
  format: 'esm',
  outfile,
  logLevel: 'silent',
  tsconfig: 'tsconfig.json'
});
const result = spawnSync(process.execPath, [outfile], { encoding: 'utf8', timeout: 60000 });
if (result.status !== 0) {
  console.error(result.stdout, result.stderr, result.error || '');
  process.exit(1);
}
console.log(result.stdout.trim());

const {readFileSync}=await import('node:fs'),{transform}=await import('esbuild');
const source=readFileSync('src/composables/useUnifiedBatteryDisplay.ts','utf8');const a=source.indexOf('const getBatteryStatus ='),b=source.indexOf('const normalizeObservedAt',a);
const code=(await transform(source.slice(a,b),{loader:'ts'})).code;const status=new Function(code+';return getBatteryStatus;')();
const {default:assert}=await import('node:assert/strict');
for(const value of [null,undefined,'','   ',false,true,[],[0],{}])assert.equal(status({chargingStatus:value}),undefined);
assert.equal(status({chargingStatus:0}),'未充电');assert.equal(status({chargingStatus:1}),'充电中');assert.equal(status({chargingStatus:2}),'已充满');
console.log('PASS actual charge-state parser: absent/non-scalar state is unknown; explicit0/1/2 retained');
