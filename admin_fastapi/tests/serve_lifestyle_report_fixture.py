"""Local visual QA fixture. Synthetic data only; never deployed."""
import json
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from app.services.lifestyle_reports import snapshot
from tests.test_lifestyle_reports import rows

report = snapshot(rows(date(2026,10,19)), date(2026,10,19), 7)
report.update(generatedAt="2026-10-19T10:30:00+08:00", text="内部模拟验证报告", modelStatus="ok", cached=False,
    disclaimer="内部模拟数据，仅用于界面验证。仅作生活方式参考。", provider="qwen", model="qwen-fixture",
    insights={"sleep":["近期睡眠节奏较平稳，继续留意休息是否充分。","睡前减少刺激，给自己留出安静的放松时间。"],
              "activity":["保持适合自己的日常活动节奏。","久坐后适当走动，让身体得到舒展。"],
              "stress":["在忙碌间隙暂停，留意身体的紧张感。","规律休息和温和运动有助于维持日常状态。"]})
count = 0
class Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self):
        self.send_response(204); self.cors(); self.end_headers()
    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type, Accept")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    def do_POST(self):
        global count
        if "lifestyle-summary" in self.path: count += 1
        self.do_GET()
    def do_GET(self):
        if "lifestyle-summary" in self.path or "lifestyle-reports/" in self.path: data = report
        elif "lifestyle-reports" in self.path: data = {"items": [{"reportDate":"2026-10-19", "days":7}] if count else []}
        elif "insight/overview" in self.path: data={"observationWindow":{"days":7,"validDays":7},"dimensions":{}}
        elif "capabilities" in self.path: data={"realModelRelease":"not_available"}
        elif "stats" in self.path: data={"generationRequests":count}
        else: data={}
        payload=json.dumps({"code":200,"data":data},ensure_ascii=False).encode()
        self.send_response(200); self.cors(); self.send_header("Content-Type","application/json; charset=utf-8"); self.end_headers(); self.wfile.write(payload)
    def log_message(self,*args): pass
if __name__ == "__main__": HTTPServer(("127.0.0.1",8765),Handler).serve_forever()
