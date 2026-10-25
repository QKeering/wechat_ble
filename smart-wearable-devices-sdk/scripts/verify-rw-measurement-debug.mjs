import { build } from 'esbuild';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { spawnSync } from 'node:child_process';
const directory = resolve('node_modules/.cache/rw-measurement-debug');
await mkdir(directory, { recursive: true });
for (const test of ['rw-measurement-debug', 'rw-sdk-diagnostics']) {
  const outfile = resolve(directory, `${test}.mjs`);
  await build({ entryPoints: [`tests/${test}.test.ts`], bundle: true, platform: 'node', format: 'esm', outfile, logLevel: 'silent' });
  const result = spawnSync(process.execPath, [outfile], { encoding: 'utf8', timeout: 30000 });
  console.log(result.stdout);
  if (result.status !== 0) { console.error(result.stderr, result.error || ''); process.exit(1); }
}
