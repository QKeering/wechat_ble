"""Bounded source-backed pages; no display fallbacks, scoring calls, or raw user ID input."""
import base64
import hashlib
import hmac
import json
import math
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import inspect, text
from app.core.config import settings
from app.services.partner_customer_access import utc
from app.services.partner_openapi import PartnerAPIError

TZ = timezone(timedelta(hours=8))
DATASETS = {
 'samples': {'table': 'health_raw', 'id': 'id', 'time': 'record_time', 'scope': 'health:samples',
   'fields': {'heart_rate':'bpm','spo2':'%','hrv':'ms','temperature':'degC','step_count':'steps','stress':'source_scale_unconfirmed',
              'sleep_state':'source_code','motion_intensity':'source_scale_unconfirmed','perfusion_index':'source_unit_unconfirmed','rr_intervals':'ms_unconfirmed'}},
 'daily': {'table':'health_daily_summary','id':'id','time':'record_date','scope':'health:daily',
   'fields': {'heart_rate_avg':'bpm','heart_rate_min':'bpm','heart_rate_max':'bpm','hrv_avg':'ms','hrv_min':'ms','hrv_max':'ms',
              'spo2_avg':'%','spo2_min':'%','spo2_max':'%','temperature_avg':'degC','temperature_min':'degC','temperature_max':'degC',
              'total_steps':'steps','total_distance':'km','total_calorie':'kcal','active_time':'minutes','sleep_total_time':'minutes',
              'sleep_awake_time':'minutes','sleep_awake_count':'count','sleep_deep_time':'minutes','sleep_light_time':'minutes',
              'sleep_rem_time':'minutes','stress_avg':'source_scale_unconfirmed','stress_min':'source_scale_unconfirmed','stress_max':'source_scale_unconfirmed',
              'stress_relaxed_time':'source_duration_unit_unconfirmed','stress_normal_time':'source_duration_unit_unconfirmed',
              'stress_medium_time':'source_duration_unit_unconfirmed','stress_high_time':'source_duration_unit_unconfirmed',
              'sleep_start_time':'Asia/Shanghai','sleep_end_time':'Asia/Shanghai','sleep_efficiency':'%',
              'motion_score':'algorithm_score','heart_rate_score':'algorithm_score','hrv_score':'algorithm_score','spo2_score':'algorithm_score',
              'temperature_score':'algorithm_score','stress_score':'algorithm_score','sleep_score':'algorithm_score','health_score':'algorithm_score'}},
 'sleep': {'table':'sleep_record','id':'id','time':'start_time','scope':'health:sleep',
   'fields': {'type':'source_stage_code','start_time':'Asia/Shanghai','end_time':'Asia/Shanghai','sleep_time':'minutes','date_ref':'date'}},
 'raw_frames': {'table':'ring_history_raw_frame','id':'id','time':'record_time_start','scope':'health:raw',
   'fields': {'raw_hex':'hex_bytes','raw_byte_length':'bytes','parse_status':'state','parsed_record_count':'count'}},
 'ppg': {'table':'h5_ppg_source_capture','id':'capture_id','time':'created_at','scope':'health:ppg',
   'fields': {'infrared_samples':'source_adc_units','source_hz':'Hz'}}
}

# Partner export boundary; source schemas are not the external allowlist.
EXPORT_DATASETS={'samples','daily'}
EXPORT_FIELDS={
 'samples':{'heart_rate','temperature','spo2','hrv'},
 'daily':{'total_distance','total_calorie','active_time','stress_avg','health_score','total_steps','sleep_total_time','sleep_awake_time','sleep_awake_count','sleep_deep_time','sleep_light_time','sleep_rem_time','sleep_start_time','sleep_end_time','sleep_efficiency','sleep_score'},
}

def require_export_dataset(dataset):
    if dataset not in EXPORT_DATASETS:
        raise PartnerAPIError(403,'DATASET_NOT_ALLOWED','only daily summaries and heart-rate/temperature/SpO2/HRV samples are available')


def scalar(value):
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).hex()
    if isinstance(value, (list, tuple)):
        return [scalar(v) for v in value]
    if isinstance(value, dict):
        return {str(k): scalar(v) for k,v in value.items()}
    if isinstance(value, Decimal):
        value = float(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, datetime):
        return wire(value)
    if value is None or isinstance(value, (str, int, float, bool, list, dict)):
        return value
    return str(value)


def wire(value, zone=TZ):
    if value is None:
        return None
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z','+00:00'))
    if isinstance(value,date) and not isinstance(value,datetime):
        value=datetime.combine(value,datetime.min.time())
    if not isinstance(value, datetime):
        raise ValueError('source timestamp has no calendar date')
    if value.tzinfo is None:
        value = value.replace(tzinfo=zone)
    return value.astimezone(zone).isoformat()


