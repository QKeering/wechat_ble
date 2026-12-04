"""All-day sleep episodes from explicit stage intervals; never classify immobility."""
import hashlib
from datetime import datetime, timedelta, timezone

VERSION = 'all-day-sleep-v3-continuity'
ACTIVE = {2, 3, 4}

def moment(value):
    try:
        parsed=value if isinstance(value,datetime) else datetime.fromisoformat(str(value))
        return parsed.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None) if parsed.tzinfo else parsed
    except (ValueError,TypeError): return None

def episodes(rows):
    """Keep actual intervals. Short unknown gaps remain unknown, never sleep.

    Known waking <=60 minutes can remain inside an episode. Unknown gaps >60
    minutes split episodes. Thresholds are product segmentation, not diagnoses.
    """
    unique = {}
    for row in rows:
        start,end=moment(row.get('start_time')),moment(row.get('end_time'))
        try:stage=int(row.get('type'))
        except (TypeError,ValueError):continue
        if not start or not end or end<=start or end-start>timedelta(hours=24) or stage not in {1,2,3,4}:continue
        device=str(row.get('device_mac') or '')
        unique[(device,start,end,stage)]={'start':start,'end':end,'stage':stage,'device':device,'source':row.get('source','sleep_record')}
    groups={}
    for row in unique.values():groups.setdefault(row['device'],[]).append(row)
    result=[]
    for device,intervals in groups.items():
        intervals.sort(key=lambda r:(r['start'],r['end'],r['stage']))
        # Conflicting overlaps cannot justify automatic sleep recognition.
        conflicting=set()
        for i,row in enumerate(intervals):
            for j in range(i+1,len(intervals)):
                other=intervals[j]
                if other['start']>=row['end']:break
                if other['stage']!=row['stage']:conflicting.update((i,j))
        clean=[]
        for i,row in enumerate(intervals):
            if i in conflicting:continue
            if clean and row['stage']==clean[-1]['stage'] and row['start']<=clean[-1]['end']:
                clean[-1]['end']=max(clean[-1]['end'],row['end'])
            else:clean.append(dict(row))
        active=[r for r in clean if r['stage'] in ACTIVE]
        batches=[]
        for row in active:
            if not batches:batches.append([row]);continue
            batch=batches[-1];previous=batch[-1];gap=(row['start']-previous['end']).total_seconds()
            wake=sum(max(0,(min(w['end'],row['start'])-max(w['start'],previous['end'])).total_seconds()) for w in clean if w['stage']==1)
            unknown=max(0,gap-wake)
            if gap>3600 or unknown>3600 or row['end']-batch[0]['start']>timedelta(hours=24):batches.append([row])
            else:batch.append(row)
        for batch in batches:
            start,end=batch[0]['start'],batch[-1]['end']
            seconds=sum((r['end']-r['start']).total_seconds() for r in batch)
            if seconds<=1200:continue
            included=[dict(r) for r in clean if r['start']>=start and r['end']<=end]
            wake=sum((r['end']-r['start']).total_seconds() for r in included if r['stage']==1)
            span=(end-start).total_seconds()
            fingerprint=hashlib.sha256(f'all-day-sleep-v1|{device}|{start.isoformat()}|{end.isoformat()}|{seconds}'.encode()).hexdigest()
            result.append({'id':fingerprint,'device_mac':device,'start':start,'end':end,'record_date':end.date().isoformat(),
                'kind':'long_sleep' if seconds>7200 else 'nap_candidate','sleep_minutes':round(seconds/60,2),
                'awake_minutes':round(wake/60,2),'unknown_minutes':round(max(0,span-seconds-wake)/60,2),
                'coverage':round((seconds+wake)/span,4),'intervals':included,'source':'+'.join(sorted({r['source'] for r in included})),
                'classification_version':VERSION})
    return sorted(result,key=lambda r:r['start'])
