import unittest
from test_tiansui_health_sync import TiansuiHealthTests
class ScopeTests(unittest.TestCase):
 setUp=TiansuiHealthTests.setUp
 tearDown=TiansuiHealthTests.tearDown
 health=TiansuiHealthTests.health
 configure=TiansuiHealthTests.configure
 call=TiansuiHealthTests.call
 sql=TiansuiHealthTests.sql
 business=TiansuiHealthTests.business
 def test_samples_cannot_export_old_wide_grant(self):
  response=self.health()
  self.assertEqual(response.status_code,200,response.text)
  for item in response.json()['items']:
   self.assertLessEqual(set(item['values']),{'heart_rate','temperature','spo2','hrv'})
   self.assertNotIn('step_count',item['values'])
 def test_daily_only_steps_and_sleep(self):
  response=self.health('daily')
  self.assertEqual(response.status_code,200,response.text)
  for item in response.json()['items']:
   self.assertEqual(set(item['values']),{'total_steps'})
 def test_five_daily_fields_values_units_missing_and_zero(self):
  for name in ('total_distance','total_calorie','active_time','stress_avg','health_score'):
   self.sql('alter table health_daily_summary add column '+name+' real')
  self.sql('update health_daily_summary set total_distance=1.25,total_calorie=50,active_time=0,stress_avg=null,health_score=72')
  self.configure(scopes=['identity:verify','health:daily'],fields={'daily':['total_distance','total_calorie','active_time','stress_avg','health_score']})
  response=self.health('daily');self.assertEqual(response.status_code,200,response.text)
  values=response.json()['items'][0]['values']
  self.assertEqual(values['total_distance']['value'],1.25)
  self.assertEqual(values['total_distance']['unit'],'km')
  self.assertEqual(values['total_calorie']['unit'],'kcal')
  self.assertEqual(values['active_time']['unit'],'minutes')
  self.assertEqual(values['active_time']['value'],0)
  self.assertIsNone(values['stress_avg']['value'])
  self.assertEqual(values['stress_avg']['quality'],'missing')
  self.assertEqual(values['health_score']['value'],72)
  self.assertIn('semantics',values['health_score'])
 def test_raw_ppg_and_sleep_segments_blocked(self):
  for dataset in ('raw_frames','ppg','sleep'):
   response=self.health(dataset)
   self.assertEqual(response.status_code,403,response.text)
   self.assertEqual(response.json()['status'],'dataset_not_allowed')
if __name__=='__main__':unittest.main()
