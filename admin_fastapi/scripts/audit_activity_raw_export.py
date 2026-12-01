"""Read-only comparison: raw frame export JSON, then health_raw export JSON."""
import json,sys
from datetime import datetime,timedelta,timezone
frames=json.load(open(sys.argv[1],encoding='utf-8-sig'))['rows']
stored=json.load(open(sys.argv[2],encoding='utf-8-sig'))['rows']
points={};malformed=0;duplicates=0
for frame in frames:
    data=bytes.fromhex(frame['raw_hex'].replace(' ',''));offset=8
    if len(data)<8 or data[2]!=0x36:malformed+=1;continue
    while offset+21<=len(data):
        end=offset+21+data[offset+20]*2
        if end>len(data):malformed+=1;break
        stamp=datetime.fromtimestamp(int.from_bytes(data[offset+4:offset+8],'little'),timezone(timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')
        point=(int.from_bytes(data[offset+8:offset+10],'little'),data[offset+16],data[offset+17])
        if stamp in points and points[stamp]!=point:duplicates+=1
        points[stamp]=point;offset=end
matched=[(row,points[row['record_time']]) for row in stored if row['record_time'] in points]
print(json.dumps({'frames':len(frames),'unique_raw_times':len(points),'malformed':malformed,
 'conflicting_repeats':duplicates,'database_rows':len(stored),'matched_times':len(matched),
 'raw_activity_above_4':sum(point[1]>4 for row,point in matched),
 'above_4_stored_as_zero':sum(point[1]>4 and row['motion_intensity']==0 for row,point in matched),
 'activity_mismatches':sum(point[1]!=row['motion_intensity'] for row,point in matched),
 'unmatched_database_times':len(stored)-len(matched)},indent=2))
