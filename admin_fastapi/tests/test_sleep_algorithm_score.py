import unittest
from app.services.sleep_algorithm_score import score_result
class SleepScore(unittest.TestCase):
 def test_upstream_not_local(self):
  score,info=score_result([{'ts':1,'sleepType':1,'hrv':40}],lambda p:{'score':81,'level':'x'},True)
  self.assertEqual(score,81);self.assertEqual(info['source'],'upstream')
 def test_failure_never_falls_back(self):
  for response in ({},{'score':None},{'score':True},{'score':float('nan')},{'score':101}):
   self.assertIsNone(score_result([{'ts':1}],lambda p:response,True)[0])
 def test_missing_and_disabled_do_not_call(self):
  def forbidden(p):raise AssertionError()
  self.assertEqual(score_result([],forbidden,True)[1]['status'],'insufficient_data')
  self.assertEqual(score_result([{}],forbidden,False)[1]['status'],'not_configured')
 def test_zero_is_valid_and_missing_hrv_disclosed(self):
  score,info=score_result([{'ts':1}],lambda p:{'score':0},True)
  self.assertEqual(score,0);self.assertEqual(info['missingHrvCount'],1)

 def test_page_uses_calendar_window_and_preserves_missing_hrv(self):
  import ast
  from pathlib import Path
  from datetime import datetime
  from types import SimpleNamespace
  from unittest.mock import Mock
  tree=ast.parse((Path(__file__).resolve().parents[1]/'app/api/app.py').read_text(encoding='utf-8-sig'))
  function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_uncached_upstream_sleep_score')
  db=Mock();db.execute.return_value.mappings.return_value.all.return_value=[
   {'record_time':datetime(2026,11,11,22),'hrv':None,'motion_intensity':None,'sleep_state':1},
   {'record_time':datetime(2026,11,11,23),'hrv':40,'motion_intensity':1,'sleep_state':3},
   {'record_time':datetime(2026,11,12,2),'hrv':None,'motion_intensity':None,'sleep_state':1},
   {'record_time':datetime(2026,11,12,6),'hrv':None,'motion_intensity':None,'sleep_state':4},
   {'record_time':datetime(2026,11,12,7),'hrv':40,'motion_intensity':None,'sleep_state':1}]
  call=Mock(return_value={'score':83})
  namespace={'text':lambda s:s,'health':SimpleNamespace(l19_sleep_window_for_date=lambda d:(datetime(2026,11,11,21),datetime(2026,11,12,11))),
   'sleep_type_key':lambda v:{1:'AWAKE',2:'REM',3:'LIGHT',4:'DEEP'}[v],'epoch_seconds':lambda v:int(v.timestamp()),
   'valid_range':lambda v,a,b:v if v is not None and a<=v<=b else None,'dedupe_records':lambda r:r,'call_algorithm':call,'algorithm_enabled':lambda:True,'settings':SimpleNamespace(sleep_score_base_url="https://synthetic.invalid/api")}
  namespace['sleep_records']=lambda *args:[SimpleNamespace(_mapping={'start_time':datetime(2026,11,11,23),'end_time':datetime(2026,11,12,6),'type':3})]
  exec(compile(ast.Module(body=[function],type_ignores=[]),'<page-score>','exec'),namespace)
  score,info=namespace['_uncached_upstream_sleep_score'](db,6,'2026-11-12','23:00','06:00')
  self.assertEqual(score,83);self.assertEqual(info['recordCount'],5)
  payload=call.call_args.args[1];self.assertNotIn('records',payload);self.assertEqual(payload['sleepSegments'][0]['sleepType'],1);self.assertNotIn('hrv',payload['sleepSegments'][0])
  self.assertEqual(db.execute.call_args.args[1]['start'],datetime(2026,11,11,21))

 def test_shared_resolver_uses_all_day_snapshot(self):
  from unittest.mock import Mock,patch
  from app.services import sleep_algorithm_score as service
  from datetime import date
  db=Mock()
  with patch('app.api.sleep_insight.snapshot',return_value={'score':83,'algorithm':{'status':'success','source':'upstream'}}) as snapshot:
   self.assertEqual(service.resolve_score(db,6,'2026-11-12')[0],83)
   snapshot.assert_called_once_with(db,6,date(2026,11,12))
 def test_local_formula_has_no_runtime_callers(self):
  import ast
  from pathlib import Path
  for filename in ('app/api/app.py','app/services/health.py'):
   source=(Path(__file__).resolve().parents[1]/filename).read_text(encoding='utf-8-sig')
   tree=ast.parse(source)
   self.assertFalse(any(isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='calculate_sleep_score' for n in ast.walk(tree)),filename)

 def test_independent_metrics_preserve_timestamps_without_inventing_stage(self):
  from app.services.sleep_algorithm_score import metric_streams
  rows=[{'record_time':1,'sleep_state':0,'hrv':40,'spo2':98},{'record_time':2,'sleep_state':3,'hrv':None,'spo2':None}]
  streams=metric_streams(rows,lambda v:v)
  self.assertEqual(streams['hrvRecords'],[{'ts':1,'hrv':40.0}])
  captured=[]
  score_result([{'ts':2,'sleepType':1}],lambda p:captured.append(p) or {'score':80},True,streams,False)
  self.assertEqual(set(captured[-1]),{'records','spo2Records'})
  score_result([{'ts':2,'sleepType':1}],lambda p:captured.append(p) or {'score':80},True,streams,True)
  self.assertEqual(captured[-1]['spo2Records'],[{'ts':1,'spo2':98.0,'valid':True}])
  self.assertEqual(captured[-1]['records'],[{'ts':2,'sleepType':1}])

 def test_spo2_low_values_and_missing_interruptions_are_preserved(self):
  from app.services.sleep_algorithm_score import metric_streams
  points=metric_streams([{'record_time':1,'spo2':55},{'record_time':2,'spo2':0},{'record_time':3,'spo2':0.97},{'record_time':4,'spo2':None}],lambda v:v)['spo2Records']
  self.assertEqual(points,[{'ts':1,'spo2':55.0,'valid':True},{'ts':2,'spo2':0,'valid':False},{'ts':3,'spo2':None,'valid':False}])
 def test_response_retains_algorithm_version_breakdown_and_assessment(self):
  response={'score':96,'algorithmVersion':'sleep-v2-spo2-20261112','scoreBreakdown':{'spo2':3},'spo2':{'assessed':True,'coverage':0.4},'hrvDegraded':True}
  score,info=score_result([{'ts':1,'sleepType':1}],lambda p:response,True,{'spo2Records':[],'hrvRecords':[]})
  self.assertEqual(score,96);self.assertTrue(info['spo2']['assessed']);self.assertTrue(info['hrvDegraded']);self.assertEqual(info['scoreBreakdown']['spo2'],3)

 def test_segments_keep_gaps_and_response_metrics(self):
  segments=[{'startTs':1700000000,'endTs':1700001800,'sleepType':1},{'startTs':1700001860,'endTs':1700003600,'sleepType':2}]
  captured=[]
  def call(payload):
   captured.append(payload)
   return {'score':88,'metrics':{'unknownMinutes':1,'totalSleepMinutes':59},'algorithmVersion':'sleep-v3-segments-20261114','requestId':'synthetic'}
  score,info=score_result([],call,True,{'spo2Records':[]},segments=segments)
  self.assertEqual(score,88);self.assertNotIn('records',captured[0])
  self.assertEqual(captured[0]['sleepSegments'],segments)
  self.assertEqual(captured[0]['sleepWindow'],{'startTs':1700000000,'endTs':1700003600})
  self.assertEqual(info['metrics']['unknownMinutes'],1)
  self.assertEqual(info['requestId'],'synthetic')
