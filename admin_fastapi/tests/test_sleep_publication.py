import unittest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.services.sleep_publication import begin,acknowledge,read,frozen_rows
class PublicationTests(unittest.TestCase):
 def setUp(self):self.engine=create_engine('sqlite://');self.db=Session(self.engine)
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_interruption_restart_and_full_completion(self):
  begin(self.db,6,'s',lambda:([{'start_time':'2026-11-24 00:00:00','sleep_time':420}],[]))
  self.assertFalse(acknowledge(self.db,6,'s',0,2,False,True))
  self.db.close();self.db=Session(self.engine)
  begin(self.db,6,'s',lambda: self.fail('must not publish intermediate four hours'))
  self.assertEqual(frozen_rows(self.db,6,date(2026,11,23),date(2026,11,25))[0][0]['sleep_time'],420)
  self.assertIsNone(read(self.db,7))
  self.assertTrue(acknowledge(self.db,6,'s',1,2,True,True))
  self.assertIsNone(frozen_rows(self.db,6,date(2026,11,23),date(2026,11,25)))
 def test_last_batch_alone_and_failed_batch_cannot_publish(self):
  begin(self.db,6,'s',lambda:([],[]))
  self.assertFalse(acknowledge(self.db,6,'s',1,2,True,True))
  self.assertFalse(acknowledge(self.db,6,'s',0,2,False,False))
  self.assertTrue(acknowledge(self.db,6,'s',0,2,False,True))
 def test_remaining_records_are_rechunked_after_interruption(self):
  begin(self.db,6,'s',lambda:([],[]))
  for i in range(7):self.assertFalse(acknowledge(self.db,6,'s',i,8,False,True))
  self.assertFalse(acknowledge(self.db,6,'s',0,2,False,True))
  self.assertTrue(acknowledge(self.db,6,'s',1,2,True,True))
 def test_empty_baseline_is_not_partial_sleep(self):
  begin(self.db,6,'s',lambda:([],[]))
  self.assertEqual(frozen_rows(self.db,6,date(2026,11,23),date(2026,11,25)),([],[]))
  self.assertFalse(acknowledge(self.db,6,'s',-1,0,True,True))
if __name__=='__main__':unittest.main()
