# OCR safe diagnostics deployment

Product: backend APIs, E:/qkeer/code/wechat_ble/admin_fastapi. No CRM changes.

Deploy these four files to matching paths in /www/wwwroot/sh.qkeering.com:
- app/api/partner_report_ocr.py
- app/services/partner_report_ocr.py
- app/services/report_vision.py
- app/services/ocr_diagnostics.py (new)

No schema migration, new configuration, or new dependency is required by this logging change.
Restart the Python project after copying all four files. Before restarting:
`python -c "from app.api.partner_report_ocr import router; print('OCR_IMPORT_OK')"`
This is an OCR module import check, not proof the whole app starts successfully.

## Locate logs
Logger: qkeer.report_ocr, WARNING, prefix report_ocr. Uses existing Python logging handlers;
no separate log file is created. In BaoTa open Python project > project logs / process stderr
(the configured Gunicorn error log). Nginx access/error logs alone do not contain these stages.
Search the NEW X-Request-ID, e.g.:
`grep -F 'NEW_REQUEST_ID' /path/to/actual/gunicorn-error.log`
Do not assume /www/wwwlogs/domain.error.log is the Python process log.
First confirm a synthetic request produces report_ocr lines in the process log.

Stages: receive, validate, recognize, render (built-in vision), model_request, parse,
contract, response, end. Each stage logs duration; file bytes/pages and candidate counts
are included where available. Rejected auth/config/request/file conditions get response error codes.
The HTTP response retains status/request_id/needs_review, adding safe error_code on failures.
No exception messages, stack traces, URLs, credentials, report text, model bodies or metric values
are logged by this instrumentation. Request IDs not matching the accepted pattern become invalid in logs.

## Timeout chain (existing behavior, not changed)
Built-in: rendering runs in a worker thread BEFORE the 110s model-call budget;
HTTP connect 5s / HTTP timeout 90s; outer async model-call budget 110s.
The 90s HTTP timeout is a per-operation timeout, not a total request deadline.
Custom OCR endpoint: connect 5s / HTTP timeout 45s; no separate total deadline.
PDF validation/rendering have no independent hard timeout. Image conversion, network and parsing
add time beyond the model call. Check actual Gunicorn worker timeout, proxy_read_timeout,
CRM client timeout and model provider limits together; increasing Nginx alone cannot prevent
worker termination or a provider/API timeout. A killed process may have a started stage without end.
No deployment configuration or live timeout was verified in this task.

The prior generic 502 could have been timeout, upstream HTTP failure, invalid JSON/envelope,
truncated output, contract rejection, or rendering error. It is not possible to identify which from
that response alone. HTTP 200 with zero laboratory rows can contain imaging candidates; it does not
prove all pages were correctly recognized. An entirely empty result is rejected by the real adapter.

## Retest
1. Deploy/restart, confirm a synthetic request appears in project logs.
2. User initiates a new authorized batch; retain each batch's unique request ID and HTTP response.
3. Search those IDs in project logs; inspect first failed stage, error_code and upstream status.
4. For a successful batch compare pages/candidates/imaging counts with the user-visible result.
5. Share only these diagnostic metadata, never report contents or credentials.
The old request cannot gain logs retrospectively. No real report was uploaded or replayed in testing.

## Local verification
`python -m unittest tests.test_partner_report_ocr tests.test_ocr_diagnostics -q`
14 test methods, including synthetic 401/429/500/503, connect/read/total timeout,
invalid JSON, truncation, candidate schema rejection, render failure, success stage counts,
and no-secret/no-report-text assertions. External OCR, real PDF rendering and production logs
remain deployment acceptance checks.
