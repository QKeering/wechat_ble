import unittest
from unittest.mock import patch
from sqlalchemy import create_engine,MetaData,Table,Column,String,Text,select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.api import app as a
from app.services import feedback_request as f

class Request:
 def __init__(self,payload):self.payload=payload
 async def json(self):return self.payload

class FeedbackSubmitTests(unittest.IsolatedAsyncioTestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');meta=MetaData()
  names=['user_id','nickname','phone','category','category_label','description','images_json','contact','device_mac','device_name','device_model','firmware_version','app_version','platform','system_info_json','source_page','source_faq_id','source_faq_title']
  self.table=Table('user_feedback',meta,Column('feedback_no',String,primary_key=True),*[Column(name,Text) for name in names]);meta.create_all(self.engine);f.metadata.create_all(self.engine)
  self.db=Session(self.engine);self.schema=patch.object(a,'ensure_feedback_schema',return_value=None);self.schema.start();self.addCleanup(self.schema.stop)
 def tearDown(self):self.db.close();self.engine.dispose()
 def payload(self):return {'operationKey':'feedback-preview-test','category':'other','description':'仅供测试的反馈内容，不是真实用户资料','images':[],'userId':999}
 async def test_same_request_returns_original_receipt_without_second_feedback(self):
  with patch.object(a,'_customer_service_payload',return_value={}):
   first=await a.submit_feedback(Request(self.payload()),db=self.db,user={'id':4})
   replay=await a.submit_feedback(Request(self.payload()),db=self.db,user={'id':4})
   self.assertEqual(first,replay)
   rows=self.db.execute(select(self.table)).mappings().all();self.assertEqual(len(rows),1);self.assertEqual(rows[0]['user_id'],'4')
   with self.assertRaises(HTTPException):await a.submit_feedback(Request({**self.payload(),'description':'另一个反馈内容，不能重用请求编号'}),db=self.db,user={'id':4})
 async def test_failed_receipt_rolls_back_feedback_and_claim_then_retries(self):
  with patch.object(a,'_customer_service_payload',side_effect=RuntimeError('test-only failure')):
   with self.assertRaises(RuntimeError):await a.submit_feedback(Request(self.payload()),db=self.db,user={'id':4})
  self.db.rollback();self.assertEqual(self.db.execute(select(self.table)).all(),[])
  with patch.object(a,'_customer_service_payload',return_value={}):
   result=await a.submit_feedback(Request(self.payload()),db=self.db,user={'id':4})
  self.assertTrue(result['data']['feedbackId']);self.assertEqual(len(self.db.execute(select(self.table)).all()),1)

 async def test_preview_protocol_reports_retry_support_without_writing(self):
  capability=a.feedback_capabilities({"id":4})["data"]
  self.assertTrue(capability["idempotentRequest"])
  self.assertEqual(capability["protocol"],"feedback-preview-v1")
  self.assertEqual(self.db.execute(select(self.table)).all(),[])

 async def test_new_protocol_does_not_accept_client_owner_when_identity_missing(self):
  with self.assertRaises(HTTPException) as caught:
   await a.submit_feedback(Request(self.payload()),db=self.db,user={})
  self.assertEqual(caught.exception.status_code,401)
  self.assertEqual(self.db.execute(select(self.table)).all(),[])
