-- Execute once before deploying backend/frontend, then restart backend.
ALTER TABLE device ADD COLUMN company VARCHAR(100) NULL COMMENT '所属公司';
