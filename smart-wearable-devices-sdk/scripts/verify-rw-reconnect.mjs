import { build } from 'esbuild';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { spawnSync } from 'node:child_process';

const directory = resolve('node_modules/.cache/rw-reconnect-verify');
await mkdir(directory, { recursive: true });
// Isolate each suite's mocked uni/storage and module singletons.
for (const [name, entry] of [
  ['protocol-registry', 'src/sdk/ring-ble/protocolRegistry.parity.ts'],
  ['rw-reconnect', 'tests/rw-reconnect.test.ts']
]) {
  const outfile = resolve(directory, `${name}.mjs`);
  await build({ entryPoints: [entry], bundle: true, platform: 'node', format: 'esm', outfile, logLevel: 'silent' });
  const result = spawnSync(process.execPath, [outfile], { encoding: 'utf8', timeout: 60000 });
  if (result.status !== 0) {
    console.error(result.stdout, result.stderr, result.error || '');
    process.exit(1);
  }
  console.log(`${name}: PASS`);
  if (name === 'rw-reconnect') console.log(result.stdout.trim());
}
