import ast
import unittest
from pathlib import Path
from unittest.mock import patch
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session
from fastapi import HTTPException
from pydantic import ValidationError
from app.api import xiaoqing_v3 as v
from app.api import xiaoqing_v3_reports as r
class ReportTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine("sqlite://");v.metadata.create_all(self.engine);self.db=Session(self.engine)
 def tearDown(self):self.db.close();self.engine.dispose()
 def body(self,**changes):
  data=dict(operationKey="report-operation-1",projectId="project-test",projectName="test report",sampleType="blood",sampledAt="2026-11-01T08:00:00+08:00",assessor="declared assessor",method="declared method",methodVersion="1",result="7.8",unit="test unit",referenceSource="original report",sourceName="user source")
  return r.ReportBody(**{**data,**changes})
 def test_owner_replay_and_verified_flag_cannot_be_forged(self):
  first=r.create(self.body(),"4",self.db)["data"]
  self.assertEqual(first,r.create(self.body(),"4",self.db)["data"])
  self.assertFalse(first["sourceVerified"])
  self.assertEqual(len(r.listing("4",self.db)["data"]["items"]),1)
  self.assertEqual(r.listing("6",self.db)["data"]["items"],[])
  with self.assertRaises(HTTPException):r.detail(first["id"],"6",self.db)
  with self.assertRaises(HTTPException):r.create(self.body(result="different"),"4",self.db)
  with self.assertRaises(ValidationError):self.body(sourceVerified=True)
 def test_pending_values_excluded_scope_withdraw_invalidates(self):
  record=r.create(self.body(),"4",self.db)["data"]
  topic=v.create_topic(v.TopicBody(title="report question"),"4",self.db)["data"]
  sc=v.scope_put(topic["id"],v.ScopeBody(version=0,date="2026-11-01",reportIds=[record["id"]]),"4",self.db)["data"]
  self.assertEqual(sc["records"][0]["type"],"report")
  self.assertNotIn("result",sc["records"][0]["values"])
  self.assertEqual(sc["records"][0]["quality"],"review_required")
  with self.assertRaises(HTTPException):v.scope_put(topic["id"],v.ScopeBody(version=0,date="2026-11-01",reportIds=[record["id"]]),"6",self.db)
  r.withdraw(record["id"],r.WithdrawBody(version=1),"4",self.db)
  with self.assertRaises(HTTPException) as caught:v.topic_chat(topic["id"],v.ChatBody(operationKey="report-chat-operation",question="question",scopeVersion=1),"4",self.db)
  self.assertEqual(caught.exception.status_code,409)
 def test_source_validation_and_capabilities(self):
  for changes in [dict(assessor=" "),dict(sampledAt="2026-11-01T08:00:00"),dict(sampledAt="2099-11-01T08:00:00+08:00")]:
   with self.assertRaises(ValidationError):self.body(**changes)
  self.assertEqual(r.capabilities("4")["data"]["projects"],[])
 def test_routes_before_app_catchall(self):
  tree=ast.parse((Path(__file__).resolve().parents[1]/"app/main.py").read_text(encoding="utf-8"))
  calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=="include_router" and n.args and isinstance(n.args[0],ast.Name)]
  names=[n.args[0].id for n in sorted(calls,key=lambda n:n.lineno)]
  self.assertLess(names.index("xiaoqing_v3_reports_router"),names.index("app_router"))
