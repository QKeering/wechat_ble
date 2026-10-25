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
