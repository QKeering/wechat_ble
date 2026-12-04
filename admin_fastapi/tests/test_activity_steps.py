import unittest
from app.services.activity_steps import activity_steps, RW_HOURLY


def row(hour, steps, source=RW_HOURLY, device="D9", id=1):
    return dict(id=id, device_mac=device, record_time=f"2026-09-07 {hour:02}:00:00",
                step_count=steps, step_count_source=source)


class ActivityStepsTests(unittest.TestCase):
    def test_rw_sum_and_calorie_units(self):
        result = activity_steps([row(h, v) for h, v in [(0, 19), (6, 274), (7, 1012), (8, 661), (9, 25)]])
        self.assertEqual(result["total"], 1991)
        self.assertEqual(result["calories"][-1]["value"], 79.64)
        self.assertTrue(result["has_rw"])

    def test_duplicate_hour_not_added_twice(self):
        self.assertEqual(activity_steps([row(7, 1000), row(7, 1012, id=2)])["total"], 1012)

    def test_l19_latest_cumulative_not_sum(self):
        result = activity_steps([row(6, 274, None), row(7, 1012, None), row(8, 1991, None)])
        self.assertEqual(result["total"], 1991)
        self.assertFalse(result["has_rw"])

    def test_cumulative_reset_uses_latest_even_when_uploaded_out_of_order(self):
        result = activity_steps([row(15, 492, None), row(12, 6616, None), row(14, 0, None)])
        self.assertEqual(result["total"], 492)
        self.assertEqual(result["calories"][-1]["value"], 19.68)

    def test_reset_zero_and_same_time_id_tiebreak(self):
        self.assertEqual(activity_steps([row(12, 6616, None), row(14, 0, None)])["total"], 0)
        self.assertEqual(activity_steps([row(14, 30, None, id=2), row(14, 90, None, id=1)])["total"], 30)

    def test_unmarked_same_device_not_double_counted(self):
        self.assertEqual(activity_steps([row(7, 1012), row(8, 661), row(9, 1991, None)])["total"], 1673)

    def test_empty(self):
        self.assertEqual(activity_steps([])["calories"], [])


if __name__ == "__main__":
    unittest.main()
