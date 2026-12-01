import fs from 'node:fs';
import path from 'node:path';
const root = path.resolve('dist/build/mp-weixin');
const app = JSON.parse(fs.readFileSync(path.join(root, 'app.json'), 'utf8'));
const exts = ['.js', '.json', '.wxml', '.wxss'];
const groups = app.subPackages || [];
const inSub = n => groups.some(g => n.startsWith(g.root + '/'));
const resolveRef = (file, ref, ext) => path.posix.normalize(ref.startsWith('/') ? ref.slice(1) : path.posix.join(path.posix.dirname(file), ref)) + (ref.endsWith(ext) ? '' : ext);
const read = n => fs.readFileSync(path.join(root, n), 'utf8');
const exists = n => fs.existsSync(path.join(root, n));
function edges(n) {
  const s = read(n), out = [];
  if (n.endsWith('.js')) for (const m of s.matchAll(/["']((?:\.\.?\/|\/)[^"']+\.js)["']/g)) {
    if (m[1].startsWith('.') || m[1].startsWith('/')) out.push(resolveRef(n, m[1], '.js'));
  }
  if (n.endsWith('.json')) for (const ref of Object.values(JSON.parse(s).usingComponents || {})) {
    if (!ref.startsWith('plugin:')) for (const ext of exts) {
      const dep = resolveRef(n, ref, ext);
      // Uni may omit empty component stylesheets.
      if (ext !== '.wxss' || exists(dep)) out.push(dep);
    }
  }
  if (n.endsWith('.wxss')) for (const m of s.matchAll(/@import\s*["']([^"']+)/g)) out.push(resolveRef(n, m[1], '.wxss'));
  if (n.endsWith('.wxml')) for (const m of s.matchAll(/<(?:import|include)[^>]*src=["']([^"']+)/g)) out.push(resolveRef(n, m[1], '.wxml'));
  return out;
}
function reachable(seeds) {
  const seen = new Set(), todo = [...seeds];
  while (todo.length) {
    const n = todo.pop();
    if (seen.has(n) || !exists(n)) continue;
    seen.add(n); todo.push(...edges(n));
  }
  return seen;
}
const seeds = pages => pages.flatMap(p => exts.map(ext => p + ext));
// Keep bootstrap and all main-page dependencies in the main package.
const main = reachable(['app.js', 'app.json', 'app.wxss', ...seeds(app.pages)]);
// Existing main-page component imports may originate under a subpackage in
// source. Hoist those dependencies so main never requires an unloaded package.
const hoisted = new Set([...main].filter(inSub));
const plans = groups.map(g => {
  const reached = reachable(seeds(g.pages.map(p => g.root + '/' + p)));
  const moved = new Set([...reached].filter(n => !main.has(n) && !inSub(n)));
  return { group: g.root, reached, moved };
});
plans.unshift({ group: '', reached: main, moved: new Set() });
const originals = new Map();
for (const { reached } of plans) for (const n of reached) if (!originals.has(n)) originals.set(n, read(n));
const removed = new Set(hoisted);
for (const { group, reached, moved } of plans) {
  const destination = n => hoisted.has(n) ? `__main_shared/${n}` : moved.has(n) ? `${group}/__shared/${n}` : n;
  const refFor = (n, ref, ext, stripExt = false) => {
    const target = resolveRef(n, ref, ext);
    let rel = path.posix.relative(path.posix.dirname(destination(n)), destination(target));
    if (!rel.startsWith('.')) rel = './' + rel;
    return stripExt ? rel.slice(0, -ext.length) : rel;
  };
  for (const n of reached) {
    if (group && !moved.has(n) && !n.startsWith(group + '/')) continue;
    let s = originals.get(n);
    if (n.endsWith('.js')) s = s.replace(/(["'])((?:\.\.?\/|\/)[^"']+\.js)\1/g,
      (_, q, ref) => `${q}${refFor(n, ref, '.js')}${q}`);
    if (n.endsWith('.json')) {
      const json = JSON.parse(s);
      for (const [key, ref] of Object.entries(json.usingComponents || {})) if (!ref.startsWith('plugin:')) json.usingComponents[key] = refFor(n, ref, '.js', true);
      s = JSON.stringify(json);
    }
    if (n.endsWith('.wxss')) s = s.replace(/(@import\s*)(["'])([^"']+)\2/g, (_, start, q, ref) => `${start}${q}${refFor(n, ref, '.wxss')}${q}`);
    if (n.endsWith('.wxml')) s = s.replace(/(<(?:import|include)[^>]*src=)(["'])([^"']+)\2/g, (_, start, q, ref) => `${start}${q}${refFor(n, ref, '.wxml')}${q}`);
    const dest = path.join(root, destination(n));
    fs.mkdirSync(path.dirname(dest), { recursive: true }); fs.writeFileSync(dest, s);
    if (moved.has(n)) removed.add(n);
  }
}
let saved = 0;
for (const n of removed) { saved += fs.statSync(path.join(root, n)).size; fs.unlinkSync(path.join(root, n)); }
// Verify every resolved JS/component/style dependency before accepting output.
const allSeeds = ['app.js', 'app.json', 'app.wxss', ...seeds(app.pages), ...groups.flatMap(g => seeds(g.pages.map(p => g.root + '/' + p)))];
for (const n of reachable(allSeeds)) for (const dep of edges(n)) {
  if (!exists(dep)) throw new Error(`Missing relocated dependency: ${n} -> ${dep}`);
  if (!inSub(n) && inSub(dep)) throw new Error(`Main package depends on subpackage: ${n} -> ${dep}`);
}
console.log(`Relocated ${removed.size} subpackage-only files; main package saved ${saved} bytes.`);
