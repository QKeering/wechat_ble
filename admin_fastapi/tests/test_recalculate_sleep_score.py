import unittest
from sqlalchemy import create_engine,text
from sqlalchemy.orm import Session
from scripts.recalculate_sleep_score import recalculate
class Recalculation(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');self.db=Session(self.engine)
  self.db.execute(text('create table health_daily_summary(id integer primary key,user_id integer,record_date text,sleep_score real,update_time datetime)'))
  self.db.execute(text("insert into health_daily_summary values(1,362,'2026-11-11',46,null),(2,6,'2026-11-11',50,null),(3,362,'2026-11-10',60,null)"));self.db.commit()
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_one_row_only_and_preview(self):
  resolver=lambda *a:(83,{'status':'success','source':'upstream'})
  self.assertFalse(recalculate(self.db,362,'2026-11-11',False,resolver)['applied'])
  self.assertTrue(recalculate(self.db,362,'2026-11-11',True,resolver)['applied'])
  self.assertEqual(self.db.execute(text('select sleep_score from health_daily_summary order by id')).scalars().all(),[83,50,60])
 def test_failure_preserves_old(self):
  self.assertFalse(recalculate(self.db,362,'2026-11-11',True,lambda *a:(None,{'status':'unavailable'}))['applied'])
  self.assertEqual(self.db.execute(text('select sleep_score from health_daily_summary where id=1')).scalar(),46)

 def test_missing_summary_still_diagnoses_without_inserting(self):
  result=recalculate(self.db,12,'2026-11-15',True,lambda *a:(79,{'status':'success'}))
  self.assertEqual(result['matched_rows'],0);self.assertEqual(result['new_score'],79)
  self.assertFalse(result['applied'])
  self.assertEqual(self.db.execute(text('select count(*) from health_daily_summary')).scalar(),3)
