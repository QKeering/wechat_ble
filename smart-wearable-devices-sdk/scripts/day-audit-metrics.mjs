import fs from 'node:fs';
const dir = '.tmp-audit-2026-09-08';
const s = JSON.parse(fs.readFileSync(`${dir}/summary.json`));
const rows = fs.readdirSync(dir).filter(f=>/^page-\d+\.json$/.test(f)).flatMap(f=>JSON.parse(fs.readFileSync(`${dir}/${f}`)).rows).filter(r=>r.created_at.startsWith(s.day));
for (const r of rows) { try { r.d=JSON.parse(r.details_json); } catch {r.d={};} }
const count = xs => Object.entries(xs.reduce((o,k)=>(o[k]=(o[k]||0)+1,o),{}));
const stats = xs => { xs=xs.filter(Number.isFinite).sort((a,b)=>a-b); return {n:xs.length,min:xs[0],p50:xs[Math.floor(xs.length*.5)],p95:xs[Math.min(xs.length-1,Math.floor(xs.length*.95))],max:xs.at(-1)}; };
const finishes = rows.filter(r=>r.event==='data_sync_finish');
console.log('backend per device', JSON.stringify([...new Set(finishes.map(r=>r.d.device_mac))].map(mac=>{
 const rs=finishes.filter(r=>r.d.device_mac===mac);return {mac,protocol:rs[0].d.protocol,batches:rs.length,sessions:new Set(rs.map(r=>r.d.upload_session_id)).size,timeMs:stats(rs.map(r=>r.d.elapsed_ms)),failCount:rs.reduce((a,r)=>a+(r.d.fail_count||0),0),health:rs.reduce((a,r)=>a+(r.d.health_count||0),0),sleep:rs.reduce((a,r)=>a+(r.d.sleep_count||0),0),status:count(rs.map(r=>r.d.data_status)),last:rs.sort((a,b)=>a.id-b.id).at(-1).client_time};
}),null,2));
console.log('init failures', count(rows.filter(r=>r.event==='legacy-bluetooth-init-failed').map(r=>r.d.platform||'unknown')));
console.log('latest login',count(s.login.filter(r=>r.build?.includes('fbeeaef05d')).map(r=>r.event)));
console.log('page connect fail', count(rows.filter(r=>r.event==='connect-page-fail').map(r=>r.d.message||'truncated')));
for(const event of ['legacy-local-data-upload-batch-build-slow','legacy-home-history-read-result','home-sync-foreground-budget-released','wait-timeout','upload-http-result','legacy-home-fresh-battery-result','business-sync-background-result']){
 const rs=rows.filter(r=>r.event===event);
 const compact=rs.map(r=>({time:r.client_time,...Object.fromEntries(Object.entries(r.d).filter(([k])=>!['appBuild','snapshot','appInstanceId','buildId'].includes(k)))}));
 console.log(event, JSON.stringify(compact).slice(0,6500));
}
fs.writeFileSync(`${dir}/metrics.json`,JSON.stringify({backend:finishes.map(r=>({time:r.client_time,...r.d})),backendTimeMs:stats(finishes.map(r=>r.d.elapsed_ms))}));
