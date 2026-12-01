import io
import json
import unittest
from unittest.mock import patch
import httpx
from PIL import Image
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api.partner_report_ocr import router
from app.core.config import settings

SECRET="SECRET-SYNTHETIC-CREDENTIAL"
REPORT="PRIVATE-SYNTHETIC-REPORT-NAME-AND-VALUE"

class DiagnosticsTests(unittest.TestCase):
    def run_case(self, handler):
        app=FastAPI(); app.include_router(router)
        image=io.BytesIO(); Image.new("RGB",(8,8)).save(image,format="PNG")
        original=httpx.AsyncClient
        with patch("app.api.partner_report_ocr.authenticate"), patch.object(settings,"tiansui_report_ocr_enabled",True), patch.object(settings,"tiansui_report_ocr_endpoint",""), patch.object(settings,"ring_size_vision_api_key",SECRET), patch("app.services.report_vision.render_pages",return_value=[REPORT]), patch("httpx.AsyncClient",side_effect=lambda **kw:original(transport=httpx.MockTransport(handler),**kw)), self.assertLogs("qkeer.report_ocr",level="WARNING") as logs:
            response=TestClient(app).post("/openapi/v1/tiansui/report-ocr",content=image.getvalue(),headers={"Content-Type":"image/png","X-Request-ID":"synthetic-diag-001","Authorization":SECRET})
        output="\n".join(logs.output)
        self.assertNotIn(SECRET,output);self.assertNotIn(REPORT,output)
        self.assertNotIn("Traceback",output)
        return response,output

    def test_http_errors(self):
        for status in [401,429,500,503]:
            with self.subTest(status=status):
                r,logs=self.run_case(lambda req:httpx.Response(status,text=REPORT+SECRET))
                self.assertEqual(r.status_code,502)
                self.assertEqual(r.json()["status"],"recognition_service_failed")
                self.assertEqual(r.json()["error_code"],"upstream_http_error")
                self.assertIn('"http_status": '+str(status),logs)

    def test_timeouts(self):
        for exc,code in [(httpx.ConnectTimeout,"connect_timeout"),(httpx.ReadTimeout,"read_timeout"),(TimeoutError,"total_timeout")]:
            def handler(req): raise exc(REPORT+SECRET)
            with self.subTest(code=code):
                r,logs=self.run_case(handler)
                self.assertEqual(r.json()["error_code"],code)

    def test_parsing_and_contract(self):
        cases=[(httpx.Response(200,text=REPORT),"invalid_json"),
            (httpx.Response(200,json={"choices":[{"finish_reason":"length","message":{"content":REPORT}}]}),"output_truncated"),
            (httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"items":[{"source_text":REPORT}]})}}]}),"candidate_contract_invalid")]
        for response,code in cases:
            with self.subTest(code=code):
                r,logs=self.run_case(lambda req:response)
                self.assertEqual(r.json()["error_code"],code)

    def test_success_stage_counts(self):
        value={"items":[{"original_name":REPORT,"value_text":REPORT,"source_text":REPORT,"source_page":1}],"imaging_text":[]}
        r,logs=self.run_case(lambda req:httpx.Response(200,json={"choices":[{"finish_reason":"stop","message":{"content":json.dumps(value)}}]}))
        self.assertEqual(r.status_code,200)
        for name in ["receive","validate","render","model_request","parse","contract","end"]:
            self.assertIn('"stage": "'+name+'"',logs)
        self.assertIn('"candidates": 1',logs)

    def test_render_failure_sanitized(self):
        from app.services import ocr_diagnostics as diag
        with self.assertLogs("qkeer.report_ocr",level="WARNING") as logs,diag.request_trace("synthetic-render-001"):
            with self.assertRaises(RuntimeError):
                with diag.stage("render"): raise RuntimeError(REPORT+SECRET)
            self.assertEqual(diag.error_code(RuntimeError()),"pdf_processing_failed")
        self.assertNotIn(REPORT,"".join(logs.output))
        self.assertNotIn(SECRET,"".join(logs.output))
