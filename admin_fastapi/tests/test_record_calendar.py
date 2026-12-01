import unittest
from sqlalchemy import create_engine,text
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.api.record_calendar import read_calendar

class RecordCalendarTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');self.db=Session(self.engine)
  self.db.execute(text('create table health_daily_summary (id integer, user_id integer, record_date text, sleep_total_time real, update_time text)'))
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_month_owner_latest_and_unknown(self):
  for row in [(1,4,'2026-10-01',300,'2026-10-01'),(2,4,'2026-10-01',0,'2026-10-02'),(3,4,'2026-10-02',360,'2026-10-02'),(4,6,'2026-10-03',400,'2026-10-03'),(5,4,'2026-09-30',360,'2026-10-01')]:
   self.db.execute(text('insert into health_daily_summary values (:id,:owner,:day,:minutes,:updated)'),dict(zip(['id','owner','day','minutes','updated'],row)))
  self.db.commit();data=read_calendar('2026-10',{'id':4},self.db)['data'];items={r['date']:r['state'] for r in data['items']}
  self.assertEqual(len(items),31);self.assertEqual(items['2026-10-01'],'summary_without_sleep');self.assertEqual(items['2026-10-02'],'sleep_record');self.assertEqual(items['2026-10-03'],'not_indexed');self.assertNotIn('2026-09-30',items)
  self.assertTrue(all(set(r)=={'date','state'} for r in data['items']))
 def test_invalid_and_future(self):
  for month in ['bad','2026-13','2099-01']:
   with self.assertRaises(HTTPException) as error:read_calendar(month,{'id':4},self.db)
   self.assertEqual(error.exception.status_code,422)
 def test_missing_index_is_unavailable_not_empty(self):
  self.db.execute(text('drop table health_daily_summary'));self.db.commit()
  with self.assertRaises(HTTPException) as error:read_calendar('2026-10',{'id':4},self.db)
  self.assertEqual(error.exception.status_code,503)
 def test_production_registration_precedes_app_fallback(self):
  import ast
  from pathlib import Path
  tree=ast.parse((Path(__file__).resolve().parents[1]/'app/main.py').read_text(encoding='utf-8'))
  nodes=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='include_router' and n.args and isinstance(n.args[0],ast.Name)]
  names=[n.args[0].id for n in sorted(nodes,key=lambda n:n.lineno)]
  self.assertLess(names.index('record_calendar_router'),names.index('app_router'))
