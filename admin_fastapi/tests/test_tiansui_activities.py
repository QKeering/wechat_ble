import unittest
from datetime import datetime,timedelta,timezone
from sqlalchemy import create_engine,text,select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.services import tiansui_activities as service,partner_identity as identity
class Activities(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine('sqlite://');self.db=Session(self.engine);service.init(self.db)
  self.db.execute(text('create table app_user(id integer primary key,status integer,del_flag integer)'))
  for owner in (1,2,3):self.db.execute(text('insert into app_user values(:id,0,0)'),{'id':owner})
  for owner in (1,2):self.db.execute(identity.links.insert().values(partner=identity.PARTNER,owner=owner,external_id='ts_'+str(owner)*32,created_at=datetime.now()))
  self.db.commit();start=datetime.now(timezone.utc)
  self.body={'request_id':'synthetic-001','source_activity_id':'a1','version':1,'action':'publish','renotify':False,'target':['ts_'+'1'*32],
   'content':{'title':'Synthetic','start_time':start.isoformat(),'end_time':(start+timedelta(days=1)).isoformat()}}
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_targets_read_versions_and_withdraw(self):
  first=service.receive(self.db,self.body);self.assertEqual(first,service.receive(self.db,self.body))
  self.assertEqual(len(service.visible(self.db,1)),1);self.assertEqual(service.visible(self.db,2),[]);self.assertEqual(service.visible(self.db,3),[])
  self.assertTrue(service.visible(self.db,1)[0]['unread']);self.assertTrue(service.visible(self.db,1)[0]['unread'])
  self.db.execute(service.reads.insert().values(activity='a1',owner=1,notice=1));self.db.commit()
  self.assertFalse(service.visible(self.db,1)[0]['unread'])
  ordinary={**self.body,'request_id':'synthetic-002','version':2,'action':'update'};service.receive(self.db,ordinary)
  self.assertFalse(service.visible(self.db,1)[0]['unread'])
  service.receive(self.db,{**ordinary,'request_id':'synthetic-003','version':3,'renotify':True})
  self.assertTrue(service.visible(self.db,1)[0]['unread'])
  with self.assertRaises(HTTPException):service.receive(self.db,{**ordinary,'request_id':'synthetic-004'})
  service.receive(self.db,{**ordinary,'request_id':'synthetic-005','version':4,'action':'withdraw'})
  self.assertFalse(service.visible(self.db,1)[0]['unread'])
 def test_revoke_target_and_invalid_publish(self):
  service.receive(self.db,self.body)
  self.db.execute(identity.links.delete().where(identity.links.c.owner==1));self.db.commit()
  self.assertEqual(service.visible(self.db,1),[])
  with self.assertRaises(HTTPException):service.receive(self.db,{**self.body,'request_id':'synthetic-bad','version':2,'target':['ts_'+'3'*32]})
 def test_expiry_and_request_conflict(self):
  service.receive(self.db,self.body)
  with self.assertRaises(HTTPException):service.receive(self.db,{**self.body,'version':2})
  expired={**self.body,'request_id':'synthetic-exp','version':2,'content':{**self.body['content'],'start_time':'2020-01-01T00:00:00+08:00','end_time':'2020-01-02T00:00:00+08:00'}}
  service.receive(self.db,expired);self.assertFalse(service.visible(self.db,1)[0]['unread'])

 def test_target_change_revokes_visibility(self):
  service.receive(self.db,self.body)
  service.receive(self.db,{**self.body,'request_id':'synthetic-target','version':2,'target':['ts_'+'2'*32]})
  self.assertEqual(service.visible(self.db,1),[])
  self.assertEqual(len(service.visible(self.db,2)),1)
 def test_multiple_activities_and_over_99_unread(self):
  for number in range(101):
   service.receive(self.db,{**self.body,'request_id':'synthetic-'+str(number),'source_activity_id':'a'+str(number)})
  rows=service.visible(self.db,1)
  self.assertEqual(sum(row['unread'] for row in rows),101)
 def test_login_api_detail_read_and_isolation(self):
  from fastapi import FastAPI
  from fastapi.testclient import TestClient
  from app.api.tiansui_activities import router,app_user,get_db
  app=FastAPI();app.include_router(router)
  app.dependency_overrides[app_user]=lambda:{'id':1}
  app.dependency_overrides[get_db]=lambda:self.db
  service.receive(self.db,self.body)
  # Use handlers directly to keep SQLite fixture in its owning thread.
  from app.api.tiansui_activities import listing,detail,mark
  self.assertEqual(listing(0,20,{'id':1},self.db)['data']['unread'],1)
  self.assertEqual(listing(0,20,{'id':2},self.db)['data']['eligible'],False)
  detail('a1',{'id':1},self.db)
  self.assertEqual(listing(0,20,{'id':1},self.db)['data']['unread'],1)
  for _ in range(2):mark('a1',1,{'id':1},self.db)
  self.assertEqual(listing(0,20,{'id':1},self.db)['data']['unread'],0)
  with self.assertRaises(HTTPException):detail('a1',{'id':2},self.db)
