BEGIN;

ALTER TABLE history_l1.conversations ADD COLUMN IF NOT EXISTS deleted_at timestamptz;
CREATE INDEX IF NOT EXISTS conversation_soft_delete_idx
    ON history_l1.conversations (owner_id, deleted_at, updated_at);

CREATE FUNCTION history_l1.stamp_conversation_soft_delete() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog
AS $$
BEGIN
    IF OLD.deleted_at IS NOT NULL AND NEW.state IS DISTINCT FROM OLD.state THEN
        RAISE EXCEPTION 'CONVERSATION_ALREADY_DELETED' USING ERRCODE = '23514';
    END IF;
    IF OLD.state = 'active' AND NEW.state = 'deletion_requested' THEN
        NEW.deleted_at := clock_timestamp();
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER stamp_conversation_soft_delete
    BEFORE UPDATE OF state ON history_l1.conversations
    FOR EACH ROW EXECUTE FUNCTION history_l1.stamp_conversation_soft_delete();

COMMIT;
