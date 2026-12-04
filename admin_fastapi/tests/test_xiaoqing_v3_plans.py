import json
import unittest
from datetime import datetime,timezone,timedelta
from unittest.mock import patch
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.api import xiaoqing_v3 as v,small_plans as p
class V3PlanTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine("sqlite://");v.metadata.create_all(self.engine);p.metadata.create_all(self.engine);self.db=Session(self.engine)
  self.daily=patch.object(v,"daily_summary",return_value=None);self.daily.start();self.addCleanup(self.daily.stop)
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_shared_ledger_feedback_and_stopping(self):
  body=p.PlanBody(operationKey="v3-plan-unique-key",title="小计划",scheduledAt="2099-11-05T21:00:00+08:00",durationMinutes=10)
  record=v.plan_write(body,"4",self.db)["data"]
  self.assertEqual(p.listing({"id":4},self.db)["data"]["items"][0]["id"],record["id"])
  self.assertEqual(v.plan_listing("6",self.db)["data"]["items"],[])
  feedback=p.FeedbackBody(operationKey="v3-feedback-unique",id=record["id"],version=1,execution="not_done",feeling="想休息")
  v.plan_feedback(feedback,"4",self.db);v.plan_feedback(feedback,"4",self.db)
  self.assertEqual(len(v.plan_listing("4",self.db)["data"]["feedback"]),1)
  stopped=v.plan_write(body.model_copy(update={"id":record["id"],"version":1,"state":"stopped","operationKey":"v3-stop-unique"}),"4",self.db)["data"]
  self.assertEqual(stopped["state"],"stopped")
 def test_cancel_plan_invalidates_reminder_without_claiming_delivery(self):
  body=p.PlanBody(operationKey='cancel-v3-plan',title='QA',scheduledAt='2099-11-05T21:00:00+08:00',durationMinutes=10)
  plan=v.plan_write(body,'4',self.db)['data']
  v.reminder_choice_put(plan['id'],v.ReminderChoiceBody(version=0,planVersion=1,choice='none'),'4',self.db)
  cancelled=v.plan_write(body.model_copy(update={'id':plan['id'],'version':1,'operationKey':'cancel-v3-action','state':'cancelled'}),'4',self.db)['data']
  self.assertEqual(cancelled['state'],'cancelled')
  reminder=v.reminder_choice_get(plan['id'],'4',self.db)['data']
  self.assertEqual(reminder['choice'],'cancelled');self.assertEqual(reminder['delivery'],'unknown')
  with self.assertRaises(HTTPException):v.reminder_choice_put(plan['id'],v.ReminderChoiceBody(version=1,planVersion=2,choice='none'),'4',self.db)
 def test_skipped_feedback_distinct_from_no_feedback_choice(self):
  body=p.PlanBody(operationKey='skip-distinct-plan',title='QA',scheduledAt='2099-11-05T21:00:00+08:00',durationMinutes=10)
  plan=v.plan_write(body,'4',self.db)['data']
  for execution in ['skip','skipped']:
   feedback=p.FeedbackBody(operationKey='distinct-feedback-'+execution,id=plan['id'],version=1,execution=execution)
   saved=v.plan_feedback(feedback,'4',self.db)['data']
   self.assertEqual(saved['execution'],execution)
   self.assertEqual(v.plan_feedback(feedback,'4',self.db)['data'],saved)
  result=v.plan_review('4',self.db)['data']
  self.assertEqual(result['counts']['skip'],1);self.assertEqual(result['counts']['skipped'],1)
  self.assertEqual(result['total'],2)
  self.assertEqual(v.plan_listing('6',self.db)['data']['feedback'],[])
 def test_plan_topic_context_is_owner_scoped(self):
  topic_id='a'*32;v.put(self.db,'6',topic_id,'topic',0,{'title':'QA'})
  body=p.PlanBody(operationKey='context-topic-plan',title='QA',scheduledAt='2099-11-05T21:00:00+08:00',durationMinutes=10,topicId=topic_id,actionId='action-1',category='rest',timezone='+08:00')
  with self.assertRaises(HTTPException) as rejected:v.plan_write(body,'4',self.db)
  self.assertEqual(rejected.exception.status_code,404)
  result=v.plan_write(body,'6',self.db)['data'];self.assertEqual(result['topicId'],topic_id);self.assertEqual(result['date'],'2099-11-05')
 def test_week_counts_all_records_not_only_display_page(self):
  stamp=datetime.now(timezone(timedelta(hours=8))).replace(hour=0,minute=30).isoformat()
  for i in range(105):
   self.db.execute(p.events.insert().values(id=f"review-feedback-{i}",owner="4",request="{}",result=json.dumps({"kind":"feedback","recordedAt":stamp,"execution":"done","feeling":"","planId":"plan","planVersion":1})))
  old=(datetime.now(timezone.utc)-timedelta(days=8)).isoformat()
  for owner,recorded,key in [("6",stamp,"other-owner"),("4",old,"outside-window")]:
   self.db.execute(p.events.insert().values(id=key,owner=owner,request="{}",result=json.dumps({"kind":"feedback","recordedAt":recorded,"execution":"not_done"})))
  self.db.commit();result=v.plan_review("4",self.db)["data"]
  self.assertEqual(result["total"],105);self.assertEqual(result["counts"]["done"],105);self.assertEqual(len(result["items"]),100);self.assertTrue(result["truncated"])
  self.assertEqual(result["source"],"user_reported_feedback")
 def test_reminders_do_not_claim_sending_or_delivery(self):
  result=v.plan_reminders("4")["data"]
  self.assertEqual(result["state"],"not_configured");self.assertEqual(result["delivery"],"unknown")

 def test_explicit_no_reminder_replay_owner_and_plan_revision(self):
  body=p.PlanBody(operationKey="reminder-plan-key",title="plan",scheduledAt="2099-11-05T21:00:00+08:00",durationMinutes=10)
  plan=v.plan_write(body,"4",self.db)["data"]
  self.assertEqual(v.reminder_choice_get(plan["id"],"4",self.db)["data"]["choice"],"not_requested")
  choice=v.ReminderChoiceBody(version=0,planVersion=1,choice="none")
  saved=v.reminder_choice_put(plan["id"],choice,"4",self.db)["data"]
  self.assertEqual(saved["choice"],"none");self.assertEqual(saved["delivery"],"unknown")
  self.assertEqual(v.reminder_choice_put(plan["id"],choice,"4",self.db)["data"],saved)
  from fastapi import HTTPException
  with self.assertRaises(HTTPException):v.reminder_choice_get(plan["id"],"6",self.db)
  changed=body.model_copy(update={"operationKey":"reminder-plan-edit","id":plan["id"],"version":1,"title":"edited"})
  v.plan_write(changed,"4",self.db)
  self.assertEqual(v.reminder_choice_get(plan["id"],"4",self.db)["data"]["choice"],"invalidated")
  with self.assertRaises(HTTPException):v.reminder_choice_put(plan["id"],choice,"4",self.db)
  v.reminder_choice_put(plan["id"],v.ReminderChoiceBody(version=1,planVersion=2,choice="none"),"4",self.db)
  stopped=changed.model_copy(update={"operationKey":"reminder-plan-stop","version":2,"state":"stopped"})
  v.plan_write(stopped,"4",self.db)
  self.assertEqual(v.reminder_choice_get(plan["id"],"4",self.db)["data"]["choice"],"cancelled")
 def test_unavailable_provider_cannot_enable_reminders(self):
  from pydantic import ValidationError
  with self.assertRaises(ValidationError):v.ReminderChoiceBody(version=0,planVersion=1,choice="enable")

 def test_week_sleep_missing_invalid_and_diary_are_separate(self):
  today=datetime.now(timezone(timedelta(hours=8))).date()
  v.body_diary.save_diary(v.body_diary.DiaryBody(date=today,version=0,feeling="还好",note="my feeling"),{"id":4},self.db)
  samples=[{"sleepTotalTime":300},{"sleepTotalTime":420},None,{"sleepTotalTime":0},{"sleepTotalTime":float("nan")},{"sleepTotalTime":1000},{"sleepTotalTime":True}]
  with patch.object(v,"daily_summary",side_effect=samples) as read:
   result=v.plan_review("4",self.db)["data"]
  self.assertEqual(read.call_count,7)
  self.assertTrue(all(call.args[1]==4 for call in read.call_args_list))
  self.assertEqual(result["sleep"]["reportedNights"],2)
  self.assertEqual(result["sleep"]["missingNights"],5)
  self.assertEqual(result["sleep"]["averageMinutes"],360)
  self.assertIsNone(result["sleep"]["validNights"])
  self.assertEqual(result["total"],0)
  self.assertEqual(result["diary"]["items"][0]["note"],"my feeling")
  self.assertEqual(len(result["sleep"]["items"]),7)
 def test_week_sleep_failure_is_not_zero_or_no_record(self):
  from sqlalchemy.exc import SQLAlchemyError
  with patch.object(v,"daily_summary",side_effect=SQLAlchemyError("test-only")) as read:
   result=v.plan_review("4",self.db)["data"]
  self.assertEqual(read.call_count,1)
  self.assertEqual(result["sleep"]["failedNights"],7)
  self.assertEqual(result["sleep"]["missingNights"],0)
  self.assertIsNone(result["sleep"]["averageMinutes"])

