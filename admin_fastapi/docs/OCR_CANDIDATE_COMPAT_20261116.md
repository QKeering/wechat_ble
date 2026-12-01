# OCR candidate compatibility / 2026-11-16

Formal backend E:/qkeer/code/wechat_ble/admin_fastapi. No CRM/H5 deployment included.
Deploy together:
- app/services/ocr_candidate_contract.py (new)
- app/services/report_vision.py
- app/services/partner_report_ocr.py
- app/services/ocr_diagnostics.py
Restart Python after module import check. No schema/config/dependency changes.
`python -c "from app.api.partner_report_ocr import router; print('OCR_IMPORT_OK')"`

Representation-only conversions: explicit numeric value_text to text; finite numeric strings in
numeric_value; digit-only page strings; explicit null items/imaging_text to empty lists.
Required name/result/source_text/page are never invented. Null/missing required content still fails.
Confidence and generated standard_code are nulled; needs_review forced true. No unknown field is
silently removed; no invalid candidate is skipped. Untrusted extra keys log as <extra>, not their text.
Candidate/Imaging/Result strict validation remains in place after normalization. Existing adapter
checks enforce page<=actual page count, dates and finite numerics; entirely empty output remains
no_extractable_candidates, not successful extraction. Imaging-only output remains valid.

New contract validation_issue logs include field_path and error_type (max20), never input, context,
raw JSON, error message, model body, credentials or report contents. Search report_ocr and the new
request ID in Python process log. Outer error_code remains candidate_contract_invalid; no private
field details are exposed to clients. Existing diagnostics file from the prior deployment is required.

19 synthetic test methods pass across test_partner_report_ocr, test_ocr_diagnostics,
test_ocr_candidate_contract: image/synthetic multipage, empty/imaging-only, canonical and normalized
types, missing required fields, invalid page/types, unknown extras, upstream errors and timeouts,
JSON truncation and secret/report text redaction. No real report read or sent. No extra model retry
introduced, so no automatic duplicate inference cost or changed request timing.

Next acceptance: user deploys and CRM retries an authorized single page with fresh request ID.
If failure persists, provide only field_path/error_type/stage/error_code metadata. The real page3
cause is not proven by synthetic tests; unusual aliases/arrays/objects remain rejected rather than
inventing mappings. OCR correctness and rendering page order still need real authorized acceptance.
