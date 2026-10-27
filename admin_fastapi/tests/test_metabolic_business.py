import copy
import unittest
from unittest.mock import patch
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException, Header
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from app.core.config import settings
from app.db.session import get_db
from app.api.app import app_user
from app.api.metabolic import router, compat_router
from app.services import metabolic_business as b, metabolic_client as c, metabolic_gateway as g

class MetabolicBusinessTests(unittest.TestCase):
    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        b.metadata.create_all(self.engine)
        self.db=Session(self.engine)
        self.patches=[patch.object(settings,'metabolic_enabled_user_ids','6,7'),patch.object(settings,'metabolic_synthetic_user_ids','7'),patch.object(settings,'metabolic_user_hash_secret','test-metabolic-only'),patch.object(settings,'metabolic_real_pdf_enabled',False)]
        for item in self.patches:item.start()
        self.body={'profile':{'dob':'1990-01-01','timezone':'Asia/Shanghai','sex':'female'},'agreed':True,'profileConfirmed':True,'textVersion':b.VERSION,'historyFrom':'2026-10-01T00:00:00+08:00'}
        self.app=FastAPI();self.app.include_router(router);self.app.include_router(compat_router,prefix='/app');self.app.include_router(compat_router)
        def db_dep():
            with Session(self.engine) as db:yield db
        def auth(authorization: str | None = Header(default=None)):
            if authorization not in {'6','7','8'}:raise HTTPException(401)
            return {'id':int(authorization)}
        self.app.dependency_overrides[get_db]=db_dep;self.app.dependency_overrides[app_user]=auth
        self.http=TestClient(self.app)
    def tearDown(self):
        self.http.close();self.db.close();self.engine.dispose()
        for item in reversed(self.patches):item.stop()
    def grant(self, uid=6):
        with patch.object(g,'json_request',return_value={'state':'accepted','app_user_id':'must-not-leak'}):return b.grant(self.db,uid,self.body)
    def raw(self, uid=6, aid='met-one'):
        return {'app_user_id':g.user_key(uid),'data_kind':'real' if uid==6 else 'synthetic','assessment_id':aid,'targets':{'interstitial_glucose':{'estimate':{'status':'model_not_ready','value':None}}}}
    def test_disabled_capability_does_not_contact_upstream(self):
        with patch.object(c,'capabilities') as upstream:
            self.assertFalse(b.capabilities(self.db,8)['featureAccess']);upstream.assert_not_called()
    def test_explicit_consent_and_frozen_timeout_replay_across_session(self):
        for key in ['agreed','profileConfirmed']:
            with self.assertRaises(g.MetabolicError):b.grant(self.db,6,dict(self.body,**{key:False}))
        bodies=[]
        def send(path,**kw):
            bodies.append(copy.deepcopy(kw['payload']))
            if len(bodies)==1:raise g.MetabolicError('timeout',status=503)
            return {'state':'accepted'}
        with patch.object(g,'json_request',side_effect=send):
            first=b.grant(self.db,6,self.body);self.assertEqual(first['state'],'unknown')
            self.db.close();self.db=Session(self.engine)
            second=b.grant(self.db,6,self.body)
        self.assertEqual(first['requestId'],second['requestId']);self.assertEqual(bodies[0],bodies[1]);self.assertNotIn('model_training',bodies[0]['consent']['purposes'])
        self.assertEqual(second['state'],'succeeded')
    def test_profile_conflict_does_not_auto_revoke(self):
        granted=self.grant();self.assertNotIn('must-not-leak',str(granted))
        with patch.object(g,'json_request') as upstream:
            with self.assertRaises(g.MetabolicError) as caught:b.grant(self.db,6,dict(self.body,profile=dict(self.body['profile'],dob='1991-01-01')))
            self.assertEqual(caught.exception.status,409);upstream.assert_not_called()
    def test_assessment_original_key_and_ownership(self):
        self.grant();bodies=[]
        def send(path,**kw):
            bodies.append(copy.deepcopy(kw['payload']))
            if len(bodies)==1:raise g.MetabolicError('timeout',status=503)
            return self.raw()
        with patch.object(g,'json_request',side_effect=send):
            first=b.assess(self.db,6,'operation-1');second=b.assess(self.db,6,'operation-1');third=b.assess(self.db,6,'operation-1')
        self.assertEqual(bodies[0],bodies[1]);self.assertEqual(len(bodies),2);self.assertEqual(second,third);self.assertEqual(second['result']['assessmentId'],'met-one')
        with self.assertRaises(g.MetabolicError):b.request_status(self.db,7,first['requestId'])
    def test_revoke_unknown_blocks_reads_assess_and_old_result(self):
        self.grant()
        with patch.object(g,'json_request',return_value=self.raw()):assessment=b.assess(self.db,6,'operation-1')
        with patch.object(g,'json_request',side_effect=g.MetabolicError('timeout',status=503)):
            self.assertEqual(b.revoke(self.db,6)['state'],'unknown')
        for fn in [lambda:b.assess(self.db,6,'operation-2'),lambda:b.read(self.db,6,lambda kind:{})]:
            with self.assertRaises(g.MetabolicError):fn()
        self.assertIsNone(b.request_status(self.db,6,assessment['requestId'])['result'])
        with patch.object(g,'json_request',return_value={'state':'revoked'}):self.assertEqual(b.revoke(self.db,6)['state'],'succeeded')
        self.assertIsNone(self.db.execute(select(b.jobs).where(b.jobs.c.request_id==assessment['requestId'])).mappings().one()['result_json'])
        self.assertTrue(all(row['body_json']=='{}' for row in self.db.execute(select(b.jobs).where(b.jobs.c.operation!='revoke')).mappings()))
        self.assertNotIn('1990-01-01',self.db.execute(select(b.consents)).mappings().one()['payload_json'])
    def test_history_more_than_one_page_and_wrong_partition(self):
        with patch.object(g,'json_request',side_effect=[{'items':[self.raw(aid='old')],'next_offset':100},{'items':[self.raw(aid='new')],'next_offset':None}]) as send:
            self.assertEqual(c.overview(6,'real')['report']['assessmentId'],'new');self.assertIn('offset=100',send.call_args.args[0])
        with patch.object(g,'json_request',return_value={'items':[self.raw(7)],'next_offset':None}):
            with self.assertRaises(g.MetabolicError):c.history(6,'real')
        with patch.object(g,'json_request',return_value={'items':[],'next_offset':0}):
            with self.assertRaises(g.MetabolicError):c.history(6,'real')
    def test_snapshot_pdf_and_release_gate(self):
        self.grant(7)
        with patch.object(g,'json_request',return_value=self.raw(7)),patch.object(g,'request',return_value=(b'%PDF-1.7\nfixture\n%%EOF','application/pdf')):
            self.assertTrue(b.pdf(self.db,7,'met-one').startswith(b'%PDF-'))
        with patch.object(g,'json_request',return_value=self.raw(7)),patch.object(g,'request',return_value=(b'html','application/pdf')):
            with self.assertRaises(g.MetabolicError):b.pdf(self.db,7,'met-one')
        self.grant(6)
        with patch.object(c,'pdf') as upstream:
            with self.assertRaises(g.MetabolicError):b.pdf(self.db,6,'met-one')
            upstream.assert_not_called()
    def test_preparation_does_not_fabricate_quality_and_partial_upload(self):
        self.grant()
        with patch.object(g,'json_request',return_value={'items':[]}):
            state=b.preparation(self.db,6);self.assertFalse(state['canAssess']);self.assertEqual(state['sourceSyncState'],'not_connected')
        records=[{'id':'source-1','kind':'ring','event_at':'2026-10-28T00:00:00Z','payload':{}}]
        with patch.object(g,'json_request',return_value={'items':[{'position':0,'status':'rejected','error':'missing_quality'}]}):
            result=b.submit_verified_batch(self.db,6,'batch-key',records)
            self.assertEqual(result['result']['state'],'partial');self.assertEqual(result['result']['rejectedCount'],1)
        with self.assertRaises(g.MetabolicError):b.submit_verified_batch(self.db,6,'raw',[{'kind':'raw_ppg'}])
    def test_routes_reject_identity_and_require_auth(self):
        self.assertEqual(self.http.get('/app/health/metabolic/capabilities').status_code,401)
        self.assertEqual(self.http.post('/app/health/metabolic/assessments',headers={'Authorization':'6'},json={'operationKey':'valid-key','data_kind':'synthetic'}).status_code,422)
        self.assertEqual(self.http.put('/app/health/metabolic/consent',headers={'Authorization':'6'},json=dict(self.body,app_user_id='other')).status_code,422)
        with patch.object(c,'capabilities',return_value={'schema_version':'app-metabolic-1.0'}):
            response=self.http.get('/app/health/metabolic/capabilities',headers={'Authorization':'6'})
            self.assertEqual(response.status_code,200);self.assertEqual(response.json()['data']['consentState'],'required')
        with patch.object(g,'json_request',return_value={'state':'accepted'}):
            response=self.http.put('/app/health/metabolic/consent',headers={'Authorization':'6'},json=self.body)
            self.assertEqual(response.json()['data']['state'],'succeeded')
        with patch.object(c,'history',return_value={'items':[],'nextCursor':None,'sortOrder':'asc'}):
            response=self.http.get('/app/health/metabolic/history',headers={'Authorization':'6'});self.assertEqual(response.json()['data']['items'],[])
    def test_real_values_never_promoted(self):
        raw=self.raw();raw['targets']['interstitial_glucose']['estimate']={'status':'research_estimate_unvalidated','value':7.1}
        self.assertIsNone(c.normalize_assessment(raw,user_id=6)['targets'][0]['estimate']['value'])

    def test_complete_authenticated_http_workflow(self):
        headers={'Authorization':'7'}
        def upstream(path, **kwargs):
            if path == '/capabilities': return {'schema_version':'app-metabolic-1.0','real_model_release':'not_available','consumer_release':False}
            if '/consent/revoke?' in path:return {'state':'revoked'}
            if '/consent?' in path:return {'state':'accepted'}
            if '/observations?' in path:return {'items':[{'kind':'ring'}],'next_offset':None}
            if '/timeline?' in path:return {'items':[self.raw(7)],'next_offset':None}
            if path == '/assessments':return self.raw(7)
            if '/assessments/met-one?' in path:return self.raw(7)
            raise AssertionError(path)
        with patch.object(g,'json_request',side_effect=upstream),patch.object(g,'request',return_value=(b'%PDF-1.7\nfixture\n%%EOF','application/pdf')):
            base='/app/health/metabolic'
            self.assertEqual(self.http.put(base+'/consent',headers=headers,json=self.body).json()['data']['state'],'succeeded')
            self.assertIn('view_synthetic',self.http.get(base+'/capabilities',headers=headers).json()['data']['allowedActions'])
            self.assertEqual(self.http.get(base+'/preparation',headers=headers).json()['data']['preparationState'],'quality_pending')
            op=self.http.post(base+'/assessments',headers=headers,json={'operationKey':'full-flow-key'}).json()['data']
            self.assertEqual(op['state'],'succeeded')
            self.assertEqual(self.http.get(base+'/requests/'+op['requestId'],headers=headers).json()['data']['result']['assessmentId'],'met-one')
            self.assertEqual(self.http.get(base+'/history',headers=headers).json()['data']['items'][0]['assessmentId'],'met-one')
            self.assertEqual(self.http.get(base+'/assessments/met-one',headers=headers).json()['data']['report']['assessmentId'],'met-one')
            self.assertEqual(self.http.get(base+'/overview',headers=headers).json()['data']['report']['assessmentId'],'met-one')
            pdf=self.http.get(base+'/assessments/met-one/pdf',headers=headers)
            self.assertEqual(pdf.status_code,200);self.assertEqual(pdf.headers['cache-control'],'no-store')
            self.assertEqual(self.http.post(base+'/consent/revoke',headers=headers,json={'confirmed':True}).json()['data']['state'],'succeeded')
            self.assertEqual(self.http.get(base+'/assessments/met-one',headers=headers).status_code,403)
            self.assertEqual(self.http.get(base+'/assessments/met-one/pdf',headers=headers).status_code,403)

    def test_pending_consent_resume_keeps_evidence_time(self):
        with patch.object(g,'json_request',side_effect=g.MetabolicError('timeout',status=503)):
            first=b.grant(self.db,6,self.body)
        before=self.db.execute(select(b.consents)).mappings().one()['accepted_at']
        with patch.object(g,'json_request',return_value={'state':'accepted'}):result=b.resume_consent(self.db,6)
        after=self.db.execute(select(b.consents)).mappings().one()['accepted_at']
        self.assertEqual(first['requestId'],result['requestId']);self.assertEqual(before,after)

    def test_transport_redirect_handler_blocks_credential_forwarding(self):
        from urllib.error import HTTPError
        with patch.object(settings,'metabolic_basic_username','fixture'),patch.object(settings,'metabolic_basic_password','fixture'),patch.object(g.urllib.request,'build_opener') as opener:
            opener.return_value.open.side_effect=HTTPError('https://fixture',302,'redirect',{},None)
            with self.assertRaises(g.MetabolicError) as caught:g.json_request('/capabilities')
            self.assertEqual(caught.exception.status,502)
            handler=opener.call_args.args[0]()
            self.assertIsNone(handler.redirect_request(None,None,302,'',{},'https://other.example'))

    def test_error_response_never_leaks_database_values(self):
        with patch.object(b,'capabilities',side_effect=RuntimeError('secret-profile-value')):
            result=self.http.get('/app/health/metabolic/capabilities',headers={'Authorization':'6'})
        self.assertEqual(result.status_code,503);self.assertNotIn('secret-profile-value',result.text)

    def test_legacy_alias_cannot_bypass_consent_or_hide_404(self):
        for path in ['/app/h5/xiaoqing/metabolic/overview','/h5/xiaoqing/metabolic/overview']:
            response=self.http.get(path,headers={'Authorization':'6'})
            self.assertEqual(response.status_code,403)
        self.grant()
        with patch.object(c,'overview',side_effect=g.MetabolicError('not found',status=404,detail='unknown_user')):
            response=self.http.get('/app/h5/xiaoqing/metabolic/overview',headers={'Authorization':'6'})
            self.assertEqual(response.status_code,404)

if __name__=='__main__':unittest.main()
