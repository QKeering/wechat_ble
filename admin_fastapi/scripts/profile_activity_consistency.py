"""Read-only comparison of an exported health_raw JSON file; no DB writes."""
import json,sys
from collections import Counter

rows=json.load(open(sys.argv[1],encoding='utf-8-sig'))['rows']
rows.sort(key=lambda r:(r['record_time'],r['id']))
increases=[]
for before,after in zip(rows,rows[1:]):
    if before['device_mac']!=after['device_mac']:continue
    delta=after['step_count']-before['step_count']
    if delta>0:increases.append((delta,after['motion_intensity']))
print(json.dumps({'rows':len(rows),'duplicate_ids':len(rows)-len({r['id'] for r in rows}),
 'duplicate_device_times':len(rows)-len({(r['device_mac'],r['record_time']) for r in rows}),
 'step_increase_pairs':len(increases),'increase_pairs_with_zero_intensity':sum(v==0 for d,v in increases),
 'positive_step_deltas':sum(d for d,v in increases),
 'positive_step_deltas_with_zero_intensity':sum(d for d,v in increases if v==0),
 'intensity_sleep_cross_counts':{str(k):v for k,v in Counter((r['motion_intensity'],r['sleep_state']) for r in rows).items()}},ensure_ascii=False,indent=2))
