import unittest
from app.services.sleep_sessions import episodes

def row(start,end,stage=3):return {'start_time':'2026-11-22 '+start,'end_time':'2026-11-22 '+end,'type':stage,'device_mac':'D1'}
class AllDaySleepTests(unittest.TestCase):
    def test_thresholds_daytime(self):
        self.assertEqual(episodes([row('12:00','12:20')]),[])
        self.assertEqual(episodes([row('12:00','14:00')])[0]['kind'],'nap_candidate')
        self.assertEqual(episodes([row('12:00','14:01')])[0]['kind'],'long_sleep')
    def test_duplicates_not_double_counted(self):
        value=episodes([row('12:00','14:01')]*2)[0]
        self.assertEqual(value['sleep_minutes'],121)
    def test_known_wake_is_not_sleep(self):
        value=episodes([row('12:00','13:10'),row('13:10','13:40',1),row('13:40','14:40')])[0]
        self.assertEqual(value['sleep_minutes'],130)
        self.assertEqual(value['awake_minutes'],30)
    def test_unknown_gap_not_filled(self):
        values=episodes([row('12:00','13:00'),row('14:01','15:01')])
        self.assertEqual(len(values),2)
        self.assertTrue(all(v['kind']=='nap_candidate' for v in values))
    def test_conflicting_stages_not_automatic(self):
        self.assertEqual(episodes([row('12:00','15:00',2),row('12:00','15:00',3)]),[])
    def test_cross_midnight_belongs_to_wake_day(self):
        value=episodes([{'start_time':'2026-11-21 22:00','end_time':'2026-11-22 06:00','type':3}])[0]
        self.assertEqual(value['record_date'],'2026-11-22')

    def test_overnight_fragments_merge_without_filling_unknown(self):
        values=episodes([row('00:11','02:01'),row('02:11','03:36'),row('04:11','05:46'),row('06:11','06:36'),row('06:51','07:21')])
        self.assertEqual(len(values),1)
        self.assertEqual(values[0]['kind'],'long_sleep')
        self.assertEqual(values[0]['sleep_minutes'],345)
        self.assertEqual(values[0]['unknown_minutes'],85)

    def test_short_sleep_threshold_does_not_depend_on_clock(self):
        value=episodes([row('00:11','02:01')])[0]
        self.assertEqual(value['kind'],'nap_candidate')

    def test_same_intervals_shifted_to_daytime_have_identical_recognition(self):
        from datetime import timedelta
        from app.services.sleep_sessions import moment
        night=[row('00:11','02:01'),row('02:11','03:36'),row('04:11','05:46')]
        daytime=[{**r,'start_time':moment(r['start_time'])+timedelta(hours=12),'end_time':moment(r['end_time'])+timedelta(hours=12)} for r in night]
        a,b=episodes(night)[0],episodes(daytime)[0]
        self.assertEqual(a['kind'],b['kind'])
        self.assertEqual(a['sleep_minutes'],b['sleep_minutes'])
        self.assertEqual(a['unknown_minutes'],b['unknown_minutes'])
if __name__=='__main__':unittest.main()
