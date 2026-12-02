BEGIN;

DROP TRIGGER stamp_conversation_soft_delete ON history_l1.conversations;
DROP FUNCTION history_l1.stamp_conversation_soft_delete();
DROP INDEX history_l1.conversation_soft_delete_idx;
-- Keep deletion_requested so restoring the prior schema cannot resurface chats.
ALTER TABLE history_l1.conversations DROP COLUMN deleted_at;

COMMIT;
