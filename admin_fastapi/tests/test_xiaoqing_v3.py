import unittest
from unittest.mock import patch
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.api import xiaoqing_v3 as v
class V3Tests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine("sqlite://");v.metadata.create_all(self.engine);self.db=Session(self.engine)
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_memory_version_ownership_disable_delete(self):
  self.assertEqual(v.memory("4",self.db)["data"]["version"],0)
  first=v.save_memory(v.MemoryBody(version=0,enabled=True,note="简短回答"),"4",self.db)["data"]
  self.assertEqual(first["version"],1);self.assertEqual(v.memory("6",self.db)["data"]["note"],"")
  with self.assertRaises(HTTPException):v.save_memory(v.MemoryBody(version=0,enabled=True,note="stale"),"4",self.db)
  stopped=v.save_memory(v.MemoryBody(version=1,enabled=False,note="must clear"),"4",self.db)["data"]
  self.assertFalse(stopped["enabled"]);self.assertEqual(stopped["note"],"")
  v.delete_memory("4",self.db,expectedVersion=2);self.assertEqual(v.memory("4",self.db)["data"]["version"],3)
 def test_topics_are_owner_scoped(self):
  first=v.create_topic(v.TopicBody(title="这晚的睡眠"),"4",self.db)["data"]
  self.assertEqual(len(v.topics("4",self.db)["data"]["items"]),1)
  self.assertEqual(v.topics("6",self.db)["data"]["items"],[])
  with self.assertRaises(HTTPException):v.load(self.db,"6",first["id"],"topic")
 def test_qualification_fail_closed(self):
  for status in [-1,0,2]:
   with patch.object(v.ai_lab,"get_status",return_value={"status":status}):
    with self.assertRaises(HTTPException) as caught:v.identity({"id":4},self.db)
    self.assertEqual(caught.exception.status_code,403)
  with patch.object(v.ai_lab,"get_status",return_value={"status":1}):self.assertEqual(v.identity({"id":4},self.db),"4")

 def test_scope_snapshot_change_revoke_and_history(self):
  topic=v.create_topic(v.TopicBody(title="sleep"),"4",self.db)["data"]
  body=v.ScopeBody(version=0,date="2026-11-01",sleep=True)
  with patch.object(v,"daily_summary",return_value={"sleepTotalTime":380,"sleepScore":86}):
   scope=v.scope_put(topic["id"],body,"4",self.db)["data"]
   self.assertEqual(scope["records"][0]["values"]["sleepTotalTime"],380)
   with patch.object(v.ai_v3,"chat",return_value={"provider":"qwen","model":"test","text":"record explanation"}),patch.object(v.ai_lab,"get_status",return_value={"status":1}):
    message=v.topic_chat(topic["id"],v.ChatBody(operationKey="operation-123",question="question",scopeVersion=1),"4",self.db)["data"]
   self.assertEqual(message["scopeVersion"],1)
  with patch.object(v,"daily_summary",return_value={"sleepTotalTime":400,"sleepScore":86}):
   with self.assertRaises(HTTPException) as caught:v.topic_chat(topic["id"],v.ChatBody(operationKey="operation-456",question="question",scopeVersion=1),"4",self.db)
   self.assertEqual(caught.exception.status_code,409)
  v.scope_revoke(topic["id"],"4",self.db)
  with self.assertRaises(HTTPException):v.topic_chat(topic["id"],v.ChatBody(operationKey="operation-789",question="question",scopeVersion=1),"4",self.db)
  self.assertEqual(len(v.messages(topic["id"],"4",self.db)["data"]["items"]),1)
 def test_text_only_scope_does_not_read_health_and_mock_is_rejected(self):
  topic=v.create_topic(v.TopicBody(title="ordinary"),"4",self.db)["data"]
  with patch.object(v,"daily_summary") as read:
   v.scope_put(topic["id"],v.ScopeBody(version=0,date="2026-11-01"),"4",self.db)
   read.assert_not_called()
  with patch.object(v.ai_v3,"chat",return_value={"provider":"mock","text":"fake"}):
   with self.assertRaises(HTTPException) as caught:v.topic_chat(topic["id"],v.ChatBody(operationKey="operation-mock",question="question",scopeVersion=1),"4",self.db)
   self.assertEqual(caught.exception.status_code,503)
  self.assertEqual(v.messages(topic["id"],"4",self.db)["data"]["items"],[])

 def test_memory_delete_requires_version_and_never_resets_revision(self):
  v.save_memory(v.MemoryBody(version=0,enabled=True,note="first"),"4",self.db)
  with self.assertRaises(HTTPException):v.delete_memory("4",self.db)
  v.save_memory(v.MemoryBody(version=1,enabled=True,note="newer"),"4",self.db)
  with self.assertRaises(HTTPException):v.delete_memory("4",self.db,expectedVersion=1)
  self.assertEqual(v.memory("4",self.db)["data"]["note"],"newer")
  cleared=v.delete_memory("4",self.db,expectedVersion=2)["data"]
  self.assertEqual(cleared["version"],3);self.assertEqual(cleared["note"],"")
  self.assertEqual(v.delete_memory("4",self.db,expectedVersion=2)["data"],cleared)
  v.save_memory(v.MemoryBody(version=3,enabled=True,note="after delete"),"4",self.db)
  with self.assertRaises(HTTPException):v.delete_memory("4",self.db,expectedVersion=2)
  self.assertEqual(v.memory("4",self.db)["data"]["note"],"after delete")


 def test_topic_create_retry_is_owner_scoped_and_frozen(self):
  body=v.TopicBody(title="retry topic",operationKey="topic-retry-001")
  first=v.create_topic(body,"4",self.db)["data"]
  self.assertEqual(v.create_topic(body,"4",self.db)["data"],first)
  with self.assertRaises(HTTPException):v.create_topic(v.TopicBody(title="changed",operationKey=body.operationKey),"4",self.db)
  other=v.create_topic(body,"6",self.db)["data"]
  self.assertNotEqual(first["id"],other["id"])
  self.assertEqual(len(v.topics("4",self.db)["data"]["items"]),1)

