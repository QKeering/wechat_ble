import unittest
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from pydantic import ValidationError
from app.api import xiaoqing_v3 as v,xiaoqing_v3_services as s
class ServicesTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine("sqlite://");v.metadata.create_all(self.engine);self.db=Session(self.engine)
  self.topic=v.create_topic(v.TopicBody(title="test topic"),"4",self.db)["data"]
 def tearDown(self):self.db.close();self.engine.dispose()
 def body(self,**changes):return s.DraftBody(**{**dict(operationKey="service-draft-one",topicId=self.topic["id"],question="test question"),**changes})
 def receiver(self):return v.put(self.db,"provider","verified-test-receiver","recipient",0,{"name":"TEST ONLY recipient","qualificationLabel":"test fixture only","verified":True,"enabled":True,"serviceActive":True})
 def test_no_receiver_is_draft_only_and_cancelled(self):
  self.assertEqual(s.recipients("4",self.db)["data"]["state"],"not_configured")
  body=self.body();draft=s.draft(body,"4",self.db)["data"]
  self.assertEqual(draft,s.draft(body,"4",self.db)["data"])
  self.assertEqual(draft["state"],"draft");self.assertIsNone(draft["submittedAt"])
  with self.assertRaises(HTTPException):s.submit(draft["id"],s.ConfirmBody(version=1,operationKey="submit-operation",confirmed=True),"4",self.db)
  self.assertEqual(s.withdraw(draft["id"],s.VersionBody(version=1),"4",self.db)["data"]["state"],"cancelled")
 def test_submit_receipt_does_not_invent_acceptance_and_is_idempotent(self):
  recipient=self.receiver();draft=s.draft(self.body(recipientId=recipient["id"]),"4",self.db)["data"]
  confirm=s.ConfirmBody(version=1,operationKey="submit-operation",confirmed=True)
  result=s.submit(draft["id"],confirm,"4",self.db)["data"]
  self.assertEqual(result,s.submit(draft["id"],confirm,"4",self.db)["data"])
  self.assertEqual(result["state"],"submitted")
  for key in ["acceptance","appointment","completion"]:self.assertIsNone(result[key])
  self.assertEqual(result["deliveryChannel"],"platform_service_inbox")
  with self.assertRaises(HTTPException):s.submit(draft["id"],confirm.model_copy(update={"confirmed":False}),"4",self.db)
  with self.assertRaises(HTTPException):s.submit(draft["id"],confirm,"6",self.db)
  self.assertEqual(s.listing("6",self.db)["data"]["items"],[])
  self.assertEqual(s.withdraw(draft["id"],s.VersionBody(version=2),"4",self.db)["data"]["state"],"withdrawn")
 def test_attachment_scope_and_source_changes_block_submission(self):
  recipient=self.receiver()
  with patch.object(v,"daily_summary",return_value={"sleepTotalTime":300}):
   scope=v.scope_put(self.topic["id"],v.ScopeBody(version=0,date="2026-11-01",sleep=True),"4",self.db)["data"]
   draft=s.draft(self.body(recipientId=recipient["id"],scopeVersion=1,recordIds=[scope["records"][0]["recordId"]]),"4",self.db)["data"]
  with patch.object(v,"daily_summary",return_value={"sleepTotalTime":400}):
   with self.assertRaises(HTTPException) as caught:s.submit(draft["id"],s.ConfirmBody(version=1,operationKey="submit-operation",confirmed=True),"4",self.db)
   self.assertEqual(caught.exception.status_code,409)
  with self.assertRaises(ValidationError):self.body(acceptance={"fake":True})
 def test_directory_verification_and_cross_account_topics(self):
  v.put(self.db,"provider","unverified-test","recipient",0,{"name":"unverified","verified":False,"enabled":True,"serviceActive":True})
  self.assertEqual(s.recipients("4",self.db)["data"]["items"],[])
  with self.assertRaises(HTTPException):s.draft(self.body(),"6",self.db)
