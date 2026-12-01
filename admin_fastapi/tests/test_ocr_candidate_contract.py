import unittest
from pydantic import ValidationError
from app.services.partner_report_ocr import Result
from app.services.ocr_candidate_contract import validate_result
from app.services import ocr_diagnostics as diag

class ContractTests(unittest.TestCase):
 def raw(self): return {'engine_version':'synthetic','template_version':'1','institution':None,'report_date':None,'items':[{'original_name':'synthetic','value_text':5.2,'numeric_value':'5.2','source_text':'synthetic 5.2','source_page':'1','needs_review':None,'confidence':'unknown','standard_code':'untrusted'}],'imaging_text':None}
 def test_controlled_types_and_no_mutation(self):
  raw=self.raw();r=validate_result(raw,Result)
  self.assertEqual(r.items[0].value_text,'5.2');self.assertEqual(r.items[0].numeric_value,5.2)
  self.assertEqual(r.items[0].source_page,1);self.assertTrue(r.items[0].needs_review)
  self.assertIsNone(r.items[0].confidence);self.assertIsNone(r.items[0].standard_code)
  self.assertIsNone(raw['items'][0]['needs_review'])
 def test_empty_page(self):
  raw=self.raw();raw['items']=None
  self.assertEqual(validate_result(raw,Result).items,[])
 def test_imaging_page(self):
  raw=self.raw();raw['items']=[];raw['imaging_text']=[{'source_page':'1','source_text':'synthetic imaging','findings':'synthetic','conclusion':None}]
  self.assertEqual(validate_result(raw,Result).imaging_text[0].source_page,1)
 def test_missing_required_and_invalid_types_fail(self):
  for field,value in [('source_text',None),('source_page',None),('source_page',0),('source_page','1.5'),('numeric_value','<5'),('original_name',None),('value_text',None)]:
   raw=self.raw();raw['items'][0][field]=value
   with self.subTest(field=field,value=value),self.assertRaises(ValidationError):validate_result(raw,Result)
  raw=self.raw();del raw['items'][0]['value_text']
  with self.assertRaises(ValidationError):validate_result(raw,Result)
 def test_extra_field_logs_are_redacted_and_not_dropped(self):
  raw=self.raw();raw['items'][0]['SECRET_PATIENT_NAME']='SECRET_REPORT_CONTENT'
  with self.assertLogs('qkeer.report_ocr',level='WARNING') as logs,diag.request_trace('synthetic-contract-001'):
   with self.assertRaises(ValidationError):validate_result(raw,Result)
  text=' '.join(logs.output)
  self.assertIn('items.0.<extra>',text);self.assertIn('extra_forbidden',text)
  self.assertNotIn('SECRET_PATIENT_NAME',text);self.assertNotIn('SECRET_REPORT_CONTENT',text)
