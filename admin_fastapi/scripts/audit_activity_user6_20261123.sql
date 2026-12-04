-- Read-only. Compare recorded intensity with timestamps, steps and sleep stages.
SELECT HOUR(record_time) AS hour_of_day, device_mac,
       COUNT(*) AS row_count,
       COUNT(motion_intensity) AS intensity_samples,
       SUM(CASE WHEN motion_intensity=0 THEN 1 ELSE 0 END) AS level_0,
       SUM(CASE WHEN motion_intensity=1 THEN 1 ELSE 0 END) AS level_1,
       SUM(CASE WHEN motion_intensity=2 THEN 1 ELSE 0 END) AS level_2,
       SUM(CASE WHEN motion_intensity>=3 THEN 1 ELSE 0 END) AS level_3_plus,
       ROUND(AVG(motion_intensity),3) AS avg_intensity,
       MIN(step_count) AS min_step_counter, MAX(step_count) AS max_step_counter,
       MIN(record_time) AS first_time, MAX(record_time) AS last_time
FROM health_raw
WHERE user_id=6 AND record_time>='2026-11-23 00:00:00'
  AND record_time<'2026-11-24 00:00:00'
GROUP BY HOUR(record_time),device_mac
ORDER BY hour_of_day,device_mac;

SELECT id,record_time,device_mac,motion_intensity,step_count,step_count_source,sleep_state
FROM health_raw
WHERE user_id=6 AND record_time>='2026-11-23 00:00:00'
  AND record_time<'2026-11-24 00:00:00'
ORDER BY record_time,id;
