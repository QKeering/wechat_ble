# Sleep scoring segments integration

Backend: E:/qkeer/code/wechat_ble/admin_fastapi
Mini frontend: E:/qkeer/code/wechat_ble/smart-wearable-devices-sdk

Deploy app/api/app.py and app/services/sleep_algorithm_score.py together, restart Python.
Frontend changed src/pages/awareness/awareness.vue; rebuild/upload required.
No DB schema migration. Existing stored historical scores are NOT automatically overwritten.
Use scripts/recalculate_sleep_score.py --user-id ID --date YYYY-MM-DD first (dry run),
then --apply only after reviewing the upstream result. Daily summary currently persists score only;
full metrics/requestId remain in resolver response/cache, not a new persistent report table.

Requests use real sleep_record start_time/end_time/type, mapping awake/light/deep/REM to0/1/2/3.
Exact duplicate intervals removed; overlaps remain for upstream rejection. Missing intervals remain gaps.
Window spans all known intervals, including known awake intervals. No fixed-epoch invention,
no extending the last change point. No real segments => score null, not local fallback/zero.
Standalone HRV is not copied into every segment: segment HRV mean is not currently available in
sleep_record, so omitted. No fabricated activity; wake detection therefore may be degraded.
Native SpO2 records are retained, including invalid interruptions. Cache includes raw metrics AND
sleep interval input signatures, owner/date/source/version. New version invalidates old cache keys.

sleepOverview exposes upstream score, metrics.totalSleepMinutes, metrics.sleepEfficiency,
unknownMinutes and algorithm metadata. Home and sleep page consume sleepOverview; V13 home now
uses the same guarded sleepScoreNumber as classic home instead of bypassing date/data checks.
Duration displays elsewhere that use local charts/summaries are not globally replaced by this change.
No upstream production call or actual device UI acceptance performed. Synthetic unit tests only.
Production acceptance: same account/date, sync complete, compare both pages' score and requestId;
verify gap => unknownMinutes and invalid coverage => null, never zero. Check returned algorithmVersion.
