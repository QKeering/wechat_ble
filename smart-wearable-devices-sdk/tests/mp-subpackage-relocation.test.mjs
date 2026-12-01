import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import assert from 'node:assert/strict';
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'qkeer-subpackage-test-'));
const artifact = path.join(tmp, 'dist/build/mp-weixin');
const write = (n, value) => { const p = path.join(artifact, n); fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, value); };
try {
  write('app.json', JSON.stringify({ pages: ['pages/home'], subPackages: [{ root: 'feature', pages: ['detail'] }] }));
  write('app.js', 'require("./shared/core.js");');
  write('shared/core.js', 'exports.value=1;');
  write('pages/home.js', 'require("../shared/core.js");');
  write('pages/home.json', JSON.stringify({ usingComponents: { card: '/feature/card' } }));
  write('feature/card.js', 'require("../shared/core.js");');
  write('feature/card.json', '{"component":true}');
  write('feature/card.wxml', '<view/>'); // Empty stylesheets are legitimately omitted.
  write('feature/detail.js', 'require("../shared/feature.js");const card=()=>"./card.js";');
  write('feature/detail.json', '{"usingComponents":{"card":"./card"}}');
  write('shared/feature.js', 'require("./core.js");exports.value=2;');
  execFileSync(process.execPath, [path.resolve('scripts/optimize-mp-subpackages.mjs')], { cwd: tmp });
  assert(!fs.existsSync(path.join(artifact, 'shared/feature.js')));
  assert(fs.existsSync(path.join(artifact, 'feature/__shared/shared/feature.js')));
  assert(fs.existsSync(path.join(artifact, '__main_shared/feature/card.js')));
  assert(!fs.existsSync(path.join(artifact, 'feature/card.js')));
  assert.equal(JSON.parse(fs.readFileSync(path.join(artifact, 'pages/home.json'))).usingComponents.card, '../__main_shared/feature/card');
  assert(fs.readFileSync(path.join(artifact, 'feature/detail.js'), 'utf8').includes('./__shared/shared/feature.js'));
  assert(fs.readFileSync(path.join(artifact, 'feature/detail.js'), 'utf8').includes('../__main_shared/feature/card.js'));
  assert(fs.readFileSync(path.join(artifact, 'feature/__shared/shared/feature.js'), 'utf8').includes('../../../shared/core.js'));
  console.log('PASS subpackage-only relocation, shared main dependency, main component hoist and missing optional CSS');
} finally { fs.rmSync(tmp, { recursive: true, force: true }); }
