import io
import unittest
from unittest.mock import patch,AsyncMock
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.partner_report_ocr import router
from app.services import partner_report_ocr as service
from app.core.config import settings

class ReportTests(unittest.TestCase):
    def setUp(self):
        app=FastAPI();app.include_router(router);self.client=TestClient(app)
        stream=io.BytesIO();Image.new('RGB',(10,10),'white').save(stream,format='PNG');self.data=stream.getvalue()
    def call(self,data=None,**headers):
        return self.client.post('/openapi/v1/tiansui/report-ocr',content=self.data if data is None else data,
            headers={'Content-Type':'image/png','X-Request-ID':'synthetic-001',**headers})
    def test_auth_required(self):
        self.assertIn(self.call().status_code,(401,503))
    def test_explicit_scope_required(self):
        with patch('app.api.partner_report_ocr.authenticate'),patch.object(settings,'tiansui_report_ocr_enabled',False):
            self.assertEqual(self.call().status_code,403)
    def test_fake_and_oversize_files(self):
        with patch('app.api.partner_report_ocr.authenticate'),patch.object(settings,'tiansui_report_ocr_enabled',True):
            self.assertEqual(self.call(b'not png').status_code,400)
            with patch.object(service,'MAX_BYTES',10):
                self.assertEqual(self.call().status_code,413)
    def test_service_error_is_not_success(self):
        with patch('app.api.partner_report_ocr.authenticate'),patch.object(settings,'tiansui_report_ocr_enabled',True),patch.object(service,'recognize',AsyncMock(side_effect=RuntimeError())):
            self.assertEqual(self.call().status_code,502)
    def test_repeated_requests_do_not_persist(self):
        result={'engine_version':'synthetic','template_version':'1','institution':None,'report_date':None,'items':[],'imaging_text':[]}
        with patch('app.api.partner_report_ocr.authenticate'),patch.object(settings,'tiansui_report_ocr_enabled',True),patch.object(service,'recognize',AsyncMock(return_value=result)):
            for _ in range(2):
                response=self.call();self.assertEqual(response.status_code,200);self.assertTrue(response.json()['needs_review'])
    def test_strict_candidates(self):
        value={'original_name':'Synthetic','value_text':'<5','comparator':'<','source_page':2,'source_text':'Synthetic <5'}
        item=service.Candidate.model_validate(value)
        self.assertIsNone(item.numeric_value);self.assertIsNone(item.unit)
        self.assertTrue(item.needs_review)
        with self.assertRaises(Exception):
            service.Candidate.model_validate({**value,'source_page':0})

    def test_builtin_vision_contract_and_multipage_provenance(self):
        import asyncio,httpx
        from app.services.report_vision import recognize_report
        original_client=httpx.AsyncClient
        captured=[]
        def handler(request):
            import json
            payload=json.loads(request.content);captured.append(payload)
            value={'institution':None,'report_date':None,'items':[{'original_name':'Synthetic',
                'value_text':'<5','numeric_value':None,'comparator':'<','source_page':2,'source_text':'Synthetic <5'}],
                'imaging_text':[]}
            return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(value)}}]})
        with patch.object(settings,'ring_size_vision_api_key','synthetic-not-a-key'),patch('app.services.report_vision.render_pages',return_value=['synthetic','synthetic']),patch('httpx.AsyncClient',side_effect=lambda **kwargs:original_client(transport=httpx.MockTransport(handler),**kwargs)):
            result=asyncio.run(recognize_report(b'synthetic','application/pdf','synthetic-001',2))
        self.assertEqual(result['items'][0]['source_page'],2)
        self.assertIsNone(result['report_date'])
        self.assertTrue(result['items'][0]['needs_review'])
        self.assertEqual(len(captured[0]['messages'][0]['content']),5)

    def test_builtin_vision_rejects_truncated_model_response(self):
        import asyncio,httpx
        from app.services.report_vision import recognize_report
        original_client=httpx.AsyncClient
        def handler(request):
            return httpx.Response(200,json={'choices':[{'finish_reason':'length','message':{'content':'{}'}}]})
        with patch.object(settings,'ring_size_vision_api_key','synthetic-not-a-key'),patch('app.services.report_vision.render_pages',return_value=['synthetic']),patch('httpx.AsyncClient',side_effect=lambda **kwargs:original_client(transport=httpx.MockTransport(handler),**kwargs)):
            with self.assertRaises(ValueError):
                asyncio.run(recognize_report(b'synthetic','image/png','synthetic-001',1))

    def test_image_render_is_bounded(self):
        from app.services.report_vision import render_pages
        self.assertEqual(len(render_pages(self.data,'image/png')),1)
