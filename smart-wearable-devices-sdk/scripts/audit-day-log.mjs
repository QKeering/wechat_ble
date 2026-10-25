import fs from 'node:fs';
import https from 'node:https';
const day = process.argv[2];
if (!/^\d{4}-\d{2}-\d{2}$/.test(day || '')) throw new Error('Pass YYYY-MM-DD');
const dir = `.tmp-audit-${day}`;
fs.mkdirSync(dir, { recursive: true });
let before;
let count = 0;
for (let page = 0; page < 300; page++) {
  const url = new URL('https://sh.qkeering.com/api/app/rw-debug/logs');
  url.searchParams.set('limit', '2000');
  if (before) url.searchParams.set('before_id', String(before));
  const raw = await new Promise((resolve, reject) => {
    const req = https.get(url, res => {
      let data = '';
      res.setEncoding('utf8'); res.on('data', c => data += c);
      res.on('end', () => res.statusCode === 200 ? resolve(data) : reject(new Error(`HTTP ${res.statusCode}`)));
    });
    req.setTimeout(45000, () => req.destroy(new Error('timeout')));
    req.on('error', reject);
  });
  const payload = JSON.parse(raw);
  if (payload.code !== 200 || !Array.isArray(payload.rows)) throw new Error('Unexpected response');
  const rows = payload.rows;
  fs.writeFileSync(`${dir}/page-${page}.json`, raw);
  count += rows.filter(r => String(r.created_at).startsWith(day)).length;
  const last = rows.at(-1);
  console.log(JSON.stringify({ page, received: rows.length, today: count, lastId: last?.id, lastTime: last?.created_at }));
  if (!last || String(last.created_at).slice(0, 10) < day || rows.length < 2000) {
    fs.writeFileSync(`${dir}/coverage.json`, JSON.stringify({ day, pages: page + 1, count, finished: true, lastId: last?.id, lastTime: last?.created_at }));
    break;
  }
  if (before && last.id >= before) throw new Error('Cursor did not advance');
  before = last.id;
}