class V3VoiceTests(unittest.IsolatedAsyncioTestCase):
 def setUp(self):
  self.engine=create_engine("sqlite://");v.metadata.create_all(self.engine);self.db=Session(self.engine)
 def tearDown(self):self.db.close();self.engine.dispose()
 def upload(self,content=b"audio",mime="audio/webm"):
  from io import BytesIO
  from starlette.datastructures import Headers
  from fastapi import UploadFile
  return UploadFile(BytesIO(content),filename="recording.webm",headers=Headers({"content-type":mime}))
 async def test_transcription_review_and_temporary_audio_removed(self):
  from pathlib import Path
  paths=[]
  def transcriber(path):
   paths.append(Path(path));self.assertTrue(Path(path).exists());return {"text":"请简短回答","status":"ok","provider":"aliyun-dashscope","model":"test"}
  with patch.object(v.ai_growth,"transcribe_audio_file",side_effect=transcriber),patch.object(v.ai_lab,"get_status",return_value={"status":1}):
   result=await v.transcribe(self.upload(),"4",self.db)
  self.assertEqual(result["data"]["state"],"review_required")
  self.assertFalse(paths[0].exists())
  self.assertEqual(self.db.execute(v.select(v.objects)).all(),[])
 async def test_rejects_empty_unsupported_and_oversized(self):
  for upload,status in [(self.upload(b""),422),(self.upload(b"bad","text/html"),415),(self.upload(b"a"*(v.VOICE_MAX_BYTES+1)),413)]:
   with self.assertRaises(HTTPException) as caught:await v.transcribe(upload,"4",self.db)
   self.assertEqual(caught.exception.status_code,status)
 async def test_provider_failure_does_not_return_fabricated_text(self):
  with patch.object(v.ai_growth,"transcribe_audio_file",return_value={"text":"","status":"pending_key"}),patch.object(v.ai_lab,"get_status",return_value={"status":1}):
   with self.assertRaises(HTTPException) as caught:await v.transcribe(self.upload(),"4",self.db)
   self.assertEqual(caught.exception.status_code,503)

