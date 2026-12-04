import json
import unittest
from datetime import date, timedelta, datetime, timezone
from unittest.mock import patch
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.api import xiaoqing_v3 as v


class WeekWindowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://')
        self.db = Session(self.engine)
        v.small_plans.initialize_small_plan_schema(self.db)

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_historical_window_filters_all_parts_and_owner(self):
        for key, owner, stamp in [('before','4','2026-10-15T15:59:59+00:00'), ('first','4','2026-10-15T16:00:00+00:00'), ('last','4','2026-10-22T15:59:59+00:00'), ('after','4','2026-10-22T16:00:00+00:00'), ('other','6','2026-10-20T00:00:00+00:00')]:
            self.db.execute(v.small_plans.events.insert().values(id=key, owner=owner, request='{}', result=json.dumps({'kind':'feedback','recordedAt':stamp,'execution':'done'})))
        self.db.commit()
        diary={'data':{'items':[{'date':'2026-10-15'},{'date':'2026-10-16'},{'date':'2026-10-22'},{'date':'2026-10-23'}]}}
        with patch.object(v,'daily_summary',return_value={'sleepTotalTime':360}) as summary, patch.object(v.body_diary,'list_diary',return_value=diary) as diaries:
            data=v.plan_review('4',self.db,date(2026,10,22))['data']
        self.assertEqual((data['windowStart'],data['windowEnd']),('2026-10-16','2026-10-22'))
        self.assertEqual(data['total'],2)
        self.assertEqual(data['sleep']['reportedNights'],7)
        self.assertEqual([c.args[2] for c in summary.call_args_list],[(date(2026,10,16)+timedelta(days=i)).isoformat() for i in range(7)])
        self.assertTrue(all(c.args[1]==4 for c in summary.call_args_list))
        self.assertEqual([r['date'] for r in data['diary']['items']],['2026-10-16','2026-10-22'])
        self.assertEqual(diaries.call_args.args[0],{'id':'4'})

    def test_default_current_window_and_invalid_end(self):
        today=datetime.now(timezone(timedelta(hours=8))).date()
        with patch.object(v,'daily_summary',return_value={}), patch.object(v.body_diary,'list_diary',return_value={'data':{'items':[]}}):
            data=v.plan_review('4',self.db)['data']
        self.assertEqual(data['windowEnd'],today.isoformat())
        for end in [today+timedelta(days=1), date.min]:
            with self.assertRaises(HTTPException) as error:
                v.plan_review('4',self.db,end)
            self.assertEqual(error.exception.status_code,422)

    def test_mini_adapter_forwards_authenticated_owner_and_window(self):
        end=date(2026,10,22)
        with patch.object(v,'plan_review',return_value={'data':{'windowEnd':end.isoformat()}}) as review:
            result=v.small_plans.weekly_review({'id':6},self.db,end)
        review.assert_called_once_with('6',self.db,end)
        self.assertEqual(result['data']['windowEnd'],'2026-10-22')
