import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from app.services import ai_xiaoqing_v3 as a

class V3ExplanationTests(unittest.TestCase):
 def test_evidence_keeps_zero_missing_and_statistic_separate(self):
  records=[{'type':'sleep','recordId':'2026-01-01:sleep','date':'2026-01-01','values':{'sleepTotalTime':None,'sleepAwakeCount':0}},
           {'type':'vital','recordId':'2026-01-01:vital','date':'2026-01-01','values':{'heartRateAvg':64}}]
  result=a.evidence_from_records(records,3)
  self.assertIsNone(result[0]['value']);self.assertEqual(result[0]['dataQuality'],'missing')
  self.assertEqual(result[1]['value'],0);self.assertEqual(result[1]['dataQuality'],'not_provided')
  self.assertEqual(result[2]['statistic'],'当日均值')
  for row in result:
   self.assertIsNone(row['validSamples']);self.assertIsNone(row['personalComparison']);self.assertEqual(row['scopeVersion'],3)
  self.assertEqual(a.evidence_from_records([{'type':'report','values':{'result':'fake lab value'}}],1),[])
 def test_provider_payload_and_no_legacy_chat_call(self):
  settings=SimpleNamespace(dashscope_api_key='test-only',dashscope_chat_model='test-model',dashscope_compatible_url='https://example.invalid/v1')
  context={'authorizedRecords':[],'conversation':[],'userPreference':''}
  with patch.object(a,'settings',settings),patch.object(a.ai_growth,'_post_json',return_value={'choices':[{'message':{'content':'  本次没有选取健康资料。  '}}]}) as send,patch.object(a.ai_growth,'chat') as legacy:
   result=a.chat('你好',context)
  legacy.assert_not_called();payload=send.call_args.args[2]
  self.assertEqual(json.loads(payload['messages'][1]['content']),{'question':'你好','authorizedContext':context})
  self.assertEqual(result['text'],'本次没有选取健康资料。');self.assertEqual(result['promptVersion'],a.PROMPT_VERSION)
 def test_missing_configuration_or_invalid_output_never_fabricates_answer(self):
  with patch.object(a,'settings',SimpleNamespace(dashscope_api_key='',dashscope_chat_model='test')),patch.object(a.ai_growth,'_post_json') as send:
   with self.assertRaises(a.ai_growth.GrowthAIError):a.chat('hi',{})
   send.assert_not_called()
  settings=SimpleNamespace(dashscope_api_key='test',dashscope_chat_model='test',dashscope_compatible_url='https://example.invalid')
  for value in ['',None,[], 'x'*8001]:
   with patch.object(a,'settings',settings),patch.object(a.ai_growth,'_post_json',return_value={'choices':[{'message':{'content':value}}]}):
    with self.assertRaises(a.ai_growth.GrowthAIError):a.chat('hi',{})