class V3CancellationTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine("sqlite://");v.metadata.create_all(self.engine);self.db=Session(self.engine)
  self.topic=v.create_topic(v.TopicBody(title="cancel test"),"4",self.db)["data"]
  v.scope_put(self.topic["id"],v.ScopeBody(version=0,date="2026-11-01"),"4",self.db)
 def tearDown(self):self.db.close();self.engine.dispose()
 def body(self):return v.ChatBody(operationKey="cancel-operation-key",question="question",scopeVersion=1)
 def test_cancel_before_model_starts(self):
  v.cancel_chat(self.topic["id"],self.body().operationKey,"4",self.db)
  with patch.object(v.ai_v3,"chat") as provider:
   with self.assertRaises(HTTPException):v.topic_chat(self.topic["id"],self.body(),"4",self.db)
   provider.assert_not_called()
 def test_cancel_during_model_prevents_message_retention(self):
  def respond(*args):
   v.cancel_chat(self.topic["id"],self.body().operationKey,"4",self.db)
   return {"provider":"qwen","model":"test","text":"must not retain"}
  with patch.object(v.ai_v3,"chat",side_effect=respond),patch.object(v.ai_lab,"get_status",return_value={"status":1}):
   with self.assertRaises(HTTPException) as caught:v.topic_chat(self.topic["id"],self.body(),"4",self.db)
   self.assertEqual(caught.exception.status_code,409)
  self.assertEqual(v.messages(self.topic["id"],"4",self.db)["data"]["items"],[])
 def test_completed_cancel_does_not_falsely_claim_stopped(self):
  with patch.object(v.ai_v3,"chat",return_value={"provider":"qwen","model":"test","text":"completed"}),patch.object(v.ai_lab,"get_status",return_value={"status":1}):
   result=v.topic_chat(self.topic["id"],self.body(),"4",self.db)
   self.assertEqual(result,v.topic_chat(self.topic["id"],self.body(),"4",self.db))
  self.assertEqual(v.cancel_chat(self.topic["id"],self.body().operationKey,"4",self.db)["data"]["state"],"completed")
  with self.assertRaises(HTTPException):v.cancel_chat(self.topic["id"],self.body().operationKey,"6",self.db)

class V3AccessTests(unittest.TestCase):
 def test_access_status_uses_actual_approval_without_exposing_url(self):
  for status,label in [(-1,"未申请"),(0,"审核中"),(1,"已开放"),(2,"未通过")]:
   with patch.object(v.ai_lab,"get_status",return_value={"status":status,"remark":"test","jumpUrl":"must not leak"}):
    result=v.access_status({"id":4},None)["data"]
    self.assertEqual(result["approved"],status==1);self.assertEqual(result["label"],label);self.assertNotIn("jumpUrl",result)


class V3ReflectionTests(unittest.TestCase):
 def setUp(self):
  self.engine=create_engine("sqlite://");v.metadata.create_all(self.engine);self.db=Session(self.engine)
  self.topic=v.create_topic(v.TopicBody(title="my concern"),"4",self.db)["data"]["id"]
 def tearDown(self):self.db.close();self.engine.dispose()
 def test_save_restore_retry_and_concurrent_edit(self):
  body=v.ReflectionBody(version=0,duration="three days",note="my own words")
  saved=v.reflection_put(self.topic,body,"4",self.db)["data"]
  self.assertEqual(saved["version"],1);self.assertFalse(saved["aiUse"]);self.assertFalse(saved["externalSharing"])
  self.assertEqual(v.reflection_put(self.topic,body,"4",self.db)["data"],saved)
  self.assertEqual(v.reflection_get(self.topic,"4",self.db)["data"],saved)
  with self.assertRaises(HTTPException) as error:v.reflection_put(self.topic,v.ReflectionBody(version=0,note="different"),"4",self.db)
  self.assertEqual(error.exception.status_code,409)
  revised=v.reflection_put(self.topic,v.ReflectionBody(version=1,note="revised"),"4",self.db)["data"]
  self.assertEqual(revised["version"],2);self.assertEqual(revised["duration"],"")
 def test_owner_and_empty_input(self):
  with self.assertRaises(HTTPException) as error:v.reflection_get(self.topic,"6",self.db)
  self.assertEqual(error.exception.status_code,404)
  with self.assertRaises(HTTPException) as error:v.reflection_put(self.topic,v.ReflectionBody(version=0,note="  "),"4",self.db)
  self.assertEqual(error.exception.status_code,422)
  self.assertEqual(v.reflection_get(self.topic,"4",self.db)["data"]["version"],0)


