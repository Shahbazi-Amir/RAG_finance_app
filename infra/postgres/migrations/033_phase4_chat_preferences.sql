BEGIN;

CREATE TABLE coach_l1.chat_preferences (
    owner_id text PRIMARY KEY REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    answer_style text NOT NULL CHECK (answer_style IN ('standard', 'concise', 'step_by_step')),
    profile_enabled boolean NOT NULL,
    documents_enabled boolean NOT NULL
);

ALTER TABLE coach_l1.chat_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.chat_preferences FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON coach_l1.chat_preferences TO history_app
  USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
  WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));

GRANT SELECT, INSERT, UPDATE ON coach_l1.chat_preferences TO history_app;

COMMIT;
