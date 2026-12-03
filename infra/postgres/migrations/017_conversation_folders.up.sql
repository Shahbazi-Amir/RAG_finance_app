BEGIN;

CREATE TABLE IF NOT EXISTS history_l1.folders (
    owner_id text NOT NULL,
    id text NOT NULL,
    name text NOT NULL CHECK (name = btrim(name) AND char_length(name) BETWEEN 1 AND 120),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (owner_id,id),
    UNIQUE (owner_id,name)
);
ALTER TABLE history_l1.folders ENABLE ROW LEVEL SECURITY;
ALTER TABLE history_l1.folders FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS owner_only ON history_l1.folders;
CREATE POLICY owner_only ON history_l1.folders TO history_app
    USING (owner_id = NULLIF(current_setting('app.owner_id',true),''))
    WITH CHECK (owner_id = NULLIF(current_setting('app.owner_id',true),''));
GRANT SELECT, INSERT, DELETE ON history_l1.folders TO history_app;
GRANT UPDATE (name) ON history_l1.folders TO history_app;

ALTER TABLE history_l1.conversations ADD COLUMN IF NOT EXISTS folder_id text;
ALTER TABLE history_l1.conversations DROP CONSTRAINT IF EXISTS conversation_folder_fk;
ALTER TABLE history_l1.conversations ADD CONSTRAINT conversation_folder_fk
    FOREIGN KEY (owner_id,folder_id) REFERENCES history_l1.folders(owner_id,id)
    ON DELETE SET NULL (folder_id);
GRANT UPDATE (folder_id) ON history_l1.conversations TO history_app;
CREATE INDEX IF NOT EXISTS conversation_folder_idx ON history_l1.conversations (
    owner_id,folder_id,
    (COALESCE(pinned_at,TIMESTAMPTZ '0001-01-01 00:00:00+00')) DESC,
    created_at DESC,id COLLATE "C" DESC
) WHERE state='active' AND deleted_at IS NULL AND archived_at IS NULL;
CREATE INDEX IF NOT EXISTS conversation_folder_reference_idx
    ON history_l1.conversations(owner_id,folder_id) WHERE folder_id IS NOT NULL;

COMMIT;
