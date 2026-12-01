-- Read-only: account/date-scoped saved score response.
SELECT record_date, score, request_id, algorithm_version,
       JSON_EXTRACT(content, '$.algorithm.scoreBreakdown') AS score_breakdown,
       JSON_EXTRACT(content, '$.algorithm.scoreExplanation.items') AS explanation_items
FROM sleep_score_explanation_snapshot
WHERE user_id = 6 AND record_date = '2026-11-22'
ORDER BY stored_at DESC
LIMIT 3;
