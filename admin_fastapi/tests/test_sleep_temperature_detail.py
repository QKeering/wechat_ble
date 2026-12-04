import unittest
from unittest.mock import patch
from datetime import datetime
from app.api import app as api


class SleepTemperatureDetailTests(unittest.TestCase):
    def test_source_enums_are_not_localized(self):
        source = {'metricSource': 'sleep-window-raw', 'displayMode': 'real', 'hrvSource': 'bpm_proxy'}
        self.assertEqual(api.localize_payload_levels(source), source)
    def test_route_uses_authenticated_user_and_sleep_window(self):
        db = object()
        with patch.object(api, 'date_from_request', return_value='2026-10-20'), \
             patch.object(api, 'sleep_metric_detail_response', return_value={'metricSource': 'sleep-window-raw', 'avgValue': '35.7'}) as detail, \
             patch.object(api, 'localized_success', side_effect=lambda value: value):
            result = api.sleep_temperature_detail(object(), {'id': 123}, db)
        detail.assert_called_once_with(db, 123, '2026-10-20', 'temperature')
        self.assertEqual(result['avgValue'], '35.7')

    def test_temperature_has_no_all_day_summary_fallback(self):
        start, end = datetime(2026, 10, 19, 23), datetime(2026, 10, 20, 7)
        with patch.object(api, 'daily_summary', return_value={'temperatureAvg': 36.5}), \
             patch.object(api, 'sleep_metric_window', return_value=(start, end)), \
             patch.object(api, 'raw_series_between', return_value=[]), \
             patch.object(api, 'raw_points_from_series', return_value=[]), \
             patch.object(api, 'localize_payload_levels', side_effect=lambda value: value):
            result = api.sleep_metric_detail_response(object(), 123, '2026-10-20', 'temperature')
        self.assertEqual(result['metricSource'], 'none')
        self.assertEqual(result['avgValue'], '0')
        self.assertEqual(result['chartData'], [])


if __name__ == '__main__':
    unittest.main()
