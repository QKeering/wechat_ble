import unittest
from datetime import date,datetime
from sqlalchemy import create_engine,text
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.api.sleep_insight import collect,snapshot,confirm,Decision,canonical_payload

class SleepInsightTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://');self.db=Session(self.engine)
        from app.api.sleep_insight import initialize_sleep_insight_schema
        initialize_sleep_insight_schema(self.db)
        self.db.execute(text('CREATE TABLE sleep_record (user_id INTEGER, device_mac TEXT, start_time DATETIME, end_time DATETIME, type INTEGER, date_ref TEXT)'))
        self.db.execute(text('CREATE TABLE health_raw (id INTEGER, user_id INTEGER, device_mac TEXT, record_time DATETIME, sleep_state INTEGER, hrv REAL, spo2 REAL)'))
        for owner,start,end,stage in [(1,'2026-11-21 22:00:00','2026-11-22 06:00:00',3),(1,'2026-11-22 12:00:00','2026-11-22 13:00:00',3),(2,'2026-11-22 12:00:00','2026-11-22 15:00:00',3)]:
            self.db.execute(text('INSERT INTO sleep_record VALUES (:uid,"D1",:start,:end,:stage,"2026-11-21")'),{'uid':owner,'start':start,'end':end,'stage':stage})
        self.db.commit();self.day=date(2026,11,22)
    def tearDown(self):self.db.close();self.engine.dispose()
    def test_cross_day_does_not_depend_on_date_ref(self):
        result=snapshot(self.db,1,self.day,False)
        self.assertEqual(result['sleep_minutes'],480)
        self.assertEqual(len(result['episodes']),2)
        self.assertIsNone(result['history'][0]['sleep_minutes'])
    def test_nap_counts_only_after_confirmation_and_is_owner_scoped(self):
        values,_=collect(self.db,1,self.day);nap=next(v for v in values if v['kind']=='nap_candidate')
        with self.assertRaises(HTTPException):confirm(Decision(episode_id=nap['id'],confirmed=True),self.day,{'id':2},self.db)
        confirm(Decision(episode_id=nap['id'],confirmed=True),self.day,{'id':1},self.db)
        self.assertEqual(snapshot(self.db,1,self.day,False)['sleep_minutes'],540)
        confirm(Decision(episode_id=nap['id'],confirmed=False),self.day,{'id':1},self.db)
        self.assertEqual(snapshot(self.db,1,self.day,False)['sleep_minutes'],480)
    def test_daytime_long_sleep_is_automatic(self):
        result=snapshot(self.db,2,self.day,False)
        self.assertEqual(result['sleep_minutes'],180)
        self.assertEqual(result['primary']['decision'],'automatic')
    def test_legacy_chart_contract_uses_recognized_primary(self):
        result=canonical_payload(self.db,1,self.day,'detail')
        self.assertEqual(result['sleepDuration'],480)
        self.assertEqual(result['chartData'][0]['startTime'],'22:00')
        self.assertEqual(result['chartData'][0]['endTime'],'06:00')
    def test_late_upload_invalidates_confirmation(self):
        values,_=collect(self.db,1,self.day);nap=next(v for v in values if v['kind']=='nap_candidate')
        self.db.execute(text("UPDATE sleep_record SET end_time='2026-11-22 13:05:00' WHERE user_id=1 AND start_time='2026-11-22 12:00:00'"));self.db.commit()
        with self.assertRaises(HTTPException):confirm(Decision(episode_id=nap['id'],confirmed=True),self.day,{'id':1},self.db)

    def test_score_cache_tracks_input_and_account(self):
        from unittest.mock import patch
        from app.api import sleep_insight as api
        from app.core.config import settings
        api.cache.clear()
        with patch.object(settings,'sleep_score_base_url','https://synthetic.invalid/api'),patch.object(api,'call_algorithm',return_value={'score':83,'scoreBreakdown':{'duration':20}}) as call:
            self.assertEqual(snapshot(self.db,1,self.day)['score'],83)
            snapshot(self.db,1,self.day);self.assertEqual(call.call_count,1)
            snapshot(self.db,2,self.day);self.assertEqual(call.call_count,2)
            self.db.execute(text("UPDATE sleep_record SET end_time='2026-11-22 06:05:00' WHERE user_id=1 AND start_time='2026-11-21 22:00:00'"));self.db.commit()
            snapshot(self.db,1,self.day);self.assertEqual(call.call_count,3)
            self.assertIn('sleepSegments',call.call_args.args[1])
            self.assertNotIn('records',call.call_args.args[1])

    def test_ai_unconfigured_does_not_fabricate_analysis(self):
        from unittest.mock import patch
        from app.api import sleep_insight as api
        from app.core.config import settings
        with patch.object(settings,'sleep_score_base_url',''),patch.object(settings,'dashscope_api_key',''):
            with self.assertRaises(HTTPException) as error:api.analyze(self.day,{'id':1},self.db)
        self.assertEqual(error.exception.status_code,503)

    def test_ai_uses_current_owner_evidence_and_cached_snapshot(self):
        from unittest.mock import patch
        from app.api import sleep_insight as api
        from app.core.config import settings
        import json
        api.cache.clear()
        with patch.object(settings,'sleep_score_base_url',''),patch.object(settings,'dashscope_api_key','synthetic-not-a-real-key'),patch('app.services.ai_growth._post_json',return_value={'choices':[{'message':{'content':'依据已记录区间，今天有8小时长睡眠。近期有效天数不足，暂不判断稳定趋势。'}}]}) as provider:
            result=api.analyze(self.day,{'id':1},self.db)['data']
            api.cache.clear()
            self.db.execute(text("UPDATE sleep_record SET end_time='2026-11-22 07:00:00' WHERE user_id=1 AND type=3"));self.db.commit()
            self.db.close();self.db=Session(self.engine)
            repeated=api.analyze(self.day,{'id':1},self.db)['data']
            self.assertEqual(repeated,result)
            api.analyze(self.day,{'id':2},self.db)
        self.assertEqual(provider.call_count,2)
        evidence=json.loads(provider.call_args_list[0].args[2]['messages'][1]['content'])
        self.assertEqual(evidence['sleep_minutes'],480)
        self.assertEqual(evidence['baseline_days'],0)
        self.assertEqual(result['source'],'ai')

    def test_daily_failure_can_retry(self):
        from unittest.mock import patch
        from app.api import sleep_insight as api
        from app.core.config import settings
        with patch.object(settings,'sleep_score_base_url',''),patch.object(settings,'dashscope_api_key','synthetic'),patch('app.services.ai_growth._post_json',side_effect=[RuntimeError('temporary'),{'choices':[{'message':{'content':'Keep a steady rest routine.'}}]}]) as provider:
            with self.assertRaises(HTTPException):api.analyze(self.day,{'id':1},self.db)
            result=api.analyze(self.day,{'id':1},self.db)['data']
            self.assertEqual(result['text'],'Keep a steady rest routine.')
            self.assertEqual(provider.call_count,2)

    def test_legacy_response_uses_whole_minutes_and_clock_fields(self):
        from app.api import sleep_insight as api
        from unittest.mock import patch
        from app.core.config import settings
        self.db.execute(text("UPDATE sleep_record SET start_time='2026-11-22 23:07:15',end_time='2026-11-23 06:32:16.200000' WHERE user_id=1 AND start_time='2026-11-21 22:00:00'"));self.db.commit()
        day=date(2026,11,23)
        with patch.object(settings,'sleep_score_base_url',''):
            overview=canonical_payload(self.db,1,day,'overview')
            detail=canonical_payload(self.db,1,day,'detail')
            segment=canonical_payload(self.db,1,day,'segment')
            summary=canonical_payload(self.db,1,day,'summary')
            daily=api.recognized_daily_summary(self.db,1,day)
        self.assertEqual(overview['sleepDuration'],'445')
        self.assertEqual(detail['sleepDuration'],445)
        self.assertEqual(summary['sleepMinutes'],'445')
        self.assertEqual(daily['sleep_total_time'],445)
        self.assertEqual(segment['startTime'],'23:07')
        self.assertEqual(segment['endTime'],'06:32')
        self.assertEqual(segment['startDateTime'],'2026-11-22 23:07:15')
        self.assertGreater(detail['chartData'][0]['duration'],445)
        self.assertEqual(api.display_minutes(59.5),60)

    def test_canonical_interfaces_collect_once(self):
        from unittest.mock import patch
        from app.api import sleep_insight as api
        from app.core.config import settings
        for kind in ('overview','detail','segment','summary'):
            with patch.object(api,'collect',wraps=api.collect) as collect_call,patch.object(settings,'sleep_score_base_url',''):
                canonical_payload(self.db,1,self.day,kind)
                self.assertEqual(collect_call.call_count,1,kind)

    def test_raw_union_matches_previous_overlap_rules(self):
        import inspect
        from app.api import sleep_insight as api
        source=inspect.getsource(api.collect).replace('def collect(', 'def reference_collect(',1)
        start=source.index('    # Parse covered boundaries once.')
        end=source.index('    # Consecutive observed sample boundaries only:',start)
        source=source[:start]+source[end:]
        source=source.replace('            if overlaps(a,b):continue\n            add_coverage(a,b)',"            if any(moment(s['start_time'])<b and moment(s['end_time'])>a for s in rows):continue")
        scope=dict(api.__dict__);exec(source,scope)
        from datetime import timedelta
        for device in ('D1','D2'):
            for index in range(100):
                stamp=datetime(2026,11,22,3)+timedelta(minutes=index*5)
                self.db.execute(text('INSERT INTO health_raw VALUES (:id,1,:device,:stamp,3,NULL,NULL)'),{'id':index,'device':device,'stamp':stamp})
        self.db.commit()
        expected=scope['reference_collect'](self.db,1,self.day)
        actual=api.collect(self.db,1,self.day)
        self.assertEqual(actual,expected)

    def test_confirmed_nap_list_is_scoped_and_revoke_keeps_raw(self):
        from app.api import sleep_insight as api
        values,_=collect(self.db,1,self.day)
        nap=next(v for v in values if v['kind']=='nap_candidate')
        self.assertEqual(api.confirmed_nap_records(self.db,1,self.day),[])
        confirm(Decision(episode_id=nap['id'],confirmed=True),self.day,{'id':1},self.db)
        listed=api.confirmed_nap_records(self.db,1,self.day)
        self.assertEqual(len(listed),1)
        self.assertEqual(listed[0]['sleepTime'],60)
        self.assertEqual(listed[0]['startTime'],'2026-11-22T12:00:00')
        from starlette.requests import Request
        from app.api.app import nap_list,delete_nap
        request=Request({'type':'http','query_string':b'date=2026-11-22'})
        response=nap_list(request,{'id':1},self.db)['data']
        self.assertEqual(response[0]['id'],'confirmed:'+nap['id'])
        self.assertFalse(delete_nap(response[0]['id'],{'id':2},self.db)['data'])

        self.assertEqual(api.confirmed_nap_records(self.db,2,self.day),[])
        self.assertFalse(api.revoke_confirmed_nap(self.db,2,nap['id']))
        self.assertTrue(api.revoke_confirmed_nap(self.db,1,nap['id']))
        self.assertEqual(api.confirmed_nap_records(self.db,1,self.day),[])
        self.assertEqual(self.db.execute(text('SELECT COUNT(*) FROM sleep_record')).scalar(),3)

    def test_summary_average_is_whole_minutes_and_uses_past_week(self):
        from unittest.mock import patch
        from app.core.config import settings
        self.db.execute(text("INSERT INTO sleep_record VALUES (1,'D1','2026-11-20 22:00:00','2026-11-21 04:20:24',3,'2026-11-20')"));self.db.commit()
        with patch.object(settings,'sleep_score_base_url',''):
            result=canonical_payload(self.db,1,self.day,'summary')
        self.assertEqual(result['avgSleepMinutes7d'],'430')
        self.assertEqual(result['rangeStartDate'],'2026-11-16')
        self.assertEqual(result['rangeEndDate'],'2026-11-22')

    def test_summary_separates_main_sleep_and_confirmed_nap(self):
        from unittest.mock import patch
        from app.core.config import settings
        values,_=collect(self.db,1,self.day);nap=next(v for v in values if v['kind']=='nap_candidate')
        confirm(Decision(episode_id=nap['id'],confirmed=True),self.day,{'id':1},self.db)
        with patch.object(settings,'sleep_score_base_url',''):
            summary=canonical_payload(self.db,1,self.day,'summary')
            overview=canonical_payload(self.db,1,self.day,'overview')
            detail=canonical_payload(self.db,1,self.day,'detail')
        self.assertEqual(summary['sleepMinutes'],'540')
        self.assertEqual(summary['mainSleepMinutes'],480)
        self.assertEqual(summary['napMinutes'],60)
        self.assertEqual(summary['otherLongSleepMinutes'],0)
        self.assertEqual(int(overview['sleepDuration']),detail['sleepDuration'])
        self.assertEqual(detail['sleepDuration'],summary['mainSleepMinutes'])

if __name__=='__main__':unittest.main()
