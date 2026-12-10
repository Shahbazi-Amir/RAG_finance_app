BEGIN;

CREATE TABLE IF NOT EXISTS coach_l1.action_tasks (
    user_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    id text NOT NULL CHECK (id ~ '^[0-9a-f]{32}$'),
    title text NOT NULL CHECK (title = btrim(title) AND char_length(title) BETWEEN 1 AND 160),
    category text NOT NULL CHECK (category IN ('budget', 'debt', 'savings', 'emergency', 'planning')),
    priority text NOT NULL CHECK (priority IN ('high', 'medium', 'low')),
    source text NOT NULL CHECK (source IN ('manual', 'chat', 'profile', 'assessment', 'suggestion')),
    suggestion_key text,
    is_completed boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    completed_at timestamptz,
    PRIMARY KEY (user_id, id),
    UNIQUE (user_id, suggestion_key),
    CHECK (is_completed = (completed_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS action_tasks_recent
    ON coach_l1.action_tasks (user_id, created_at DESC, id DESC);

ALTER TABLE coach_l1.action_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.action_tasks FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS owner_only ON coach_l1.action_tasks;
CREATE POLICY owner_only ON coach_l1.action_tasks TO history_app
    USING (user_id = NULLIF(current_setting('app.owner_id',true),''))
    WITH CHECK (user_id = NULLIF(current_setting('app.owner_id',true),''));
GRANT SELECT, INSERT ON coach_l1.action_tasks TO history_app;
GRANT UPDATE (is_completed, completed_at, updated_at) ON coach_l1.action_tasks TO history_app;

COMMIT;
