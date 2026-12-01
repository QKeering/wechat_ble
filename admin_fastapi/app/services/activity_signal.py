"""Preserve native L19 activity bytes; do not interpret them as four levels."""
from datetime import datetime,date,timedelta,timezone
from sqlalchemy import inspect,text

TZ=timezone(timedelta(hours=8))

def decode_activity_frame(raw_hex):
    data=bytes.fromhex(str(raw_hex or '').replace(' ',''))
    if len(data)<8 or data[2]!=0x36:return []
    offset=8;records=[]
    while offset+21<=len(data):
        end=offset+21+data[offset+20]*2
        if end>len(data):return []
        stamp=int.from_bytes(data[offset+4:offset+8],'little')
        # Stored frame starts records at byte 8; each record includes its index.
        # Activity offset 16 in that record equals full-response offset 24.
        # Only sleep-cycle records carry a meaningful activity counter.
        if data[offset+20] == 4 and data[offset+17] in (1,2,3,4):
            records.append((datetime.fromtimestamp(stamp,TZ).replace(tzinfo=None),data[offset+16]))
        offset=end
    # Match the established L19 parser: firmware may append a short extension
    # after complete core records. Never treat that extension as another record.
    return records

def native_activity_points(db,owner,day):
    if not inspect(db.connection()).has_table('ring_history_raw_frame'):return []
    day=date.fromisoformat(str(day));start=datetime.combine(day,datetime.min.time());end=start+timedelta(days=1)
    rows=db.execute(text('''SELECT device_mac,raw_hex FROM ring_history_raw_frame
        WHERE user_id=:owner AND record_time_start<:end
        AND COALESCE(record_time_end,record_time_start)>=:start'''),{'owner':owner,'start':start,'end':end}).mappings()
    points={};conflicts=set()
    for row in rows:
        device=str(row['device_mac'] or '').replace(':','').replace('-','').lower()
        try:decoded=decode_activity_frame(row['raw_hex'])
        except (ValueError,OverflowError,OSError):continue
        for stamp,value in decoded:
            if not start<=stamp<end:continue
            key=(device,stamp)
            if key in points and points[key]!=value:conflicts.add(key)
            points[key]=value
    return [{'recordTime':stamp,'deviceMac':device,'value':value}
            for (device,stamp),value in sorted(points.items(),key=lambda item:item[0][1]) if (device,stamp) not in conflicts]
