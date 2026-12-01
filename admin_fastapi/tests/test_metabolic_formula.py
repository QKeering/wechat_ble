import copy
from unittest.mock import patch
from tests.test_metabolic_business import MetabolicBusinessTests
from app.api.metabolic import FormulaPpg
from app.services import metabolic_business as b, metabolic_gateway as g, metabolic_client as c


class FormulaTests(MetabolicBusinessTests):
    def ppg(self):
        return dict(format_version='ppg-raw-window-1.0', window_start='2026-10-30T01:00:00Z',
            window_end='2026-10-30T01:00:30Z', sampling_hz=25, samples=[10,20,30]*250,
            wavelength_nm=None, optical_mode='unknown', pulse_direction='unknown', sensor_channel='infrared',
            unit='adc_counts', device_model='L19', device_id='fixture', firmware_version='unknown',
            signal_processing_version='fixture-1', motion_state='rest', gain_constant=None, qc_pass=True)

    def formula(self):
        raw=self.raw()
        raw.update(status='simulated', result_kind='formula_simulation', is_simulated=True,
            calculation_mode='ppg_formula_simulation', display_notice='公式模拟值，不代表真实浓度',
            clinical_validation=False, consumer_model_released=False)
        raw['targets']={k:{'estimate':dict(value=330 if k=='uric_acid' else 1.2,
            unit='umol/L' if k=='uric_acid' else 'mmol/L', status='simulated', value_kind='formula_simulation',
            display_label='公式模拟值', interval=None), 'risk':{'probability':None}} for k in c.TARGET_ORDER if k!='interstitial_glucose'}
        return raw

    def test_formula_http_freezes_original_and_displays_real_input_simulation(self):
        self.grant()
        body={'operationKey':'formula-fixture-key','ppg':self.ppg()}
        with patch.object(g,'json_request',return_value=self.formula()) as send:
            first=self.http.post('/app/health/metabolic/formula-assessments',headers={'Authorization':'6'},json=body)
            self.assertEqual(first.status_code,200)
            data=first.json()['data'];self.assertEqual(data['state'],'succeeded')
            report=data['result'];self.assertTrue(report['isSimulated']);self.assertEqual(len(report['targets']),5)
            self.assertTrue(all(t['estimate']['displayable'] for t in report['targets']))
            actual=send.call_args.kwargs['payload'];self.assertEqual(actual['app_user_id'],'6')
            self.assertEqual(actual['ppg']['samples'],body['ppg']['samples'])
            self.http.post('/app/health/metabolic/formula-assessments',headers={'Authorization':'6'},json=body)
            self.assertEqual(send.call_count,1)
            changed=copy.deepcopy(body);changed['ppg']['samples'][0]=11
            self.assertEqual(self.http.post('/app/health/metabolic/formula-assessments',headers={'Authorization':'6'},json=changed).status_code,409)

    def test_formula_validation_and_source_fail_closed(self):
        self.grant()
        for field,value in [('sampling_hz',50),('samples',[1]*749),('gain_constant',False),('motion_state','unknown'),('qc_pass',False)]:
            payload=dict(self.ppg(),**{field:value})
            with patch.object(g,'json_request') as send:
                result=self.http.post('/app/health/metabolic/formula-assessments',headers={'Authorization':'6'},json={'operationKey':'formula-invalid','ppg':payload})
                self.assertEqual(result.status_code,422);send.assert_not_called()
        raw=self.formula();raw['is_simulated']=False
        report=c.normalize_assessment(raw,user_id=6)
        self.assertTrue(all(not t['estimate']['displayable'] for t in report['targets']))
        self.assertEqual(self.http.post('/app/health/metabolic/formula-assessments',json={'operationKey':'formula-fixture','ppg':self.ppg()}).status_code,401)

    def test_formula_consent_reuses_granted_without_rewriting(self):
        self.grant()
        with patch.object(g,'json_request') as send:
            response=self.http.post('/app/health/metabolic/formula-consent',headers={'Authorization':'6'},json={'confirmed':True})
            self.assertEqual(response.json()['data']['state'],'succeeded');send.assert_not_called()

    def test_formula_first_click_uses_existing_profile(self):
        from app.api.app import app_user
        self.app.dependency_overrides[app_user]=lambda: {'id':6,'birthday':'1990-02-03','sex':'1'}
        with patch.object(g,'json_request',return_value={'state':'accepted'}) as send:
            response=self.http.post('/app/health/metabolic/formula-consent',json={'confirmed':True})
            self.assertEqual(response.json()['data']['state'],'succeeded')
            self.assertEqual(send.call_args.kwargs['payload']['profile']['dob'],'1990-02-03')
            self.assertEqual(send.call_args.kwargs['payload']['profile']['sex'],'female')
            self.assertIn('/users/6/consent',send.call_args.args[0])
        with patch.object(g,'json_request') as send:
            self.http.post('/app/health/metabolic/formula-consent',json={'confirmed':True})
            send.assert_not_called()