class V3DiaryScopeTests(unittest.TestCase):
 def test_diary_requires_selection_and_revision_change_blocks_chat(self):
  from app.api import body_diary as d
  engine=create_engine("sqlite://");v.metadata.create_all(engine)
  with Session(engine) as db:
   d.save_diary(d.DiaryBody(date="2026-01-01",version=0,feeling="还好",note="own feeling"),{"id":4},db)
   topic=v.create_topic(v.TopicBody(title="diary topic"),"4",db)["data"]["id"]
   self.assertEqual(v.snapshot(db,"4",v.ScopeBody(version=0,date="2026-01-01")),[])
   self.assertEqual(v.snapshot(db,"6",v.ScopeBody(version=0,date="2026-01-01",feeling=True)),[])
   scope=v.scope_put(topic,v.ScopeBody(version=0,date="2026-01-01",feeling=True),"4",db)["data"]
   self.assertEqual(scope["records"][0]["values"]["note"],"own feeling")
   d.save_diary(d.DiaryBody(date="2026-01-01",version=1,feeling="有些累"),{"id":4},db)
   with patch.object(v.ai_v3,"chat") as provider:
    with self.assertRaises(HTTPException) as error:v.topic_chat(topic,v.ChatBody(operationKey="diary-op-123",question="explain",scopeVersion=1),"4",db)
    self.assertEqual(error.exception.status_code,409);provider.assert_not_called()
  engine.dispose()


class V3ReadOnlyRecordsTests(unittest.TestCase):
 def test_view_does_not_grant_scope_or_call_model(self):
  from datetime import date
  engine=create_engine("sqlite://");v.metadata.create_all(engine)
  with Session(engine) as db,patch.object(v,"daily_summary",return_value={"sleepTotalTime":380}) as read,patch.object(v.ai_v3,"chat") as chat:
   result=v.view_records(date(2026,1,1),"4",db)["data"]
   read.assert_called_once_with(db,4,"2026-01-01");chat.assert_not_called()
   self.assertFalse(result["aiUse"]);self.assertFalse(result["scopeConfirmed"])
   self.assertEqual(db.execute(v.select(v.objects)).all(),[])
   self.assertEqual(result["evidence"][0]["value"],380)
  engine.dispose()


class V3SharedDiaryTests(unittest.TestCase):
 def test_v3_and_app_share_same_diary_without_ai_consent(self):
  engine=create_engine("sqlite://");v.metadata.create_all(engine)
  with Session(engine) as db:
   body=v.body_diary.DiaryBody(date="2026-01-01",version=0,feeling="还好",note="same diary")
   saved=v.diary_write(body,"4",db)["data"]
   self.assertEqual(v.body_diary.list_diary({"id":4},db)["data"]["items"][0],saved)
   self.assertEqual(v.diary_listing("6",db)["data"]["items"],[])
   self.assertFalse(saved["aiUse"]);self.assertEqual(db.execute(v.select(v.objects)).all(),[])
  engine.dispose()
 def test_no_record_snapshot_does_not_invent_zero(self):
  from datetime import date
  engine=create_engine("sqlite://");v.metadata.create_all(engine)
  with Session(engine) as db,patch.object(v,"daily_summary",return_value={}):
   result=v.view_records(date(2026,1,1),"4",db)["data"]
   self.assertTrue(all(item["value"] is None for item in result["evidence"]))
  engine.dispose()
