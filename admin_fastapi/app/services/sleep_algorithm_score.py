"""Upstream-only sleep score result validation; never substitute a local score."""
import math

def score_result(records,call,enabled,metrics=None,independent_enabled=False,segments=None,target_sleep_minutes=None):
    base={'source':'upstream','endpoint':'/physicalHealth/sleepScore','recordCount':len(records),
          'missingHrvCount':sum('hrv' not in r for r in records)}
    if metrics is not None:
        base['metricCoverage']={key:len(value) for key,value in metrics.items()}
        base['independentMetricsStatus']='spo2_supported_hrv_exact_timestamp_only'
    if not enabled:return None,{**base,'status':'not_configured'}
    if not records and not segments:return None,{**base,'status':'insufficient_data'}
    payload={'records':records}
    if segments:
        payload={'sleepSegments':segments,'sleepWindow':{'startTs':min(s['startTs'] for s in segments),'endTs':max(s['endTs'] for s in segments)}}
    if metrics is not None:payload['spo2Records']=metrics.get('spo2Records',[])
    if target_sleep_minutes is not None:payload['targetSleepMinutes']=target_sleep_minutes
    response=call(payload)
    candidate=response.get('score') if isinstance(response,dict) else None
    if isinstance(candidate,bool) or not isinstance(candidate,(int,float)) or not math.isfinite(candidate) or not 0<=candidate<=100:
        return None,{**base,'status':'unavailable',**{k:response[k] for k in ('httpStatus','diagnostics','metrics','requestId','algorithmVersion','scoreExplanation','durationDetails','level') if isinstance(response,dict) and k in response}}
    return candidate,{**base,'status':'success',**{key:response.get(key) for key in ('metrics','requestId','diagnostics','calculationMode','level','algorithmVersion','scoreBreakdown','spo2','hrvCoverage','hrvDegraded','dataQuality','interpretation','scoreExplanation','durationDetails') if key in response}}


# Cache only this source/version and exact input snapshot; never trust legacy summary scores.
_cache={}
def resolve_score(db,user_id,record_date):
    from datetime import date
    if not record_date:return None,{'source':'upstream','status':'insufficient_data'}
    from app.api.sleep_insight import snapshot
    day=record_date if isinstance(record_date,date) else date.fromisoformat(str(record_date))
    data=snapshot(db,user_id,day)
    return data['score'],data['algorithm']


def metric_streams(rows,timestamp):
    """Retain native SpO2 samples and interruptions, without resampling or stage inference."""
    hrv={};spo2=[]
    for row in rows:
        stamp=timestamp(row.get('record_time'))
        if not stamp or type(stamp) is not int or not 1<=stamp<=4102444800:continue
        value=row.get('hrv')
        try:
            if not isinstance(value,bool) and value is not None and math.isfinite(float(value)) and 1<=float(value)<=200:hrv[stamp]=float(value)
        except (TypeError,ValueError):pass
        value=row.get('spo2')
        # NULL on a non-SpO2 metric row is not evidence of an actual missing SpO2 measurement.
        if value is None:continue
        try:
            if isinstance(value,bool):raise ValueError()
            numeric=float(value)
            if not math.isfinite(numeric):raise ValueError()
            if numeric==0:spo2.append({'ts':stamp,'spo2':0,'valid':False})
            elif 50<=numeric<=100:spo2.append({'ts':stamp,'spo2':numeric,'valid':True})
            else:spo2.append({'ts':stamp,'spo2':None,'valid':False})
        except (TypeError,ValueError):spo2.append({'ts':stamp,'spo2':None,'valid':False})
    return {'hrvRecords':[{'ts':ts,'hrv':value} for ts,value in sorted(hrv.items())],
            'spo2Records':sorted(spo2,key=lambda point:point['ts'])}
