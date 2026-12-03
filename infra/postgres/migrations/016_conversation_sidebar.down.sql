BEGIN;

DROP INDEX IF EXISTS history_l1.conversation_sidebar_idx;
ALTER TABLE history_l1.conversations
    DROP COLUMN IF EXISTS pinned_at,
    DROP COLUMN IF EXISTS archived_at;

COMMIT;