def local(value):
    return utc(value).replace(tzinfo=timezone.utc).astimezone(TZ).replace(tzinfo=None)


def sign(payload):
    secret = settings.partner_identity_hash_secret
    if len(secret) < 32:
        raise PartnerAPIError(503,'CURSOR_SECURITY_NOT_CONFIGURED','cooperation cursor security is not configured')
    body = base64.urlsafe_b64encode(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).decode().rstrip('=')
    signature = hmac.new(secret.encode(),('health-cursor:'+body).encode(),hashlib.sha256).hexdigest()
    return body+'.'+signature


def unsign(token, expected):
    if not isinstance(token,str) or len(token)>4096:
        raise PartnerAPIError(400,'INVALID_CURSOR','cursor is invalid')
    try:
        body,signature=token.split('.')
        data=json.loads(base64.urlsafe_b64decode(body+'='*(-len(body)%4)))
        if data.get('v')!=1 or not hmac.compare_digest(sign(data).split('.')[1],signature) or data['context']!=expected:
            raise ValueError()
        if data['expires']<datetime.now(timezone.utc).timestamp():
            raise PartnerAPIError(410,'CURSOR_EXPIRED','restart this window from its prior completed watermark')
        if type(data['last_id']) not in (int,str) or not isinstance(data['last_sync'],str):
            raise ValueError()
        local(data['last_sync']); local(data['snapshot'])
        return data
    except PartnerAPIError:
        raise
    except Exception:
        raise PartnerAPIError(400,'INVALID_CURSOR','cursor is invalid for this customer, access revision or query')


def binding_at(access, mac, start, end=None):
    if not isinstance(mac,str):
        return None
    normalized=mac.replace(':','').replace('-','').lower()
    if len(normalized)!=12 or any(c not in '0123456789abcdef' for c in normalized):
        return None
    if access.get('matched_customer_sync'):
        # Rows have already been restricted by their persisted user_id in page().
        return {'mac': normalized, 'serial': None, 'binding_valid_from': None,
                'binding_valid_to': None, 'attribution': 'persisted_record_owner_not_historical_binding'}
    try:
        start_utc=utc(wire(start));end_utc=utc(wire(end)) if end else start_utc
        periods=json.loads(access['device_periods_json'])
        hits=[p for p in periods if p['mac']==normalized and utc(p['valid_from'])<=start_utc and end_utc<utc(p['valid_to'])]
        if len(hits)!=1:
            return None
        period=hits[0]
        return {'mac':normalized,'serial':period.get('serial'),'binding_valid_from':period['valid_from'],
                'binding_valid_to':period['valid_to'],'attribution':'documented_record_time_binding_period'}
    except (ValueError,TypeError,KeyError):
        return None


