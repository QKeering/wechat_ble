-- MySQL; run in sh.qkeering.com business database, in one session.
-- Review and save both SELECT results before the transaction.
SET @target_mac = 'b00602251d7d';
SELECT id, mac, user_id, del_flag
FROM device
WHERE LOWER(REPLACE(REPLACE(COALESCE(mac,''),':',''),'-',''))=@target_mac;
SELECT id, device_mac, owner_user_id, data_user_id, status, del_flag
FROM family_member_device
WHERE LOWER(REPLACE(REPLACE(COALESCE(device_mac,''),':',''),'-',''))=@target_mac;

START TRANSACTION;
SELECT id, mac, user_id FROM device
WHERE LOWER(REPLACE(REPLACE(COALESCE(mac,''),':',''),'-',''))=@target_mac
  AND del_flag=0 FOR UPDATE;
SELECT id, owner_user_id, data_user_id FROM family_member_device
WHERE LOWER(REPLACE(REPLACE(COALESCE(device_mac,''),':',''),'-',''))=@target_mac
  AND del_flag=0 AND status='active' FOR UPDATE;

-- Preserve the old owner IDs for targeted Redis cache cleanup after commit.
SELECT user_id AS cache_user_id FROM device
WHERE LOWER(REPLACE(REPLACE(COALESCE(mac,''),':',''),'-',''))=@target_mac
  AND del_flag=0 AND user_id IS NOT NULL
UNION
SELECT owner_user_id FROM family_member_device
WHERE LOWER(REPLACE(REPLACE(COALESCE(device_mac,''),':',''),'-',''))=@target_mac
  AND del_flag=0 AND status='active'
UNION
SELECT data_user_id FROM family_member_device
WHERE LOWER(REPLACE(REPLACE(COALESCE(device_mac,''),':',''),'-',''))=@target_mac
  AND del_flag=0 AND status='active';

UPDATE family_member_device SET status='unbound',del_flag=2,update_time=NOW()
WHERE LOWER(REPLACE(REPLACE(COALESCE(device_mac,''),':',''),'-',''))=@target_mac
  AND del_flag=0 AND status='active';
SELECT ROW_COUNT() AS released_family_links;
UPDATE device SET user_id=NULL,update_time=NOW()
WHERE LOWER(REPLACE(REPLACE(COALESCE(mac,''),':',''),'-',''))=@target_mac
  AND del_flag=0 AND user_id IS NOT NULL;
SELECT ROW_COUNT() AS released_device_rows;
COMMIT;

SELECT id,mac,user_id FROM device
WHERE LOWER(REPLACE(REPLACE(COALESCE(mac,''),':',''),'-',''))=@target_mac AND del_flag=0;
SELECT id,device_mac,status,del_flag FROM family_member_device
WHERE LOWER(REPLACE(REPLACE(COALESCE(device_mac,''),':',''),'-',''))=@target_mac;
-- SQL does not clear Redis or write the API's operator audit record.
-- Save this operation and query outputs in the operator's maintenance log.
-- For each non-null cache_user_id returned above, delete only these Redis keys:
-- qkeer:device_link_service:<id>, qkeer:device_name:<id>, qkeer:device_ble_name:<id>
-- If any statement fails before COMMIT, issue ROLLBACK instead of continuing.
