BEGIN;

CREATE SCHEMA IF NOT EXISTS coach_l1;
GRANT USAGE ON SCHEMA coach_l1 TO history_app;

CREATE TABLE IF NOT EXISTS coach_l1.financial_snapshots (
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    id bigint GENERATED ALWAYS AS IDENTITY,
    monthly_income_toman bigint NOT NULL CHECK (monthly_income_toman >= 0),
    monthly_expenses_toman bigint NOT NULL CHECK (monthly_expenses_toman >= 0),
    monthly_installments_toman bigint NOT NULL CHECK (monthly_installments_toman >= 0),
    emergency_fund_toman bigint NOT NULL CHECK (emergency_fund_toman >= 0),
    currency_input_unit text NOT NULL CHECK (currency_input_unit IN ('rial', 'toman')),
    formula_version text NOT NULL CHECK (char_length(formula_version) BETWEEN 1 AND 64),
    computed_metrics jsonb NOT NULL CHECK (jsonb_typeof(computed_metrics) = 'object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (owner_id, id)
);

ALTER TABLE coach_l1.financial_snapshots ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.financial_snapshots FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS owner_only ON coach_l1.financial_snapshots;
CREATE POLICY owner_only ON coach_l1.financial_snapshots TO history_app
    USING (owner_id = NULLIF(current_setting('app.owner_id',true),''))
    WITH CHECK (owner_id = NULLIF(current_setting('app.owner_id',true),''));
GRANT SELECT, INSERT ON coach_l1.financial_snapshots TO history_app;

COMMIT;