def page(db, access, dataset, *, start_time, end_time, updated_since=None, cursor=None, limit='100'):
    require_export_dataset(dataset)
    spec=DATASETS[dataset]
    source_zone=timezone.utc if dataset=='ppg' else TZ
    native=lambda value: utc(value) if dataset=='ppg' else local(value)
    try:
        start,end=native(start_time),native(end_time)
        since=native(updated_since) if updated_since else None
        if not isinstance(limit,str) or not limit.isdigit() or not 1<=int(limit)<=200:
            raise ValueError()
        size=min(int(limit),10) if dataset in ('raw_frames','ppg') else int(limit)
        if start>=end or end-start>timedelta(days=366) or (since and since>datetime.now(source_zone).replace(tzinfo=None)):
            raise ValueError()
        if dataset=='daily' and (start.time()!=datetime.min.time() or end.time()!=datetime.min.time()):
            raise ValueError()
    except (ValueError,TypeError,AttributeError):
        raise PartnerAPIError(400,'INVALID_REQUEST','valid timezone-bearing times, <=366-day window and limit 1..200 required; daily windows use local midnight')
    inspector=inspect(db.connection())
    table=spec['table']
    if not inspector.has_table(table):
        return {'status':'not_integrated','dataset':dataset,'items':[],'reason':'source_table_unavailable','has_more':False}
    columns={c['name'] for c in inspector.get_columns(table)}
    required={spec['id'],spec['time'],'user_id'}
    if not required<=columns:
        return {'status':'not_integrated','dataset':dataset,'items':[],'reason':'source_schema_incomplete','has_more':False}
    sync_columns=[c for c in ('update_time','last_seen_at','create_time','received_at','created_at','first_seen_at') if c in columns]
    record_time_only = not sync_columns
    if record_time_only and updated_since:
        raise PartnerAPIError(400,'SOURCE_INCREMENTAL_UNAVAILABLE','source has no upload/update timestamp; perform a full record-time window scan without updated_since')
    # A record timestamp is only a pagination key, never an invented upload/update time.
    # Compare textual dates, avoiding MySQL strict-mode conversion of a zero-date literal.
    sync_terms=["case when cast("+c+" as char) like '0000-00-00%' then null else "+c+" end" for c in sync_columns]
    sync=spec['time'] if record_time_only else sync_terms[0] if len(sync_terms)==1 else 'coalesce('+','.join(sync_terms)+')'
    fields=[f for f in json.loads(access['fields_json'])[dataset] if f in EXPORT_FIELDS[dataset]]
    context=hashlib.sha256(json.dumps([access['external_id'],access['revision'],dataset,start_time,end_time,updated_since,size],separators=(',',':')).encode()).hexdigest()
    position=unsign(cursor,context) if cursor else None
    snapshot=native(position['snapshot']) if position else datetime.now(source_zone).replace(tzinfo=None)
    params={'owner':access['owner'],'start':start.date().isoformat() if dataset=='daily' else start,
            'end':end.date().isoformat() if dataset=='daily' else end,'snapshot':snapshot,'size':size+1}
    where=['user_id=:owner',spec['time']+'>=:start',spec['time']+'<:end',sync+'<=:snapshot']
    if 'del_flag' in columns:
        # Include soft-deleted records as tombstones; never include their values.
        pass
    if since:
        where.append(sync+'>=:since');params['since']=since
    if position:
        where.append(f'({sync}>:last_sync or ({sync}=:last_sync and {spec["id"]}>:last_id))')
        params.update(last_sync=native(position['last_sync']),last_id=position['last_id'])
    selected=set(required)|set(sync_columns)|{c for c in ('device_mac','protocol','source_type','data_origin','algorithm_version','firmware_version','del_flag','end_time','record_time_end') if c in columns}
    selected|={c for c in fields if c in columns}
    if dataset=='ppg' and 'source_json' in columns:
        selected.add('source_json')
    rows=db.execute(text(f'select {",".join(sorted(selected))},{sync} as _sync from {table} where {" and ".join(where)} order by {sync} asc,{spec["id"]} asc limit :size'),params).mappings().all()
    visible=rows[:size];items=[];excluded=0;exclusion_reasons={}
    def exclude(reason):
        nonlocal excluded
        excluded+=1;exclusion_reasons[reason]=exclusion_reasons.get(reason,0)+1
    for row in visible:
        r=dict(row);record_time=r[spec['time']];payload={}
        try:
            wire(record_time,source_zone)
            wire(r['_sync'],source_zone)
        except (ValueError,TypeError,AttributeError,OverflowError):
            exclude('source_timestamp_invalid');continue
        if dataset=='ppg':
            try:
                payload=json.loads(r.get('source_json') or '{}')
            except ValueError:
                payload={}
            if payload.get('data_kind')!='real' or not payload.get('captured_at'):
                exclude('ppg_real_provenance_missing');continue
            try:
                utc(payload['captured_at'])
            except (ValueError,TypeError):
                exclude('ppg_capture_time_invalid');continue
            record_time=payload['captured_at']
            r['device_mac']=payload.get('device_mac')
        if str(r.get('data_origin') or '').lower() in {'manual','demo','synthetic','proxy','bpm_proxy'}:
            exclude('non_device_origin');continue
        if dataset=='sleep' and str(r.get('type')).upper() in {'NAP','5'} and not r.get('data_origin'):
            # Legacy addNap writes into this table without a provenance marker.
            exclude('legacy_nap_origin_ambiguous');continue
        device=binding_at(access,r.get('device_mac'),record_time,r.get('record_time_end') or r.get('end_time'))
        # Parsed samples and raw waveform/frame exports require proven capture-time device ownership.
        if dataset in ('samples','raw_frames','ppg') and device is None:
            exclude('capture_time_device_attribution_unavailable');continue
        quality=[] if device else ['DEVICE_BINDING_PERIOD_UNAVAILABLE_AGGREGATE_OWNER_ONLY']
        if dataset=='daily':
            quality.append('PLATFORM_DERIVED_SUMMARY_NOT_RAW_MEASUREMENT_MANUAL_SLEEP_MAY_BE_INCLUDED')
        revision=hashlib.sha256(json.dumps({k:scalar(v) for k,v in r.items()},sort_keys=True,default=str).encode()).hexdigest()
        deleted=r.get('del_flag') not in (None,0,'0')
        values={}
        if not deleted:
            for field in fields:
                value=payload.get('infrared_samples') if dataset=='ppg' and field=='infrared_samples' else r.get(field)
                if field=='raw_hex' and (not isinstance(value,str) or len(value)>524288 or len(value)%2 or not re.fullmatch(r'[0-9a-fA-F]*',value)):
                    value=None;quality.append('RAW_FRAME_UNAVAILABLE_OR_OVERSIZED')
                if field=='rr_intervals':
                    if isinstance(value,str):
                        try:
                            value=json.loads(value)
                        except ValueError:
                            value=None
                    if not isinstance(value,list) or len(value)>4096 or any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in value):
                        value=None;quality.append('RR_INTERVALS_UNAVAILABLE_OR_INVALID')
                if field=='infrared_samples' and (not isinstance(value,list) or len(value)>50000 or any(type(v) not in (float,int) or not math.isfinite(v) for v in value)):
                    value=None;quality.append('PPG_PAYLOAD_UNAVAILABLE_OR_OVERSIZED')
                kind='derived_summary' if dataset=='daily' else 'device_reported_or_derived_unconfirmed' if field in ('hrv','stress','sleep_state','type') else 'stored_source'
                placeholder=field.startswith(('heart_rate','spo2','hrv','temperature')) and not field.endswith('_score') and not isinstance(value,bool) and isinstance(value,(int,float,Decimal)) and value<=0
                values[field]={'value':None if placeholder else scalar(value),'unit':spec['fields'][field],'kind':kind,
                               'quality':'invalid_or_source_placeholder' if placeholder else 'missing' if value is None else 'derived_summary_may_include_source_fallbacks' if dataset=='daily' else 'source_quality_unconfirmed'}
                if dataset=='daily' and field in {'total_distance','total_calorie','active_time','stress_avg','health_score'}:
                    values[field]['source']='health_daily_summary.'+field
                    values[field]['semantics']={
                        'total_distance':'stored daily distance; may be platform estimated',
                        'total_calorie':'stored daily calories; device versus estimate provenance unconfirmed',
                        'active_time':'stored daily activity duration; algorithm provenance unconfirmed',
                        'stress_avg':'stored platform stress index; source scale and HRV fallback provenance unconfirmed; not clinical stress measurement',
                        'health_score':'stored platform composite score; may average available component scores; algorithm version unconfirmed; not RingFM or diagnosis',
                    }[field]
                if placeholder:
                    values[field]['raw_value']=scalar(value)
        if 'hrv' in values or 'hrv_avg' in values:
            quality.append('HRV_DEFINITION_AND_QUALITY_UNCONFIRMED')
        item={'record_id':table+':'+str(r[spec['id']]),'revision':revision,'dataset':dataset,'source':table,
              'record_time':wire(record_time,source_zone),'timezone':'UTC' if dataset=='ppg' else 'Asia/Shanghai','updated_at':None if record_time_only else wire(r['_sync'],source_zone),
              'uploaded_at':wire(r.get('create_time') or r.get('created_at') or r.get('received_at'),source_zone),
              'device':device,'algorithm_version':r.get('algorithm_version'),'protocol':r.get('protocol'),
              'source_type':r.get('source_type'),'firmware_version':r.get('firmware_version') or payload.get('firmware_version'),
              'origin':r.get('data_origin') or 'source_provenance_unconfirmed','deleted':deleted,'values':values,'quality':quality}
        items.append(item)
    more=len(rows)>size
    next_cursor=None
    if more and visible:
        last=visible[-1]
        next_cursor=sign({'v':1,'context':context,'snapshot':wire(snapshot,source_zone),'last_sync':wire(last['_sync'],source_zone),
                          'last_id':last[spec['id']],'expires':position['expires'] if position else datetime.now(timezone.utc).timestamp()+86400})
    return scalar({'status':'ok','schema_version':'tiansui_ring_data_v1','user_id':access['external_id'],'dataset':dataset,
            'items':items,'has_more':more,'next_cursor':next_cursor,'scanned_records':len(visible),'excluded_records':excluded,
            'exclusion_reasons':exclusion_reasons,'empty_reason':None if items else 'source_rows_withheld' if excluded else 'no_source_records_in_window',
            'source_fields_available':sorted(set(fields)&columns) if dataset!='ppg' else fields,
            'source_fields_missing':sorted(set(fields)-columns) if dataset!='ppg' else [],
            'incremental_mode':'unavailable_full_record_time_rescan_required' if record_time_only else 'updates_and_inserts' if 'update_time' in columns or 'last_seen_at' in columns else 'inserts_only_reconcile_history_for_corrections',
            'sync_watermark':None if record_time_only else wire(snapshot,source_zone),'window_basis':spec['time'],'deletion_support':'soft_delete_tombstones' if 'del_flag' in columns else 'hard_deletions_not_exposed_reconcile_source_inventory',
            'limits':'No inference or display fill. Missing/unknown quality is not measurement validation. Device attribution is explicitly labeled; persisted owner matching does not prove historical physical binding.'})
