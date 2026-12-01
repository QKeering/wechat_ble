import unittest
from datetime import date, timedelta
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from pydantic import ValidationError
from app.api import body_diary as d

class BodyDiaryTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');d.metadata.create_all(self.engine);self.db=Session(self.engine)
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_ownership_revision_and_acknowledgement_retry(self):
  body=d.DiaryBody(date='2026-01-01',version=0,feeling='还好',note=' my words ')
  first=d.save_diary(body,{'id':4},self.db)['data']
  self.assertEqual(first['note'],'my words');self.assertFalse(first['aiUse'])
  self.assertEqual(d.save_diary(body,{'id':4},self.db)['data'],first)
  self.assertEqual(d.list_diary({'id':6},self.db)['data']['items'],[])
  with self.assertRaises(HTTPException) as error:d.save_diary(body.model_copy(update={'note':'changed'}),{'id':4},self.db)
  self.assertEqual(error.exception.status_code,409)
  updated=d.save_diary(body.model_copy(update={'version':1,'note':''}),{'id':4},self.db)['data']
  self.assertEqual(updated['version'],2);self.assertEqual(updated['note'],'')
  self.assertEqual(len(d.list_diary({'id':4},self.db)['data']['items']),1)
 def test_invalid_future_and_forged_owner(self):
  with self.assertRaises(ValidationError):d.DiaryBody(date='2026-02-30',version=0,feeling='还好')
  with self.assertRaises(ValidationError):d.DiaryBody(date='2026-01-01',version=0,feeling='还好',owner='6')
  with self.assertRaises(HTTPException):d.save_diary(d.DiaryBody(date=date.today()+timedelta(days=3),version=0,feeling='还好'),{'id':4},self.db)
 def test_route_precedes_app_fallback(self):
  source=(Path(__file__).parents[1]/'app/main.py').read_text(encoding='utf-8')
  self.assertLess(source.index('app.include_router(body_diary_router)'),source.index('app.include_router(app_router)'))

 def test_document_feelings_and_legacy_are_preserved_without_grant(self):
  feelings=['睡得很好','还可以','起床仍有些累','说不清','还好','有些累','想休息一下']
  for index,feeling in enumerate(feelings):
   with self.subTest(feeling=feeling):
    body=d.DiaryBody(date=date(2026,1,2)+timedelta(days=index),version=0,feeling=feeling,note='original words')
    saved=d.save_diary(body,{'id':4},self.db)['data']
    self.assertEqual(saved['feeling'],feeling);self.assertFalse(saved['aiUse']);self.assertFalse(saved['externalSharing'])
    self.assertEqual(d.save_diary(body,{'id':4},self.db)['data'],saved)
    self.assertIsNone(d.read_day(self.db,6,body.date.isoformat()))
  self.assertEqual({r['feeling'] for r in d.list_diary({'id':4},self.db)['data']['items']},set(feelings))
  with self.assertRaises(ValidationError):d.DiaryBody(date='2026-01-01',version=0,feeling='invented diagnosis')
