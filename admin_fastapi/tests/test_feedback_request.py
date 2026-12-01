import unittest
from fastapi import HTTPException
from sqlalchemy import create_engine,MetaData,Table,Column,String,select
from sqlalchemy.orm import Session
from app.services import feedback_request as f

class FeedbackRequestTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');f.metadata.create_all(self.engine);meta=MetaData();self.feedback=Table('test_feedback',meta,Column('id',String,primary_key=True));meta.create_all(self.engine);self.db=Session(self.engine)
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_replay_and_owner_isolation(self):
  payload={'operationKey':'feedback-request-1','description':'test only','images':[]}
  key,receipt=f.begin(self.db,4,payload);self.assertIsNone(receipt)
  self.db.execute(self.feedback.insert().values(id='receipt-1'));f.finish(self.db,4,key,payload,{'feedbackId':'receipt-1'});self.db.commit()
  self.assertEqual(f.begin(self.db,4,payload)[1],{'feedbackId':'receipt-1'})
  self.assertIsNone(f.begin(self.db,6,payload)[1]);self.db.rollback()
  with self.assertRaises(HTTPException):f.begin(self.db,4,{**payload,'description':'changed'})
  self.assertEqual(len(self.db.execute(select(self.feedback)).all()),1)
 def test_transaction_rollback_does_not_leave_claim_or_feedback(self):
  payload={'operationKey':'feedback-request-2','description':'test only'}
  key,_=f.begin(self.db,4,payload);self.db.execute(self.feedback.insert().values(id='rolled-back'));f.finish(self.db,4,key,payload,{'feedbackId':'rolled-back'});self.db.rollback()
  self.assertEqual(self.db.execute(select(self.feedback)).all(),[])
  self.assertIsNone(f.begin(self.db,4,payload)[1]);self.db.rollback()
 def test_legacy_and_invalid_keys(self):
  self.assertEqual(f.begin(self.db,4,{'description':'legacy'}),(None,None))
  with self.assertRaises(HTTPException):f.begin(self.db,None,{'operationKey':'feedback-request-3'})
  with self.assertRaises(HTTPException):f.begin(self.db,4,{'operationKey':'bad'})
