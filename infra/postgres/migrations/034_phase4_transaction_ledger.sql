BEGIN;

CREATE TABLE coach_l1.transaction_ledger (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    source text NOT NULL CHECK (source IN ('manual', 'tabular_import', 'sms_paste')),
    direction text NOT NULL CHECK (direction IN ('income', 'expense')),
    amount_toman bigint NOT NULL CHECK (amount_toman > 0),
    category text NOT NULL CHECK (char_length(category) BETWEEN 1 AND 100),
    occurred_at timestamptz NOT NULL,
    description text NOT NULL CHECK (char_length(description) <= 250),
    account text CHECK (char_length(account) BETWEEN 1 AND 120),
    dedup_fingerprint text NOT NULL CHECK (dedup_fingerprint ~ '^[0-9a-f]{64}$'),
    UNIQUE (owner_id, dedup_fingerprint)
);

CREATE INDEX transaction_ledger_owner_date_idx
    ON coach_l1.transaction_ledger (owner_id, occurred_at DESC, id DESC);

ALTER TABLE coach_l1.transaction_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.transaction_ledger FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON coach_l1.transaction_ledger TO history_app
    USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
    WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));

GRANT SELECT, INSERT, DELETE ON coach_l1.transaction_ledger TO history_app;
GRANT UPDATE (direction, amount_toman, category, occurred_at, description, account, dedup_fingerprint)
    ON coach_l1.transaction_ledger TO history_app;

COMMIT;
