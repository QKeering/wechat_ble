import json
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from sqlalchemy import text, select
import test_partner_identity as identity_tests
TOKEN=identity_tests.TOKEN
from app.services import partner_identity as identity
from app.services import partner_customer_access as cooperation
from app.services import partner_health_sync as sync


class TiansuiHealthTests(unittest.TestCase):
    call=identity_tests.PartnerIdentityTests.call
    sql=identity_tests.PartnerIdentityTests.sql
    business=identity_tests.PartnerIdentityTests.business
    tearDown=identity_tests.PartnerIdentityTests.tearDown
    def setUp(self):
        identity_tests.PartnerIdentityTests.setUp(self)
        with self.Session() as db:
            db.execute(text('create table health_raw(id integer primary key,user_id integer,device_mac text,record_time datetime,create_time datetime,update_time datetime,heart_rate integer,spo2 integer,hrv integer,temperature real,step_count integer,stress integer,sleep_state text,data_origin text,del_flag integer)'))
            for i in (1,2,3):
                db.execute(text("insert into health_raw values(:id,1,'B0:05:D2:00:01:95','2020-01-02 01:00:00','2020-01-03 01:00:00','2020-01-03 01:00:00',60,98,null,36.4,100,null,'LIGHT','device',0)"),{'id':i})
            db.execute(text("insert into health_raw values(9,2,'B0:05:D2:00:01:95','2020-01-02 01:00:00','2020-01-03 01:00:00','2020-01-03 01:00:00',999,98,40,36.4,100,40,'LIGHT','device',0)"))
            db.execute(text('create table health_daily_summary(id integer primary key,user_id integer,record_date date,create_time datetime,update_time datetime,total_steps integer,hrv_avg real)'))
            db.execute(text("insert into health_daily_summary values(1,1,'2020-01-02','2020-01-03 01:00:00','2020-01-03 01:00:00',100,44)"))
            db.execute(text('create table sleep_record(id integer primary key,user_id integer,start_time datetime,end_time datetime,date_ref date,create_time datetime,update_time datetime,type text,sleep_time integer)'))
            db.execute(text("insert into sleep_record values(1,1,'2020-01-02 01:00:00','2020-01-02 01:05:00','2020-01-02','2020-01-03 01:00:00','2020-01-03 01:00:00','AWAKE',5)"))
            db.commit()
        self.external = self.configure()

    def configure(self, scopes=None, fields=None, periods=None, basis_type='cooperation_contract', basis_ref='synthetic-contract-reference'):
        with self.Session() as db:
            return cooperation.provision(db,owner=1,scopes=scopes or ['identity:verify','health:samples','health:daily','health:sleep'],
                purpose='synthetic-customer-support',basis_type=basis_type,basis_ref=basis_ref,
                effective_at=datetime.utcnow()-timedelta(days=1),expires_at=datetime.utcnow()+timedelta(days=30),
                fields=fields if fields is not None else {'samples':['heart_rate','hrv','temperature','step_count'],'daily':['total_steps','hrv_avg'], 'sleep':['type','start_time','end_time','sleep_time']},
                device_periods=periods if periods is not None else [{'mac':'B0:05:D2:00:01:95','serial':'SYNTHETIC0001','valid_from':'2020-01-01T00:00:00+08:00','valid_to':'2020-01-04T00:00:00+08:00','evidence_ref':'synthetic-binding-log'}])

    def health(self, dataset='samples', **extra):
        user=extra.pop('external_id',self.external)
        params={'dataset':dataset,'start_time':'2020-01-01T00:00:00+08:00','end_time':'2020-01-05T00:00:00+08:00',**extra}
        return self.client.get('/openapi/v1/tiansui/users/'+user+'/ring-data',params=params,headers={'Authorization':'Bearer '+TOKEN})

    def test_admission_stable_id_no_fake_consent(self):
        with self.Session() as db:
            legacy=db.execute(select(identity.grants.c.external_id).where(identity.grants.c.owner==1)).scalar_one()
        self.assertEqual(self.external,legacy)
        self.sql('delete from partner_identity_grant')
        body=self.business('matched')
        self.assertEqual(body['user_id'],self.external)
        self.assertEqual(body['access_basis'],'record_consistency_identity_link')
        self.assertIn('health:samples',body['health_scopes'])

    def test_history_pages_preserve_same_day_samples_and_replay(self):
        response=self.health(limit='2')
        self.assertEqual(response.status_code,200,response.text)
        first=response.json();self.assertEqual(len(first['items']),2);self.assertTrue(first['has_more'])
        next_page=self.health(limit='2',cursor=first['next_cursor']).json()
        self.assertEqual([r['record_id'] for r in next_page['items']],['health_raw:3'])
        repeated=self.health(limit='2',cursor=first['next_cursor']).json()
        self.assertEqual(repeated['items'],next_page['items'])
        self.assertNotIn('999',str(first['items'])+str(next_page['items']))

    def test_incremental_late_upload_and_correction(self):
        old=self.health().json()['items'][0]
        self.sql("update health_raw set heart_rate=72,update_time='2020-01-04 02:00:00' where id=1")
        self.sql("insert into health_raw values(4,1,'B0:05:D2:00:01:95','2020-01-01 01:00:00','2020-01-04 02:00:00','2020-01-04 02:00:00',55,97,null,36.5,5,null,null,'device',0)")
        data=self.health(updated_since='2020-01-04T00:00:00+08:00').json()
        self.assertEqual({r['record_id'] for r in data['items']},{'health_raw:1','health_raw:4'})
        changed=next(r for r in data['items'] if r['record_id']=='health_raw:1')
        self.assertNotEqual(changed['revision'],old['revision'])
        self.assertEqual(changed['values']['heart_rate']['value'],72)

    def test_revocation_and_scope_isolation(self):
        self.configure(scopes=['identity:verify'],fields={})
        self.assertEqual(self.health().status_code,403)
        self.configure()
        self.sql("update partner_customer_access set revoked_at='2020-01-01'")
        self.assertEqual(self.health().status_code,403)
        self.business('matched')

    def test_unknown_external_and_internal_id_denied(self):
        self.assertEqual(self.health(external_id='1').status_code,400)
        self.assertEqual(self.health(external_id='ts_'+'f'*32).status_code,403)
        self.assertEqual(self.health(user_id='2').status_code,400)

    def test_missing_and_derived_layers(self):
        sample=self.health().json()['items'][0]
        self.assertIsNone(sample['values']['hrv']['value'])
        self.assertEqual(sample['values']['hrv']['quality'],'missing')
        self.assertIsNone(sample['algorithm_version'])
        daily=self.health('daily').json()['items'][0]
        self.assertEqual(daily['values']['hrv_avg']['kind'],'derived_summary')
        self.assertIsNone(daily['device'])
        sleep=self.health('sleep').json()['items'][0]
        self.assertEqual(sleep['values']['type']['value'],'AWAKE')
        self.assertEqual(sleep['values']['sleep_time']['value'],5)

    def test_sample_capture_time_ownership_and_manual_exclusion(self):
        self.configure(periods=[{'mac':'B0:05:D2:00:01:95','valid_from':'2020-01-03T00:00:00+08:00','valid_to':'2020-01-04T00:00:00+08:00','evidence_ref':'synthetic-new-binding'}])
        body=self.health().json();self.assertEqual(body['items'],[]);self.assertEqual(body['excluded_records'],3)
        self.configure()
        self.sql("update health_raw set data_origin='manual'")
        self.assertEqual(self.health().json()['items'],[])

    def test_soft_delete_and_cursor_binding_expiry(self):
        first=self.health(limit='1').json();cursor=first['next_cursor']
        self.assertEqual(self.health(limit='2',cursor=cursor).status_code,400)
        self.assertEqual(self.health(limit='1',cursor=cursor+'x').status_code,400)
        self.configure()
        self.assertEqual(self.health(limit='1',cursor=cursor).status_code,400)
        self.sql('update health_raw set del_flag=1 where id=1')
        row=self.health().json()['items'][0];self.assertTrue(row['deleted']);self.assertEqual(row['values'],{})
        first=self.health(limit='1').json()
        raw=first['next_cursor'].split('.')[0]
        import base64
        payload=json.loads(base64.urlsafe_b64decode(raw+'='*(-len(raw)%4)))
        payload['expires']=0
        self.assertEqual(self.health(limit='1',cursor=sync.sign(payload)).status_code,410)

    def test_bounds_empty_not_integrated_and_audit(self):
        self.assertEqual(self.health(limit='999').status_code,400)
        self.assertEqual(self.health(start_time='2020-01-01').status_code,400)
        self.assertEqual(self.health('daily',start_time='2020-01-01T01:00:00+08:00').status_code,400)
        self.assertEqual(self.health(start_time='2010-01-01T00:00:00+08:00').status_code,400)
        self.sql('delete from health_raw')
        result=self.health().json();self.assertEqual(result['status'],'ok');self.assertEqual(result['items'],[])
        self.sql('drop table sleep_record')
        self.assertEqual(self.health('sleep').json()['status'],'not_integrated')
        with self.Session() as db:
            audit=db.execute(select(cooperation.read_audits)).mappings().all()
            self.assertTrue(audit)
            self.assertNotIn('13800000001',str(audit))
        with patch.object(sync,'page',side_effect=RuntimeError('private payload')):
            response=self.health()
        self.assertEqual(response.status_code,503)
        self.assertNotIn('private',response.text)

    def test_raw_frames_and_real_source_ppg_are_separate(self):
        self.configure(scopes=['identity:verify','health:raw','health:ppg'],
            fields={'raw_frames':['raw_hex','parse_status'],'ppg':['infrared_samples','source_hz']})
        self.sql('create table ring_history_raw_frame(id integer primary key,user_id integer,device_mac text,record_time_start datetime,record_time_end datetime,create_time datetime,update_time datetime,raw_hex text,parse_status text)')
        self.sql("insert into ring_history_raw_frame values(1,1,'B0:05:D2:00:01:95','2020-01-02 01:00:00','2020-01-02 02:00:00','2020-01-03 01:00:00','2020-01-03 01:00:00','01020304','parsed')")
        data=self.health('raw_frames').json()
        self.assertEqual(data['items'][0]['values']['raw_hex']['value'],'01020304')
        self.assertNotIn('rr_intervals',data['items'][0]['values'])
        self.sql('create table h5_ppg_source_capture(capture_id text primary key,user_id integer,source_hz integer,source_json text,created_at datetime)')
        with self.Session() as db:
            for key,kind in [('real-capture','real'),('demo-capture','synthetic'),('unknown-capture',None)]:
                payload={'data_kind':kind,'captured_at':'2020-01-02T01:00:00+08:00','device_mac':'B0:05:D2:00:01:95','infrared_samples':[1,2,3], 'private_profile':'must-not-export'}
                db.execute(text("insert into h5_ppg_source_capture values(:key,1,100,:payload,'2020-01-03 01:00:00')"),{'key':key,'payload':json.dumps(payload)})
            db.commit()
        response=self.health('ppg')
        self.assertEqual(response.status_code,200,response.text)
        data=response.json();self.assertEqual(len(data['items']),1);self.assertEqual(data['excluded_records'],2)
        self.assertEqual(data['items'][0]['values']['infrared_samples']['value'],[1,2,3])
        self.assertEqual(data['items'][0]['updated_at'],'2020-01-03T01:00:00+00:00')
        self.assertNotIn('private_profile',response.text)

    def test_cursor_does_not_survive_access_or_field_change(self):
        cursor=self.health(limit='1').json()['next_cursor']
        self.configure(fields={'samples':['heart_rate']},scopes=['identity:verify','health:samples'])
        self.assertEqual(self.health(limit='1',cursor=cursor).status_code,400)
        values=self.health().json()['items'][0]['values']
        self.assertEqual(list(values),['heart_rate'])

    def test_admin_configuration_requires_documented_basis_and_fields(self):
        with self.Session() as db:
            kwargs=dict(owner=1,scopes=['identity:verify','health:samples'],purpose='synthetic',basis_type='cooperation_contract',basis_ref='',
                effective_at=datetime.utcnow()-timedelta(days=1),expires_at=datetime.utcnow()+timedelta(days=1),fields={'samples':['heart_rate']},device_periods=[])
            with self.assertRaises(ValueError):
                cooperation.provision(db,**kwargs)
            kwargs['basis_ref']='synthetic-ref';kwargs['fields']={'samples':['blood_sugar']}
            with self.assertRaises(ValueError):
                cooperation.provision(db,**kwargs)

    def test_no_mutable_update_timestamp_is_explicit(self):
        self.sql('drop table sleep_record')
        self.sql('create table sleep_record(id integer primary key,user_id integer,start_time datetime,create_time datetime,type text,sleep_time integer)')
        data=self.health('sleep').json()
        self.assertEqual(data['incremental_mode'],'inserts_only_reconcile_history_for_corrections')
        self.assertEqual(data['deletion_support'],'hard_deletions_not_exposed_reconcile_source_inventory')

    def test_existing_health_basis_checked_again_after_withdrawal(self):
        self.sql('create table openapi_partner_user_authorization(partner_id text,internal_user_id integer,consent_revision text,status text,effective_at datetime,expires_at datetime,scopes_json text,purpose text)')
        self.sql('''insert into openapi_partner_user_authorization values('tiansui',1,'real-fixture-revision','active','2020-01-01','2099-01-01','["collected_data:read"]','synthetic-customer-support')''')
        self.configure(scopes=['identity:verify','health:samples'],fields={'samples':['heart_rate']},
            basis_type='existing_user_authorization',basis_ref='real-fixture-revision')
        self.assertEqual(self.health().status_code,200)
        self.sql("update openapi_partner_user_authorization set status='revoked'")
        self.assertEqual(self.health().status_code,403)
        self.business('matched')

    def test_current_device_owner_does_not_reassign_historical_samples(self):
        self.sql('update device set user_id=2 where id=1')
        # The approved old customer's record ownership + documented capture period still owns old samples.
        data=self.health().json()
        self.assertEqual({r['record_id'] for r in data['items']},{'health_raw:1','health_raw:2','health_raw:3'})
        self.assertNotIn('999',str(data['items']))

    def test_placeholders_are_not_real_values_and_zero_steps_remain(self):
        self.sql('update health_raw set heart_rate=0,step_count=0 where id=1')
        row=self.health().json()['items'][0]
        self.assertIsNone(row['values']['heart_rate']['value'])
        self.assertEqual(row['values']['heart_rate']['raw_value'],0)
        self.assertEqual(row['values']['step_count']['value'],0)
        self.sql("update sleep_record set type='NAP'")
        data=self.health('sleep').json()
        self.assertEqual(data['items'],[])
        self.assertEqual(data['exclusion_reasons'],{'legacy_nap_origin_ambiguous':1})

    def test_health_authentication_and_audit_failure_no_disclosure(self):
        response=self.client.get('/openapi/v1/tiansui/users/'+self.external+'/ring-data',params={'dataset':'samples'},
            headers={'Authorization':'Bearer invalid-ordinary-user-token'})
        self.assertEqual(response.status_code,401)
        with patch.object(cooperation.read_audits,'insert',side_effect=RuntimeError('synthetic audit failure')):
            response=self.health()
        self.assertEqual(response.status_code,503)
        self.assertNotIn('items',response.json())

    def test_match_opens_all_datasets_without_customer_configuration(self):
        self.sql('delete from partner_customer_access')
        matched=self.business('matched')
        self.external=matched['user_id']
        for dataset in sync.DATASETS:
            response=self.health(dataset)
            self.assertEqual(response.status_code,200,response.text)
        items=self.health().json()['items']
        self.assertEqual(len(items),3)
        self.assertNotIn('health_raw:9',[item['record_id'] for item in items])
        self.assertEqual(items[0]['device']['attribution'],'persisted_record_owner_not_historical_binding')
        self.sql('update app_user set status=1 where id=1')
        self.assertEqual(self.health().status_code,403)

    def test_match_supersedes_old_scope_and_expiry_configuration(self):
        self.configure(scopes=['identity:verify'],fields={})
        self.business('matched')
        self.sql("update partner_customer_access set revoked_at='2020-01-01'")
        self.assertEqual(self.health().status_code,200)

    def test_sleep_without_sync_clock_exports_records_without_invented_clock(self):
        self.sql('alter table sleep_record drop column create_time')
        self.sql('alter table sleep_record drop column update_time')
        self.sql("insert into sleep_record values(2,1,'2020-01-03 01:00:00','2020-01-03 01:05:00','2020-01-03','LIGHT',5)")
        first=self.health('sleep',limit='1').json()
        self.assertEqual(first['status'],'ok')
        self.assertTrue(first['has_more'])
        self.assertIsNone(first['sync_watermark'])
        self.assertIsNone(first['items'][0]['updated_at'])
        self.assertIsNone(first['items'][0]['uploaded_at'])
        self.assertEqual(first['incremental_mode'],'unavailable_full_record_time_rescan_required')
        second=self.health('sleep',limit='1',cursor=first['next_cursor']).json()
        self.assertEqual(second['items'][0]['record_id'],'sleep_record:2')
        self.assertEqual(self.health('sleep',updated_since='2020-01-01T00:00:00+08:00').status_code,400)

    def test_zero_mysql_sync_clock_uses_real_create_time(self):
        self.sql("update health_raw set update_time='0000-00-00 00:00:00'")
        response=self.health(limit='2')
        self.assertEqual(response.status_code,200,response.text)
        first=response.json()
        self.assertEqual(len(first['items']),2)
        second=self.health(limit='2',cursor=first['next_cursor']).json()
        self.assertEqual(len(second['items']),1)
        self.assertTrue(first['items'][0]['updated_at'].startswith('2020-01-03'))

    def test_mysql_driver_values_are_json_safe(self):
        from decimal import Decimal
        from datetime import date, timedelta
        value=sync.scalar({'decimal':Decimal('36.40'),'nan':Decimal('NaN'),
            'day':date(2020,1,2),'bit':b'\x00','nested':[Decimal('98.2')], 'time':timedelta(hours=3)})
        self.assertEqual(value['decimal'],36.4)
        self.assertIsNone(value['nan'])
        self.assertEqual(value['day'],'2020-01-02')
        self.assertEqual(value['bit'],'00')
        json.dumps(value,allow_nan=False)

    def test_logs_do_not_include_sql_or_exception_payload(self):
        from app.api.partner_identity import log_sync_failure
        from sqlalchemy.exc import OperationalError
        original=Exception(1054,'sensitive SQL and customer payload')
        with self.assertLogs('qkeer.partner_identity',level='ERROR') as captured:
            log_sync_failure('hd_synthetic','samples','source_page',OperationalError('secret SQL',{'private':'value'},original))
        output=' '.join(captured.output)
        self.assertIn('db_errno=1054',output)
        self.assertNotIn('sensitive',output)
        self.assertNotIn('secret SQL',output)
        self.assertNotIn('private',output)

    def test_pre_link_successful_verification_preserves_cached_external_id(self):
        matched=self.business('matched')
        self.assertEqual(matched['user_id'],self.external)
        self.sql('delete from partner_identity_link')
        self.configure(scopes=['identity:verify'],fields={})
        self.assertEqual(self.health().status_code,200)
        self.sql("update partner_identity_consistency_record set result='not_found'")
        self.assertEqual(self.health().status_code,403)
