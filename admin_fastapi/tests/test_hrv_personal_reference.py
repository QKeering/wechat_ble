import importlib.util
from pathlib import Path
import unittest
from datetime import date, timedelta

spec = importlib.util.spec_from_file_location('hrv_reference', Path(__file__).parents[1] / 'app/services/hrv_personal_reference.py')
hrv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hrv)
DAY = date(2026, 11, 6)


def night(offset, value=44, **changes):
    return {'date': (DAY - timedelta(days=offset)).isoformat(), 'valueMs': value,
            'deviceInstance': 'synthetic-ring-1', 'deviceModel': 'synthetic', 'metric': 'RMSSD',
            'algorithmVersion': 'test-v1', 'source': 'synthetic-qualified', 'aggregation': 'verified_nightly_summary',
            'validMinutes': 180, 'sleepMinutes': 360, 'qualityConfirmed': True, 'sourceVerified': True,
            'proxy': False, 'interpolated': False, 'duplicate': False, 'offWrist': False, 'motionArtifact': False,
            'version': 1, **changes}


class ReferenceTests(unittest.TestCase):
    def calculate(self, rows):
        return hrv.calculate(DAY.isoformat(), rows)

    def test_baseline_excludes_current_and_future(self):
        rows = [night(i) for i in range(1, 29)] + [night(0, 36), night(-1, 200), night(29, 200)]
        result = self.calculate(rows)
        self.assertEqual((result['status'], result['validNights'], result['referenceMs'], result['differencePercent']), ('ready', 28, 44, -18))
        self.assertEqual(result['trendValidNights'], 7)
        self.assertEqual((result['p25Ms'], result['p75Ms']), (44, 44))

    def test_14_nights_and_recent_gate(self):
        self.assertEqual(self.calculate([night(i) for i in range(14)])['status'], 'building')
        self.assertEqual(self.calculate([night(i) for i in range(15)])['status'], 'ready')
        self.assertEqual(self.calculate([night(0)] + [night(i) for i in range(8, 28)])['status'], 'building')

    def test_provenance_and_quality_are_not_assumed(self):
        for changes in [{'qualityConfirmed': None}, {'sourceVerified': False}, {'proxy': True},
                        {'validMinutes': 179}, {'sleepMinutes': 1441}, {'metric': 'unknown'},
                        {'valueMs': True}, {'valueMs': float('nan')}, {'validMinutes': 361},
                        {'deviceInstance': ''}, {'motionArtifact': None}]:
            self.assertFalse(hrv.valid_night(night(0, **changes)))
        self.assertEqual(self.calculate([night(0, qualityConfirmed=None)])['status'], 'quality_unconfirmed')

    def test_device_algorithm_and_metric_not_mixed(self):
        for key in ['deviceInstance', 'deviceModel', 'metric', 'algorithmVersion', 'source', 'aggregation']:
            rows = [night(i) for i in range(1, 29)] + [night(0, **{key: 'SDNN' if key == 'metric' else 'median_5min_windows' if key == 'aggregation' else 'other'})]
            self.assertEqual(self.calculate(rows)['validNights'], 0)

    def test_duplicate_dates_not_double_counted(self):
        result = self.calculate([night(i) for i in range(15)] + [night(1, 80)])
        self.assertEqual(result['validNights'], 13)

    def test_unknown_current_has_no_comparison(self):
        result = self.calculate([night(i) for i in range(1, 20)])
        self.assertEqual(result['status'], 'quality_unconfirmed')
        self.assertIsNone(result['differencePercent'])
        self.assertEqual(result['validNights'], 19)

    def test_window_quality_and_overlap(self):
        windows = [{'startEpochSeconds': i * 300, 'valueMs': 40, 'durationSeconds': 300,
                    'validIntervalRatio': .9, 'correctedIntervalRatio': .05, 'qualityConfirmed': True, 'inMainSleep': True,
                    'interpolated': False, 'offWrist': False, 'motionArtifact': False} for i in range(36)]
        windows += [{**windows[0]}, {**windows[0], 'startEpochSeconds': 10},
                    {**windows[0], 'startEpochSeconds': 20000, 'correctedIntervalRatio': .06}]
        result = hrv.from_windows(night(0), windows)
        self.assertEqual((result['valueMs'], result['validMinutes']), (40, 180))
        self.assertTrue(hrv.valid_night(result))


if __name__ == '__main__':
    unittest.main()
