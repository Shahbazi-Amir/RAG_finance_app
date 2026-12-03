BEGIN;
ALTER TABLE history_l1.conversations DROP COLUMN IF EXISTS folder_id;
DROP TABLE IF EXISTS history_l1.folders;
COMMIT;
