BEGIN;

CREATE TABLE coach_l1.coach_turn_receipts (
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    idempotency_key text NOT NULL CHECK (idempotency_key ~ '^[A-Za-z0-9_-]{1,128}$'),
    request_digest text NOT NULL CHECK (request_digest ~ '^[a-f0-9]{64}$'),
    question text NOT NULL CHECK (length(btrim(question)) BETWEEN 1 AND 2000),
    result jsonb NOT NULL CHECK (jsonb_typeof(result) IN ('object', 'null')),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (owner_id, idempotency_key)
);

ALTER TABLE coach_l1.coach_turn_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.coach_turn_receipts FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON coach_l1.coach_turn_receipts TO history_app
  USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
  WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));

GRANT SELECT, INSERT ON coach_l1.coach_turn_receipts TO history_app;

COMMIT;