class MiniWeeklyReviewTests(unittest.TestCase):
 setUp=V3PlanTests.setUp
 tearDown=V3PlanTests.tearDown
 def test_mini_review_uses_authenticated_owner_without_ai_approval(self):
  with patch.object(v.ai_lab,'get_status',side_effect=AssertionError('No AI approval read for baseline records')):
   result=p.weekly_review({'id':6},self.db)['data']
  self.assertEqual(result['total'],0)
  self.assertEqual(len(result['sleep']['items']),7)
 def test_mini_reminder_selection_owner_and_plan_version(self):
  plan=p.write(p.PlanBody(operationKey='mini-reminder-test',title='plan',scheduledAt='2099-11-05T10:00:00+08:00',durationMinutes=10),{'id':4},self.db)['data']
  self.assertEqual(p.reminder_selection(plan['id'],{'id':4},self.db)['data']['choice'],'not_requested')
  with self.assertRaises(HTTPException):p.reminder_selection(plan['id'],{'id':6},self.db)
  body=p.ReminderSelectionBody(version=0,planVersion=1,choice='none')
  saved=p.save_reminder_selection(plan['id'],body,{'id':4},self.db)['data']
  self.assertEqual(saved['choice'],'none');self.assertEqual(saved['sending'],'not_started');self.assertEqual(saved['delivery'],'unknown')
  self.assertEqual(p.save_reminder_selection(plan['id'],body,{'id':4},self.db)['data'],saved)
