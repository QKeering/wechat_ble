import unittest
from unittest.mock import patch
from app.services import family
class SummaryScopeTests(unittest.TestCase):
 def test_public_device_metadata_is_masked_without_mutating_binding(self):
  member=self.member(sleep=True)|{"id":7,"lastSyncTime":"2026-11-05","deviceName":"QA ring","serviceId":"private-service","deviceBattery":5,"online":True}
  public=family.public_member(member)
  self.assertEqual(public["id"],7)
  for key in ("deviceMac","battery","lastSyncTime","deviceName","serviceId","deviceBattery","online"):self.assertNotIn(key,public)
  self.assertEqual(member["deviceMac"],"private-device")
  granted=member|{"permissions":member["permissions"]|{"deviceStatus":True}}
  self.assertEqual(family.public_member(granted)["battery"],5)
  self.assertNotIn("battery",family.public_member(granted|{"status":"paused"}))
 def test_dashboard_member_object_obeys_same_scope_as_device_section(self):
  from types import SimpleNamespace
  db=SimpleNamespace(execute=lambda *args,**kwargs:SimpleNamespace(first=lambda:None))
  member=self.member(sleep=True)|{"dataUserId":123}
  dashboard=family.member_dashboard(db,member,lambda *args:{"sleep":{"score":80}})
  self.assertEqual(dashboard["device"],{})
  self.assertNotIn("deviceMac",dashboard["member"])
  self.assertEqual(member["deviceMac"],"private-device")
 def member(self,**scope):return {"status":"active","permissions":{key:False for key in family.DEFAULT_PERMISSIONS}|scope,"deviceMac":"private-device","battery":5,"name":"QA"}
 def card(self,member):
  with patch.object(family,"_today_summary_for_member",return_value={"heartRateAvg":120,"spo2Avg":90,"sleepScore":40,"totalSteps":0}):return family._member_card_payload(None,member,"unsynced")
 def test_none_or_sleep_only_does_not_reveal_other_projects(self):
  none=self.card(self.member());self.assertTrue(all(v is None for v in none["metrics"].values()));self.assertEqual(none["carePriority"],0)
  sleep=self.card(self.member(sleep=True));self.assertEqual(sleep["metrics"]["sleepScore"],40);self.assertIsNone(sleep["metrics"]["heartRate"]);self.assertIsNone(sleep["metrics"]["battery"]);self.assertNotIn("血氧",str(sleep["careReasons"]))
 def test_granted_zero_steps_and_aggregate_scope(self):
  self.assertEqual(self.card(self.member(motion=True))["metrics"]["steps"],0)
  self.assertEqual(family._attention_level(self.member()),"unknown")
  summary={"healthScore":90,"heartRateAvg":70,"sleepScore":80,"totalSteps":10}
  filtered=family.filter_summary_by_permissions(summary,self.member(sleep=True));self.assertNotIn("healthScore",filtered);self.assertNotIn("heartRateAvg",filtered);self.assertEqual(filtered["sleepScore"],80)
  payload=family.filter_health_payload_by_permissions({"habitScore":90,"sleep":{"score":80},"activity":{"steps":10}},self.member(sleep=True));self.assertNotIn("habitScore",payload);self.assertNotIn("activity",payload)
