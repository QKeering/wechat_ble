import unittest
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.api import report_records as r
from app.api.app import app_user
from app.db.session import get_db

class BasicReportTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine("sqlite://",connect_args={"check_same_thread":False},poolclass=StaticPool)
  self.owner=4
  self.app=FastAPI();self.app.include_router(r.router)
  self.app.dependency_overrides[app_user]=lambda:{"id":self.owner}
  def db():
   with Session(self.engine) as session:yield session
  self.app.dependency_overrides[get_db]=db
  self.client=TestClient(self.app)
 def tearDown(self):self.client.close();self.engine.dispose()
 def payload(self):
  return dict(operationKey="basic-report-001",projectId="user-report",projectName="QA report",sampleType="declared sample",sampledAt="2026-11-01T08:00:00+08:00",assessor="declared assessor",method="declared method",methodVersion="1",result="7.8",unit="original unit",referenceSource="original report",sourceName="user supplied")
 def test_basic_owner_without_ai_approval_and_shared_record(self):
  with patch("app.services.ai_lab.get_status",side_effect=AssertionError("Basic records must not require AI approval")):
   first=self.client.post("/app/reports",json=self.payload());self.assertEqual(first.status_code,200)
   saved=first.json()["data"];self.assertFalse(saved["sourceVerified"])
   self.assertEqual(self.client.post("/app/reports",json=self.payload()).json()["data"],saved)
   self.assertEqual(len(self.client.get("/app/reports").json()["data"]["items"]),1)
   self.owner=6
   self.assertEqual(self.client.get("/app/reports").json()["data"]["items"],[])
   self.assertEqual(self.client.get("/app/reports/"+saved["id"]).status_code,404)
   self.owner=4
   self.assertEqual(self.client.post("/app/reports/"+saved["id"]+"/withdraw",json={"version":9}).status_code,409)
   self.assertEqual(self.client.post("/app/reports/"+saved["id"]+"/withdraw",json={"version":1}).status_code,200)
 def test_validation_and_capability_do_not_start_professional_test(self):
  self.assertEqual(self.client.get("/app/reports/capabilities").json()["data"]["projects"],[])
  self.assertEqual(self.client.post("/app/reports",json={**self.payload(),"sourceVerified":True}).status_code,422)
  self.assertEqual(self.client.post("/app/reports",json={**self.payload(),"sampledAt":"2026-11-01T08:00:00"}).status_code,422)

 def test_paging_ties_owner_isolation_and_newer_insert(self):
  from app.api.xiaoqing_v3 import objects
  import json
  with self.engine.begin() as con:
   objects.metadata.create_all(con)
   for i in range(105):
    key=f"{i:032x}";body={"id":key,"version":1,"updatedAt":"2026-11-01T00:00:00+00:00","declared":{"projectName":"QA"}}
    con.execute(objects.insert().values(id=key,owner="4",kind="report",version=1,body=json.dumps(body)))
  first=self.client.get("/app/reports").json()["data"]
  self.assertEqual(first["total"],105);self.assertEqual(len(first["items"]),100);self.assertTrue(first["hasMore"])
  with self.engine.begin() as con:
   key="f"*32;body={"id":key,"version":1,"updatedAt":"2026-11-02T00:00:00+00:00"}
   con.execute(objects.insert().values(id=key,owner="4",kind="report",version=1,body=json.dumps(body)))
  second=self.client.get("/app/reports",params={"cursor":first["nextCursor"]}).json()["data"]
  self.assertEqual(len(second["items"]),5);self.assertFalse(second["hasMore"])
  self.assertEqual(len({r["id"] for r in first["items"]+second["items"]}),105)
  self.owner=6;self.assertEqual(self.client.get("/app/reports",params={"cursor":first["nextCursor"]}).json()["data"]["items"],[])
  self.assertEqual(self.client.get("/app/reports",params={"cursor":"invalid"}).status_code,422)
  self.assertEqual(self.client.get("/app/reports",params={"limit":101}).status_code,422)
