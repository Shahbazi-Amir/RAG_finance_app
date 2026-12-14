BEGIN;

CREATE TABLE coach_l1.financial_events (
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    source text NOT NULL CHECK (source IN ('chat', 'sms')),
    idempotency_key text NOT NULL CHECK (idempotency_key ~ '^[A-Za-z0-9_-]{1,128}$'),
    kind text NOT NULL CHECK (kind IN (
        'monthly_income', 'monthly_expenses', 'monthly_installments',
        'emergency_fund', 'reserve_deposit', 'credit', 'debit', 'onboarding'
    )),
    amount_toman bigint NOT NULL CHECK (amount_toman >= 0),
    snapshot_id bigint,
    request_digest text CHECK (request_digest ~ '^[a-f0-9]{64}$'),
    result jsonb NOT NULL CHECK (jsonb_typeof(result) = 'object'),
    created_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    PRIMARY KEY (owner_id, source, idempotency_key),
    FOREIGN KEY (owner_id, snapshot_id) REFERENCES coach_l1.financial_snapshots(owner_id, id) ON DELETE CASCADE
);

ALTER TABLE coach_l1.financial_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.financial_events FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON coach_l1.financial_events TO history_app
  USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
  WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));

GRANT SELECT, INSERT ON coach_l1.financial_events TO history_app;

COMMIT;
