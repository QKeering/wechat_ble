import unittest
from unittest.mock import patch
from starlette.requests import Request
from app.api import app
class MotionTimelineTests(unittest.TestCase):
 def test_real_time_series_separate_from_distribution(self):
  rows=[{'recordTime':'2026-11-23 08:00:00','value':0},{'recordTime':'2026-11-23 09:00:00','value':3}]
  counts={'inactive':95,'low':3,'moderate':1,'high':1}
  request=Request({'type':'http','query_string':b'date=2026-11-23'})
  with patch('app.services.activity_signal.native_activity_points',return_value=[]),patch.object(app,'raw_series',return_value=rows) as query,patch.object(app,'motion_intensity_counts',return_value=counts):
   result=app.motion_intensity(request,{'id':6},object())['data']
  self.assertEqual(result['motionChart'],[])
  self.assertEqual(result['motionRatioChart'],[])
  self.assertEqual(result['motionChartType'],'time_series')
  query.assert_not_called()
if __name__=='__main__':unittest.main()

