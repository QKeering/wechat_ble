import unittest
from unittest.mock import patch
from datetime import date,timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from pydantic import ValidationError
from app.api import women_history as w

class WomenHistoryTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');w.metadata.create_all(self.engine);self.db=Session(self.engine)
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_legacy_days_not_expanded_and_sources_remain_distinct(self):
  with patch.object(w.health,'get_girl_health',return_value={'lastPeriodTime':'2026-01-01,2026-01-03','periodRuntime':5,'predictedDate':'2026-02-01'}):
   result=w.history({'id':4},self.db)['data']
   self.assertEqual([r['date'] for r in result['items']],['2026-01-03','2026-01-01'])
   self.assertFalse(result['predictionsIncluded']);self.assertIsNone(result['items'][0]['confirmedAt'])
 def test_confirmation_retry_owner_and_future(self):
  body=w.DateBody(date='2026-01-02')
  first=w.record_date(body,{'id':4},self.db)['data']
  self.assertEqual(w.record_date(body,{'id':4},self.db)['data'],first)
  with patch.object(w.health,'get_girl_health',return_value=None):
   self.assertEqual(w.history({'id':6},self.db)['data']['items'],[])
   self.assertEqual(len(w.history({'id':4},self.db)['data']['items']),1)
  with self.assertRaises(HTTPException):w.record_date(w.DateBody(date=date.today()+timedelta(days=4)),{'id':4},self.db)
  with self.assertRaises(ValidationError):w.DateBody(date='2026-01-01',userId=6)
 def test_edit_delete_concurrency_and_owner(self):
  first=w.record_date(w.DateBody(date='2026-01-02'),{'id':4},self.db)['data']
  change=w.ChangeDateBody(date='2026-01-03',expectedConfirmedAt=first['confirmedAt'])
  with self.assertRaises(HTTPException):w.change_date(date(2026,1,2),change,{'id':6},self.db)
  moved=w.change_date(date(2026,1,2),change,{'id':4},self.db)['data']
  self.assertEqual(moved['date'],'2026-01-03')
  with self.assertRaises(HTTPException):w.delete_date(date(2026,1,3),w.DeleteDateBody(expectedConfirmedAt=first['confirmedAt']),{'id':4},self.db)
  w.delete_date(date(2026,1,3),w.DeleteDateBody(expectedConfirmedAt=moved['confirmedAt']),{'id':6},self.db)
  self.assertIsNotNone(self.db.execute(w.select(w.records)).first())
  for _ in range(2):self.assertTrue(w.delete_date(date(2026,1,3),w.DeleteDateBody(expectedConfirmedAt=moved['confirmedAt']),{'id':4},self.db)['data']['deleted'])
  self.assertIsNone(self.db.execute(w.select(w.records)).first())
 def test_edit_conflict_does_not_merge_dates(self):
  a=w.record_date(w.DateBody(date='2026-01-02'),{'id':4},self.db)['data']
  w.record_date(w.DateBody(date='2026-01-03'),{'id':4},self.db)
  with self.assertRaises(HTTPException):w.change_date(date(2026,1,2),w.ChangeDateBody(date='2026-01-03',expectedConfirmedAt=a['confirmedAt']),{'id':4},self.db)
  self.assertEqual(len(self.db.execute(w.select(w.records)).all()),2)
