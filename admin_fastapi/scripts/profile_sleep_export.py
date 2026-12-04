"""Read-only profile of concatenated JSON table exports; no network or database writes."""
import argparse,json,collections
from datetime import datetime,timedelta
p=argparse.ArgumentParser();p.add_argument('path');p.add_argument('--user-id',type=int);a=p.parse_args()
s=open(a.path,encoding='utf-8-sig').read();decoder=json.JSONDecoder();tables={}
while s.strip():
 s=s.lstrip();item,n=decoder.raw_decode(s);tables[item['table']]=item['rows'];s=s[n:]
owners={r.get('user_id') for rows in tables.values() for r in rows}
if a.user_id is None and len(owners)>1: raise SystemExit('mixed_user_export: specify --user-id; cross-user timestamp comparison prohibited')
if a.user_id is not None: tables={name:[r for r in rows if r.get('user_id')==a.user_id] for name,rows in tables.items()}
rows=tables.get('health_raw',[]);points={}
for row in tables.get('ring_history_raw_frame',[]):
 raw=bytes.fromhex(row['raw_hex'].replace(' ',''));offset=8
 if len(raw)<8 or raw[2]!=0x36:continue
 while offset+21<=len(raw):
  end=offset+21+2*raw[offset+20]
  if end>len(raw):break
  ts=int.from_bytes(raw[offset+4:offset+8],'little')
  stamp=(datetime(1970,1,1)+timedelta(seconds=ts,hours=8)).strftime('%Y-%m-%d %H:%M:%S')
  points[stamp]=raw[offset+17];offset=end
pairs=collections.Counter((points[r['record_time']],r['sleep_state']) for r in rows if r['record_time'] in points)
print(json.dumps({'table_counts':{k:len(v) for k,v in tables.items()},'first':min((r['record_time'] for r in rows),default=None),'last':max((r['record_time'] for r in rows),default=None),'duplicate_timestamps':len(rows)-len({r['record_time'] for r in rows}),'raw_parsed_pairs':{str(k):v for k,v in pairs.items()},'daytime_definition':'08:00 inclusive to20:00 exclusive China-local, descriptive only','daytime':{day:dict(collections.Counter(r['sleep_state'] for r in rows if r['record_time'].startswith(day) and 8<=int(r['record_time'][11:13])<20)) for day in sorted({r['record_time'][:10] for r in rows})}},ensure_ascii=True))
