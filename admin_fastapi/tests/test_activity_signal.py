import unittest
from datetime import datetime,date
from unittest.mock import patch
from sqlalchemy import create_engine,text,Table,Column,Integer,DateTime,String,MetaData
from sqlalchemy.orm import Session
from starlette.requests import Request
from app.services.activity_signal import decode_activity_frame,native_activity_points,TZ
from scripts.repair_activity_signal import plan_repair,apply_repair

def frame(value=53):
    data=bytearray(8+21+8);data[2]=0x36
    data[12:16]=int(datetime(2026,11,23,17,45,39,tzinfo=TZ).timestamp()).to_bytes(4,'little')
    data[24]=value;data[25]=1;data[28]=4
    return data.hex()

class ActivitySignalTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://');self.db=Session(self.engine)
        self.db.execute(text('CREATE TABLE ring_history_raw_frame(user_id INTEGER,device_mac TEXT,record_time_start DATETIME,record_time_end DATETIME,raw_hex TEXT)'))
        self.db.execute(text('CREATE TABLE health_raw(id INTEGER PRIMARY KEY,user_id INTEGER,device_mac TEXT,record_time DATETIME,motion_intensity INTEGER)'))
        self.db.execute(text("INSERT INTO ring_history_raw_frame VALUES (6,'82:C5:8D:B2:69:6E','2026-11-23 17:45:39','2026-11-23 17:45:39',:raw)"),{'raw':frame()})
        self.db.execute(text("INSERT INTO health_raw VALUES (1,6,'82:C5:8D:B2:69:6E','2026-11-23 17:45:39',0)"));self.db.commit()
    def tearDown(self):self.db.close();self.engine.dispose()
    def test_byte_and_date_boundary(self):
        self.assertEqual(decode_activity_frame(frame(255)),[(datetime(2026,11,23,17,45,39),255)])
        self.assertEqual(decode_activity_frame(frame()[:-2]),[])
        self.assertEqual(decode_activity_frame(frame()+'0305e50e'),[(datetime(2026,11,23,17,45,39),53)])
        self.assertEqual(native_activity_points(self.db,7,'2026-11-23'),[])
        self.assertEqual(native_activity_points(self.db,6,'2026-11-24'),[])
    def test_ordinary_zero_excluded(self):
        ordinary=bytearray.fromhex(frame(0));ordinary[28]=0
        self.assertEqual(decode_activity_frame(ordinary[:29].hex()),[])
        self.assertEqual(decode_activity_frame(frame(0))[0][1],0)
    def test_receipt_scope_and_conflict(self):
        self.assertEqual(native_activity_points(self.db,6,'2026-11-23')[0]['value'],53)
        self.db.execute(text("INSERT INTO ring_history_raw_frame VALUES (6,'82:C5:8D:B2:69:6E','2026-11-23 17:45:39','2026-11-23 17:45:39',:raw)"),{'raw':frame(47)})
        self.assertEqual(native_activity_points(self.db,6,'2026-11-23'),[])
    def test_preview_apply_and_idempotence(self):
        plan=plan_repair(self.db,6,'2026-11-23','82:C5:8D:B2:69:6E')
        self.assertEqual(plan[0]['new'],53)
        self.assertEqual(self.db.execute(text('SELECT motion_intensity FROM health_raw')).scalar(),0)
        self.assertEqual(plan_repair(self.db,7,'2026-11-23','82:C5:8D:B2:69:6E'),[])
        apply_repair(self.db,6,'82:C5:8D:B2:69:6E',plan)
        self.assertEqual(self.db.execute(text('SELECT motion_intensity FROM health_raw')).scalar(),53)
        self.assertEqual(plan_repair(self.db,6,'2026-11-23','82:C5:8D:B2:69:6E'),[])
    def test_concurrent_change_rolls_back(self):
        plan=plan_repair(self.db,6,'2026-11-23','82:C5:8D:B2:69:6E')
        self.db.execute(text('UPDATE health_raw SET motion_intensity=9'));self.db.commit()
        with self.assertRaises(RuntimeError):apply_repair(self.db,6,'82:C5:8D:B2:69:6E',plan)
        self.assertEqual(self.db.execute(text('SELECT motion_intensity FROM health_raw')).scalar(),9)
    def test_route_preserves_raw_byte_without_false_grade(self):
        from app.api import app
        request=Request({'type':'http','query_string':b'date=2026-11-23'})
        with patch.object(app,'raw_series',side_effect=AssertionError('native expected')),patch.object(app,'motion_intensity_counts',side_effect=AssertionError('no grade thresholds')):
            result=app.motion_intensity(request,{'id':6},self.db)['data']
        self.assertEqual(result['motionChart'],[{'time':'17:45','value':53.0}])
        self.assertEqual(result['motionIntensityScale'],255)
        self.assertFalse(result['motionClassificationAvailable'])
        self.assertEqual(result['motionRatioChart'],[])
    def test_ingestion_preserves_byte(self):
        from app.api.app import java_sync_health_raw_values,RAW_SERIES_FIELD_RANGES
        table=Table('health_raw',MetaData(),Column('record_time',DateTime),Column('user_id',Integer),Column('device_mac',String),Column('motion_intensity',Integer))
        result=java_sync_health_raw_values(table,{'recordTime':'2026-11-23 17:45:39','motionIntensity':53},6,'82:C5:8D:B2:69:6E')
        self.assertEqual(result['motion_intensity'],53)
        self.assertEqual(RAW_SERIES_FIELD_RANGES['motion_intensity'],(0,255))

if __name__=='__main__':unittest.main()
