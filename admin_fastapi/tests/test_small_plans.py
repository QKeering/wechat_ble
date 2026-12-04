import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.api.small_plans import metadata,PlanBody,FeedbackBody,save,listing

class SmallPlanTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');metadata.create_all(self.engine);self.db=Session(self.engine)
 def tearDown(self):self.db.close();self.engine.dispose()
 def body(self,**kw):return PlanBody(**dict(dict(operationKey="plan-operation-1",title="留出自己的休息时间",scheduledAt="2099-11-04T21:30:00+08:00",durationMinutes=10),**kw))
 def test_save_retry_revision_feedback_stop_and_ownership(self):
  user={"id":4};body=self.body();first=save(self.db,user,body)["data"];self.assertEqual(first,save(self.db,user,body)["data"])
  self.assertEqual(len(listing(user,self.db)["data"]["items"]),1)
  self.assertEqual(listing({"id":6},self.db)["data"]["items"],[])
  with self.assertRaises(HTTPException):save(self.db,{"id":6},self.body(id=first["id"],version=1,operationKey="other-account"))
  changed=save(self.db,user,self.body(id=first["id"],version=1,operationKey="plan-operation-2",title="调整安排"))["data"]
  self.assertEqual(changed["version"],2)
  with self.assertRaises(HTTPException):save(self.db,user,self.body(id=first["id"],version=1,operationKey="stale-operation"))
  feedback=FeedbackBody(operationKey="feedback-operation",id=first["id"],version=2,execution="not_done",feeling="今天想休息")
  self.assertEqual(save(self.db,user,feedback,True)["data"],save(self.db,user,feedback,True)["data"])
  self.assertEqual(len(listing(user,self.db)["data"]["feedback"]),1)
  stopped=save(self.db,user,self.body(id=first["id"],version=2,state="stopped",operationKey="stop-operation"))["data"]
  self.assertEqual(stopped["state"],"stopped")
 def test_changed_idempotency_key_rejected_and_users_scoped(self):
  save(self.db,{"id":4},self.body())
  with self.assertRaises(HTTPException):save(self.db,{"id":4},self.body(title="different"))
  self.assertEqual(save(self.db,{"id":6},self.body())["code"],200)
 def test_past_time_rejected_but_ack_retry_feedback_and_stop_remain_available(self):
  current=datetime.now(timezone.utc)
  body=self.body(scheduledAt=current+timedelta(minutes=1))
  record=save(self.db,{'id':4},body)['data']
  with patch('app.api.small_plans.datetime') as clock:
   clock.now.return_value=current+timedelta(minutes=2)
   self.assertEqual(save(self.db,{'id':4},body)['data'],record)
   with self.assertRaises(HTTPException) as error:
    save(self.db,{'id':4},self.body(operationKey='new-past-operation',scheduledAt=current))
   self.assertEqual(error.exception.status_code,422)
   feedback=FeedbackBody(operationKey='past-feedback-operation',id=record['id'],version=1,execution='skip')
   self.assertEqual(save(self.db,{'id':4},feedback,True)['data']['execution'],'skip')
   stopped=save(self.db,{'id':4},body.model_copy(update={'id':record['id'],'version':1,'operationKey':'past-stop-operation','state':'stopped'}))['data']
   self.assertEqual(stopped['state'],'stopped')

 def test_cancel_saved_snapshot_replay_revision_and_owner(self):
  user={'id':4};first=save(self.db,user,self.body())['data']
  cancel=self.body(id=first['id'],version=1,operationKey='cancel-snapshot-1',state='cancelled')
  with self.assertRaises(HTTPException):save(self.db,{'id':6},cancel)
  with self.assertRaises(HTTPException):save(self.db,user,cancel.model_copy(update={'operationKey':'cancel-with-edit','title':'unsaved edit'}))
  result=save(self.db,user,cancel)['data']
  self.assertEqual(result['state'],'cancelled');self.assertEqual(result['version'],2)
  self.assertEqual(result,save(self.db,user,cancel)['data'])
  with self.assertRaises(HTTPException):save(self.db,user,cancel.model_copy(update={'operationKey':'cancel-old-version'}))
  self.assertEqual(listing(user,self.db)['data']['items'][0],{**result,'executionStatus':None})
  with self.assertRaises(HTTPException):save(self.db,user,self.body(operationKey='cancel-unsaved-plan',state='cancelled'))

 def test_execution_summary_uses_current_version_and_all_feedback(self):
  import json
  from app.api.small_plans import events
  user={'id':4};first=save(self.db,user,self.body())['data']
  for index in range(105):
   record={'kind':'feedback','planId':first['id'] if index==0 else 'b'*32,'planVersion':1,'execution':'skipped' if index==0 else 'done','feeling':'','recordedAt':f'2026-11-06T01:{index//60:02d}:{index%60:02d}+00:00'}
   self.db.execute(events.insert().values(id='summary-event-'+str(index),owner='4',request='{}',result=json.dumps(record)))
  self.db.commit();result=listing(user,self.db)['data']
  self.assertEqual(len(result['feedback']),100);self.assertTrue(result['feedbackTruncated'])
  self.assertEqual(result['items'][0]['executionStatus'],'skipped')
  changed=save(self.db,user,self.body(id=first['id'],version=1,operationKey='edit-summary-plan'))['data']
  self.assertEqual(changed['version'],2);self.assertIsNone(listing(user,self.db)['data']['items'][0]['executionStatus'])

 def test_plan_context_timezone_and_legacy_edit_preservation(self):
  body=self.body(actionId='self-selected-action',category='rest',timezone='Asia/Shanghai',scheduledAt='2099-11-04T18:30:00Z')
  record=save(self.db,{'id':4},body)['data']
  self.assertEqual(record['date'],'2099-11-05');self.assertEqual(record['timezone'],'Asia/Shanghai')
  edited=save(self.db,{'id':4},self.body(id=record['id'],version=1,operationKey='context-legacy-edit',scheduledAt='2099-11-05T18:30:00Z'))['data']
  self.assertEqual(edited['date'],'2099-11-06');self.assertEqual(edited['actionId'],'self-selected-action')
  self.assertEqual(edited['category'],'rest')
 def test_incomplete_or_invalid_context_rejected_and_old_replay_compatible(self):
  from app.api.small_plans import events,frozen
  for patch in [{'actionId':'action'},{'actionId':'action','category':'rest','timezone':'+15:00'},{'actionId':'action','category':'rest','timezone':'unknown-zone'},{'actionId':' ','category':'rest','timezone':'UTC'}]:
   with self.assertRaises(HTTPException):save(self.db,{'id':4},self.body(**patch))
  original=self.body();record=save(self.db,{'id':4},original)['data']
  old=original.model_dump(mode='json')
  for key in ['topicId','actionId','category','timezone','distinction']:old.pop(key)
  self.db.execute(events.update().where(events.c.owner=='4',events.c.id==original.operationKey).values(request=frozen({'feedback':False,**old})));self.db.commit()
  self.assertEqual(save(self.db,{'id':4},self.body())['data'],record)

 def test_context_fixed_offset_and_cancel_cannot_change_action(self):
  body=self.body(actionId='action-1',category='rest',timezone='+14:00',scheduledAt='2099-11-04T12:30:00Z')
  first=save(self.db,{'id':4},body)['data'];self.assertEqual(first['date'],'2099-11-05')
  bad=body.model_copy(update={'id':first['id'],'version':1,'state':'cancelled','operationKey':'cancel-context-bad','actionId':'other-action'})
  with self.assertRaises(HTTPException):save(self.db,{'id':4},bad)
  cancelled=save(self.db,{'id':4},self.body(id=first['id'],version=1,state='cancelled',operationKey='cancel-context-good',scheduledAt=first['scheduledAt']))['data']
  self.assertEqual(cancelled['actionId'],'action-1');self.assertEqual(cancelled['timezone'],'+14:00');self.assertEqual(cancelled['state'],'cancelled')

 def test_same_context_reuses_original_and_explicit_distinction_is_separate(self):
  body=self.body(actionId='action-1',category='rest',timezone='+08:00')
  first=save(self.db,{'id':4},body)['data']
  repeat=body.model_copy(update={'operationKey':'second-same-context','title':'different draft','actionId':'action-2'})
  reused=save(self.db,{'id':4},repeat)['data']
  self.assertEqual(reused['id'],first['id']);self.assertTrue(reused['reused']);self.assertEqual(reused['title'],first['title'])
  self.assertEqual(save(self.db,{'id':4},repeat)['data'],reused)
  second=save(self.db,{'id':4},body.model_copy(update={'operationKey':'explicit-second-context','distinction':'Separate evening arrangement'}))['data']
  self.assertNotEqual(second['id'],first['id']);self.assertEqual(second['distinction'],'Separate evening arrangement')
  third=save(self.db,{'id':4},body.model_copy(update={'operationKey':'same-explicit-second','distinction':'Separate evening arrangement'}))['data']
  self.assertEqual(third['id'],second['id']);self.assertTrue(third['reused'])
  other=save(self.db,{'id':6},body)['data'];self.assertNotEqual(other['id'],first['id'])
 def test_context_claim_moves_on_edit_and_releases_on_cancel(self):
  body=self.body(actionId='action-1',category='rest',timezone='UTC')
  first=save(self.db,{'id':4},body)['data']
  changed=save(self.db,{'id':4},body.model_copy(update={'id':first['id'],'version':1,'operationKey':'context-move-day','scheduledAt':datetime(2099,11,5,21,tzinfo=timezone.utc)}))['data']
  original_day=save(self.db,{'id':4},body.model_copy(update={'operationKey':'context-original-day'}))['data']
  self.assertNotEqual(original_day['id'],first['id'])
  cancelled=save(self.db,{'id':4},body.model_copy(update={'id':changed['id'],'version':2,'operationKey':'context-release-cancel','scheduledAt':datetime.fromisoformat(changed['scheduledAt']),'state':'cancelled'}))['data']
  replacement=save(self.db,{'id':4},body.model_copy(update={'operationKey':'context-replace-cancel','scheduledAt':datetime.fromisoformat(changed['scheduledAt'])}))['data']
  self.assertNotEqual(replacement['id'],cancelled['id'])

 def test_unique_context_conflict_recovers_committed_original(self):
  from unittest.mock import Mock
  from app.api.small_plans import claim_plan_context,context_key
  body=self.body(actionId='action-1',category='rest',timezone='UTC')
  first=save(self.db,{'id':4},body)['data'];key=context_key(first)
  original_execute=self.db.execute;reads=0
  def competing_execute(statement,*args,**kwargs):
   nonlocal reads
   reads+=1
   if reads==1:
    empty=Mock();empty.mappings.return_value.first.return_value=None;return empty
   return original_execute(statement,*args,**kwargs)
  with patch.object(self.db,'execute',side_effect=competing_execute):
   reused=claim_plan_context(self.db,'4','f'*32,key,True)
  self.assertEqual(reused['id'],first['id']);self.assertTrue(reused['reused'])
  self.assertEqual(len(listing({'id':4},self.db)['data']['items']),1)

class SmallPlanRoutingTests(unittest.TestCase):
 def test_production_registration_precedes_app_fallback(self):
  import ast
  from pathlib import Path
  from fastapi import FastAPI
  from starlette.routing import Match
  from app.api.small_plans import router as plan_router
  from app.api.app import router as fallback_router
  tree=ast.parse((Path(__file__).resolve().parents[1]/"app/main.py").read_text(encoding="utf-8"))
  calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=="include_router" and n.args and isinstance(n.args[0],ast.Name)]
  names=[n.args[0].id for n in sorted(calls,key=lambda n:n.lineno)]
  self.assertLess(names.index("small_plans_router"),names.index("app_router"))
  app=FastAPI();app.include_router(plan_router);app.include_router(fallback_router)
  for method,path in [("GET","/app/small-plans"),("POST","/app/small-plans"),("POST","/app/small-plans/feedback")]:
   scope={"type":"http","method":method,"path":path,"root_path":""}
   match=next(r for r in app.routes if r.matches(scope)[0]==Match.FULL)
   self.assertNotEqual(match.endpoint.__name__,"app_pending")
