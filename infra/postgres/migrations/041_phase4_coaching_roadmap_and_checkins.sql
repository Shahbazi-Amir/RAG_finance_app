BEGIN;

CREATE TABLE coach_l1.coaching_roadmap_items (
    id uuid PRIMARY KEY,
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    item_key text NOT NULL,
    bucket text NOT NULL CHECK (bucket IN ('emergency', 'medium_term', 'long_term', 'learning')),
    title text NOT NULL,
    rationale text NOT NULL,
    priority_rank integer NOT NULL CHECK (priority_rank > 0),
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed', 'dismissed')),
    horizon_label text NOT NULL,
    linked_action_id text,
    linked_course_code text,
    linked_lesson_code text,
    linked_worksheet_code text,
    source_goal_ref text,
    rule_version text NOT NULL,
    is_current boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (owner_id, item_key),
    FOREIGN KEY (owner_id, linked_action_id) REFERENCES coach_l1.action_tasks(user_id, id)
        ON DELETE SET NULL (linked_action_id)
);

CREATE TABLE coach_l1.coaching_checkins (
    id uuid PRIMARY KEY,
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    health_score integer CHECK (health_score BETWEEN 0 AND 100),
    competency_step text,
    emergency_months double precision CHECK (emergency_months >= 0),
    debt_ratio double precision CHECK (debt_ratio >= 0),
    completed_actions_count integer NOT NULL CHECK (completed_actions_count >= 0),
    open_actions_count integer NOT NULL CHECK (open_actions_count >= 0),
    score_delta integer,
    next_best_action_json jsonb NOT NULL,
    missing_signals_json jsonb NOT NULL CHECK (jsonb_typeof(missing_signals_json) = 'array'),
    summary_text text NOT NULL,
    receipt_json jsonb NOT NULL CHECK (jsonb_typeof(receipt_json) = 'object'),
    evidence_key text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX coaching_checkins_latest ON coach_l1.coaching_checkins(owner_id, created_at DESC, id DESC);

ALTER TABLE coach_l1.coaching_roadmap_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.coaching_roadmap_items FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON coach_l1.coaching_roadmap_items TO history_app
    USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
    WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));

ALTER TABLE coach_l1.coaching_checkins ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.coaching_checkins FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON coach_l1.coaching_checkins TO history_app
    USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
    WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));

GRANT SELECT, INSERT, UPDATE ON coach_l1.coaching_roadmap_items TO history_app;
GRANT SELECT, INSERT, UPDATE ON coach_l1.coaching_checkins TO history_app;

COMMIT;
