import hashlib
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.api.partner_identity import router
from app.core.config import settings
from app.db.session import get_db
from app.services import partner_identity as service

TOKEN = 'synthetic-partner-token-for-tests-only-123456'


class PartnerIdentityTests(unittest.TestCase):
    def setUp(self):
        self.config = {k: getattr(settings, k) for k in ('tiansui_identity_token_sha256', 'tiansui_identity_scope', 'partner_identity_hash_secret')}
        settings.tiansui_identity_token_sha256 = hashlib.sha256(TOKEN.encode()).hexdigest()
        settings.tiansui_identity_scope = service.PURPOSE
        settings.partner_identity_hash_secret = 'synthetic-proof-hash-key-for-tests-123456'
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        self.Session = sessionmaker(bind=self.engine)
        with self.Session() as db:
            db.execute(text('create table app_user(id integer primary key, phone text, status integer, del_flag integer)'))
            db.execute(text('create table device(id integer primary key, user_id integer, mac text, sn text, del_flag integer)'))
            db.execute(text("insert into app_user values(1,'13800000001',0,0),(2,'13800000002',0,0)"))
            db.execute(text("insert into device values(1,1,'B0:05:D2:00:01:95','SYNTHETIC0001',0),(2,2,'B0:05:D2:00:01:96','SYNTHETIC0002',0)"))
            db.commit()
            service.initialize_schema(db)
            for owner in (1, 2):
                service.record_identity_grant(db, owner, 'synthetic-consent', datetime.utcnow()+timedelta(days=1))
                from app.services.partner_customer_access import provision
                provision(db,owner=owner,scopes=['identity:verify'],purpose='synthetic-record-match',
                    basis_type='cooperation_contract',basis_ref='synthetic-cooperation-basis',
                    effective_at=datetime.utcnow()-timedelta(days=1),expires_at=datetime.utcnow()+timedelta(days=1),
                    fields={},device_periods=[])
        app = FastAPI()
        app.include_router(router)
        def session():
            with self.Session() as db:
                yield db
        app.dependency_overrides[get_db] = session
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.engine.dispose()
        for key, value in self.config.items():
            setattr(settings, key, value)

    def call(self, body=None, token=TOKEN):
        return self.client.post('/openapi/v1/tiansui/verify-user', json=body or {'phone': '13800000001', 'request_id': 'test-request-1'}, headers={'Authorization': 'Bearer '+token})

    def sql(self, statement):
        with self.Session() as db:
            db.execute(text(statement)); db.commit()

    def business(self, status, body=None):
        response = self.call(body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['status'], status)
        self.assertEqual(response.json()['authorized'], status == 'matched')
        if status != 'matched':
            self.assertNotIn('user_id', response.json())
        self.assertEqual(response.headers['cache-control'], 'no-store')
        return response.json()

    def test_phone_device_and_dual_same_stable_identity(self):
        first = self.business('matched')
        self.business('matched', {'phone': '13800000001', 'device_id': '', 'request_id': 'crm-current-shape'})
        self.business('matched', {'phone': '', 'device_id': 'id:1', 'request_id': 'crm-current-shape'})
        for device in ['B0:05:D2:00:01:95', 'b005d2000195', 'SYNTHETIC0001', 'sn:SYNTHETIC0001', 'id:1']:
            body = {'device_id': device, 'request_id': 'test-request-2'}
            self.assertEqual(self.business('matched', body)['user_id'], first['user_id'])
            body['phone'] = '+8613800000001'
            self.assertEqual(self.business('matched', body)['user_id'], first['user_id'])
        self.assertTrue(first['user_id'].startswith('ts_'))
        self.assertNotEqual(first['user_id'], '1')

    def test_conflict_and_not_found(self):
        self.business('conflict', {'phone': '13800000001', 'device_id': 'id:2', 'request_id': 'test-request-1'})
        self.business('not_found', {'phone': '13800000009', 'request_id': 'test-request-1'})
        self.business('not_found', {'device_id': 'sn:SYNTHETIC9999', 'request_id': 'test-request-1'})

    def test_ambiguous_phone_and_duplicate_device(self):
        self.sql("insert into app_user values(3,'13800000001',0,0)")
        self.business('ambiguous')
        self.sql("insert into device values(3,2,'B0:05:D2:00:01:95','SYNTHETIC0003',0)")
        self.business('ambiguous', {'device_id': 'B0:05:D2:00:01:95', 'request_id': 'test-request-1'})

    def test_multiple_active_bindings_and_old_binding(self):
        self.sql("insert into device values(3,1,'B0:05:D2:00:01:97','SYNTHETIC0003',0)")
        self.business('ambiguous', {'device_id': 'id:1', 'request_id': 'test-request-1'})
        self.sql('update device set del_flag=1 where id=1')
        self.business('not_found', {'device_id': 'id:1', 'request_id': 'test-request-1'})

    def test_unbound_inactive_and_deleted_user(self):
        self.sql('update device set user_id=null where id=1')
        self.business('not_found', {'device_id': 'id:1', 'request_id': 'test-request-1'})
        self.sql('update app_user set status=1 where id=1')
        self.business('not_found')
        self.sql('update app_user set status=0,del_flag=1 where id=1')
        self.business('not_found')

    def test_grant_revoked_expired_or_missing(self):
        for mutation in ["update partner_customer_access set revoked_at='2026-01-01'", "update partner_customer_access set revoked_at=null,expires_at='2020-01-01'", 'delete from partner_customer_access']:
            self.sql(mutation)
            self.business('matched')

    def test_no_phone_proof_required_and_phone_change(self):
        self.sql('delete from partner_identity_phone_proof')
        self.business('matched')
        # Device-only identity consent remains separate from phone verification.
        self.business('matched', {'device_id': 'id:1', 'request_id': 'test-request-1'})
        self.sql("update app_user set phone='13800000003' where id=1")
        self.business('matched', {'phone': '13800000003', 'request_id': 'test-request-1'})

    def test_parameters_short_names_and_no_authorized_override(self):
        for body in [{'request_id': 'test-request-1'}, {'phone': True}, {'phone': ''},
                     {'device_id': 'L19'}, {'device_id': '0195'}, {'device_id': '1'},
                     {'device_id': 'B0:05:D2'}, {'authorized': True, 'phone': '13800000001'},
                     {'phone': '13800000001', 'request_id': '<script>'}]:
            body = {'request_id': 'test-request-1', **body}
            self.assertEqual(self.call(body).status_code, 400)

    def test_authentication_scope_rotation_and_disabled(self):
        self.assertEqual(self.call(token='ordinary-user-token').status_code, 401)
        settings.tiansui_identity_scope = 'other-organization'
        self.assertEqual(self.call().status_code, 403)
        settings.tiansui_identity_token_sha256 = ''
        self.assertEqual(self.call().status_code, 503)

    def test_rate_limit_audit_and_no_sensitive_audit_fields(self):
        for _ in range(30):
            self.assertEqual(self.call().status_code, 200)
        response = self.call()
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.headers['retry-after'], '60')
        with self.Session() as db:
            values = [dict(r) for r in db.execute(select(service.audits)).mappings()]
            self.assertTrue(values)
            serialized = str(values)
            for forbidden in ['13800000001', TOKEN, 'B0:05:D2:00:01:95']:
                self.assertNotIn(forbidden, serialized)

    def test_unexpected_failure_returns_503_without_details(self):
        with patch.object(service, 'match', side_effect=RuntimeError('sensitive database parameters')):
            response = self.call()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('sensitive', response.text)
        self.assertNotIn('user_id', response.json())

    def test_rebind_reflects_current_owner_not_cached_request(self):
        body = {'device_id': 'id:1', 'request_id': 'same-read-request'}
        before = self.business('matched', body)['user_id']
        self.sql('update device set del_flag=1 where id=2')
        self.sql('update device set user_id=2 where id=1')
        self.assertNotEqual(self.business('matched', body)['user_id'], before)

    def test_phone_proof_revocation_and_expiry(self):
        self.sql("update partner_identity_phone_proof set revoked_at='2026-01-01'")
        self.business('matched')
        self.sql("update partner_identity_phone_proof set revoked_at=null,expires_at='2020-01-01'")
        self.business('matched')

    def test_no_health_authorization_and_audit_failure_closed(self):
        self.business('matched')
        # Identity-only tables never create the legacy health authorization schema.
        from sqlalchemy import inspect
        self.assertNotIn('openapi_partner_user_authorization', inspect(self.engine).get_table_names())
        response = self.client.post('/openapi/v1/tiansui/verify-user', json={'phone': '13800000001', 'request_id': 'test-request-1'},
            headers={'Authorization': 'Bearer '+TOKEN, 'Origin': 'https://synthetic.invalid'})
        self.assertEqual(response.status_code, 403)
        with patch.object(service.audits, 'insert', side_effect=RuntimeError('synthetic audit failure')):
            response = self.call()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('user_id', response.json())

    def test_serial_and_mac_do_not_match_suffix_or_case_variants(self):
        self.business('not_found', {'device_id': 'sn:synthetic0001', 'request_id': 'test-request-1'})
        self.assertEqual(self.call({'device_id': '00:01:95', 'request_id': 'test-request-1'}).status_code, 400)

    def test_body_and_json_type_failures(self):
        for body in ['[1]', 'null', '{bad', '{"phone":"'+('x'*2048)+'"}']:
            response = self.client.post('/openapi/v1/tiansui/verify-user', content=body, headers={'Authorization': 'Bearer '+TOKEN})
            self.assertEqual(response.status_code, 400)

    def test_consistency_record_exact_identifiers_and_no_proof_writes(self):
        settings.partner_identity_hash_secret=''
        for body,method,status in [({'phone':'13800000001'},'phone','matched'),
                                  ({'device_id':'id:1'},'device','matched'),
                                  ({'phone':'13800000001','device_id':'id:1'},'phone_and_device','matched'),
                                  ({'phone':'13800000001','device_id':'id:2'},'phone_and_device','conflict'),
                                  ({'phone':'13800000009'},'phone','not_found')]:
            body['request_id']='consistency-request-1'
            result=self.business(status,body)
            self.assertTrue(result['verification_id'].startswith('cv_'))
            self.assertEqual(result['verification_kind'],'record_consistency')
            with self.Session() as db:
                row=db.execute(select(service.consistency_records).where(service.consistency_records.c.verification_id==result['verification_id'])).mappings().one()
                self.assertEqual(row['request_id'],body['request_id'])
                self.assertEqual(row['match_method'],method)
                self.assertEqual(row['result'],status)
                self.assertEqual(row['external_id'],result.get('user_id'))
                self.assertEqual(row['created_at'].isoformat()+'+00:00',result['verification_at'])
                self.assertEqual(db.execute(select(service.phones)).all(),[])

    def test_missing_customer_admission_does_not_fall_back_to_legacy_grant(self):
        self.sql('delete from partner_customer_access')
        response=self.business('matched')
        self.assertEqual(response['access_basis'],'record_consistency_identity_link')
        self.assertEqual(set(response['health_scopes']), {'health:samples','health:daily','health:sleep','health:raw','health:ppg'})
        self.assertNotIn('phone_evidence',str(response))

    def test_consistency_audit_failure_withholds_match(self):
        with patch.object(service.consistency_records,'insert',side_effect=RuntimeError('synthetic consistency audit failure')):
            response=self.call()
        self.assertEqual(response.status_code,503)
        self.assertNotIn('user_id',response.json())
        self.assertNotIn('verification_id',response.json())


if __name__ == '__main__':
    unittest.main()
