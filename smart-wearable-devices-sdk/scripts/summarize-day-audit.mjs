import fs from 'node:fs';
const day = process.argv[2];
const dir = `.tmp-audit-${day}`;
const map = new Map();
for (const name of fs.readdirSync(dir).filter(n => /^page-\d+\.json$/.test(n))) {
  for (const r of JSON.parse(fs.readFileSync(`${dir}/${name}`)).rows) if (r.created_at.startsWith(day)) map.set(r.id, r);
}
const rows = [...map.values()].sort((a,b) => a.id-b.id);
const counts = list => Object.entries(list.reduce((acc, v) => (acc[v] = (acc[v] || 0)+1, acc), {})).sort((a,b)=>b[1]-a[1]);
let truncated = 0;
const instances = new Map();
for (const r of rows) {
  try { r.d = JSON.parse(r.details_json); } catch { r.d = {}; truncated++; }
  const id = r.d.appInstanceId;
  if (id) {
    const instance = instances.get(id) || {};
    instance.build = r.d.buildId || r.d.appBuild?.buildId || instance.build;
    instance.platform = r.d.platform || instance.platform;
    instances.set(id, instance);
  }
}
const compact = r => ({ id: r.id, serverTime: r.created_at, time: r.client_time, event: r.event, userId: r.user_id,
  instance: r.d.appInstanceId, build: r.d.buildId || r.d.appBuild?.buildId,
  detail: Object.fromEntries(Object.entries(r.d).filter(([k])=>!['appBuild','buildId','appInstanceId'].includes(k))) });
const output = { day, count: rows.length, first: rows[0]?.created_at, last: rows.at(-1)?.created_at, truncated,
  sources: counts(rows.map(r=>r.source)), events: counts(rows.map(r=>r.event)), instances: [...instances],
  login: rows.filter(r=>r.source==='LOGIN').map(compact),
  failures: rows.filter(r=> /fail|conflict|timeout|insufficient|cancelled|cooldown/.test(r.event)).map(compact),
  successes: rows.filter(r=>/success|complete|finish|verified/.test(r.event)).map(compact)
};
fs.writeFileSync(`${dir}/summary.json`, JSON.stringify(output));
console.log(JSON.stringify({ ...output, login: output.login.map(r=>({time:r.time,event:r.event,build:r.build,detail:r.detail})), failures: undefined, successes: undefined, instances: undefined, events: output.events.slice(0,65) }, null, 2));
