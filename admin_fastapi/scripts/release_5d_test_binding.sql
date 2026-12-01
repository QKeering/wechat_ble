-- User-authorized TEST binding only. Soft-delete preserves the record for recovery.
-- Execute in the production database; ID + MAC + active status strictly limit scope.
START TRANSACTION;
SELECT id, member_id, owner_user_id, data_user_id, device_mac, status, del_flag
FROM family_member_device
WHERE id=9 AND lower(replace(replace(device_mac, ':', ''), '-', ''))='b0060225125d'
FOR UPDATE;

UPDATE family_member_device
SET status='unbound', del_flag=2, update_time=NOW()
WHERE id=9
  AND lower(replace(replace(device_mac, ':', ''), '-', ''))='b0060225125d'
  AND status='active' AND del_flag=0;
SELECT ROW_COUNT() AS released_test_binding_count;
SELECT id, device_mac, status, del_flag FROM family_member_device WHERE id=9;
COMMIT;
