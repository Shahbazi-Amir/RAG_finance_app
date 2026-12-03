BEGIN;

ALTER TABLE history_l1.conversations
    ADD COLUMN IF NOT EXISTS pinned_at timestamptz,
    ADD COLUMN IF NOT EXISTS archived_at timestamptz;

GRANT UPDATE (pinned_at, archived_at) ON history_l1.conversations TO history_app;

CREATE INDEX IF NOT EXISTS conversation_sidebar_idx
    ON history_l1.conversations (
        owner_id, (archived_at IS NOT NULL),
        (COALESCE(pinned_at, TIMESTAMPTZ '0001-01-01 00:00:00+00')) DESC,
        created_at DESC, id COLLATE "C" DESC
    ) WHERE state = 'active' AND deleted_at IS NULL;

COMMIT;
