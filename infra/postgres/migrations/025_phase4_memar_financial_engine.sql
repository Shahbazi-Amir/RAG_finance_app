BEGIN;

ALTER TABLE coach_l1.financial_snapshots
    ADD COLUMN IF NOT EXISTS emergency_fund_balance bigint NOT NULL DEFAULT 0 CHECK (emergency_fund_balance >= 0),
    ADD COLUMN IF NOT EXISTS savings_fund_balance bigint NOT NULL DEFAULT 0 CHECK (savings_fund_balance >= 0),
    ADD COLUMN IF NOT EXISTS giving_fund_balance bigint NOT NULL DEFAULT 0 CHECK (giving_fund_balance >= 0),
    ADD COLUMN IF NOT EXISTS emergency_months_target integer NOT NULL DEFAULT 6 CHECK (emergency_months_target BETWEEN 3 AND 9),
    ADD COLUMN IF NOT EXISTS funds_meta_json jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(funds_meta_json) = 'object'),
    ADD COLUMN IF NOT EXISTS monthly_needs_amount bigint NOT NULL DEFAULT 0 CHECK (monthly_needs_amount >= 0),
    ADD COLUMN IF NOT EXISTS monthly_wants_amount bigint NOT NULL DEFAULT 0 CHECK (monthly_wants_amount >= 0),
    ADD COLUMN IF NOT EXISTS monthly_housing_rent bigint NOT NULL DEFAULT 0 CHECK (monthly_housing_rent >= 0),
    ADD COLUMN IF NOT EXISTS cash_items_json jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(cash_items_json) = 'array'),
    ADD COLUMN IF NOT EXISTS assets_json jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(assets_json) = 'array'),
    ADD COLUMN IF NOT EXISTS debts_json jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(debts_json) = 'array'),
    ADD COLUMN IF NOT EXISTS memar_details_set boolean NOT NULL DEFAULT false;

CREATE OR REPLACE FUNCTION coach_l1.carry_memar_snapshot()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE prior coach_l1.financial_snapshots;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(NEW.owner_id,25));
    IF NEW.memar_details_set THEN RETURN NEW; END IF;
    SELECT * INTO prior FROM coach_l1.financial_snapshots WHERE owner_id=NEW.owner_id ORDER BY id DESC LIMIT 1;
    NEW.emergency_fund_balance := NEW.emergency_fund_toman;
    IF prior.memar_details_set THEN
        NEW.savings_fund_balance := prior.savings_fund_balance;
        NEW.giving_fund_balance := prior.giving_fund_balance;
        NEW.emergency_months_target := prior.emergency_months_target;
        NEW.funds_meta_json := prior.funds_meta_json;
        NEW.monthly_needs_amount := prior.monthly_needs_amount;
        NEW.monthly_wants_amount := prior.monthly_wants_amount;
        NEW.monthly_housing_rent := prior.monthly_housing_rent;
        NEW.cash_items_json := prior.cash_items_json;
        NEW.assets_json := prior.assets_json;
        NEW.debts_json := prior.debts_json;
        NEW.memar_details_set := true;
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS carry_memar_snapshot ON coach_l1.financial_snapshots;
CREATE TRIGGER carry_memar_snapshot BEFORE INSERT ON coach_l1.financial_snapshots
    FOR EACH ROW EXECUTE FUNCTION coach_l1.carry_memar_snapshot();

CREATE TABLE IF NOT EXISTS coach_l1.user_worksheets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    worksheet_type text NOT NULL CHECK (worksheet_type IN
        ('purchase_filter','investment_charter','risk_insurance_checklist','money_beliefs')),
    title text NOT NULL CHECK (char_length(btrim(title)) BETWEEN 1 AND 160),
    payload_json jsonb NOT NULL CHECK (jsonb_typeof(payload_json)='object'),
    computed_summary_json jsonb NOT NULL CHECK (jsonb_typeof(computed_summary_json)='object'),
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','completed')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS user_worksheets_owner_idx ON coach_l1.user_worksheets(user_id,updated_at DESC,id);
CREATE INDEX IF NOT EXISTS user_worksheets_type_idx ON coach_l1.user_worksheets(user_id,worksheet_type,updated_at DESC,id);
ALTER TABLE coach_l1.user_worksheets ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.user_worksheets FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS owner_only ON coach_l1.user_worksheets;
CREATE POLICY owner_only ON coach_l1.user_worksheets TO history_app
    USING (user_id=NULLIF(current_setting('app.owner_id',true),''))
    WITH CHECK (user_id=NULLIF(current_setting('app.owner_id',true),''));
GRANT SELECT, INSERT ON coach_l1.user_worksheets TO history_app;
GRANT UPDATE (title,payload_json,computed_summary_json,status,updated_at) ON coach_l1.user_worksheets TO history_app;
DO $$
BEGIN
    EXECUTE 'DROP POLICY IF EXISTS worksheet_review_read ON coach_l1.user_worksheets';
    EXECUTE format('CREATE POLICY worksheet_review_read ON coach_l1.user_worksheets FOR SELECT TO %I USING (true)',
                   current_user);
END;
$$;

ALTER TABLE coach_l1.system_settings DROP CONSTRAINT IF EXISTS system_settings_check;
ALTER TABLE coach_l1.system_settings ADD CONSTRAINT system_settings_check CHECK (CASE
    WHEN key='threshold_version' THEN jsonb_typeof(value_json)='string'
    WHEN key='knowledge_sources' THEN jsonb_typeof(value_json)='object'
    WHEN key='review_auto_escalate_narrative_assessments' THEN jsonb_typeof(value_json)='boolean'
    WHEN key IN ('review_auto_escalate_debt_ratio_pct','memar_emergency_rate_pct','memar_savings_rate_initial_pct',
        'memar_savings_rate_post_emergency_pct','memar_giving_rate_pct','memar_housing_debt_cap_pct',
        'memar_opportunity_cost_annual_rate_pct','memar_emergency_months_min','memar_emergency_months_max',
        'memar_emergency_months_default') THEN CASE WHEN jsonb_typeof(value_json)='number'
        THEN (value_json #>> '{}')::numeric BETWEEN
            (CASE WHEN key LIKE 'memar_emergency_months_%' THEN 3 ELSE 0 END) AND
            (CASE WHEN key LIKE 'memar_emergency_months_%' THEN 9 ELSE 100 END)
            AND trunc((value_json #>> '{}')::numeric)=(value_json #>> '{}')::numeric ELSE false END
    ELSE false END);

INSERT INTO coach_l1.system_settings (key,value_json) VALUES
    ('memar_emergency_rate_pct','10'), ('memar_savings_rate_initial_pct','5'),
    ('memar_savings_rate_post_emergency_pct','15'), ('memar_giving_rate_pct','5'),
    ('memar_emergency_months_min','3'), ('memar_emergency_months_max','9'),
    ('memar_emergency_months_default','6'), ('memar_housing_debt_cap_pct','50'),
    ('memar_opportunity_cost_annual_rate_pct','30')
ON CONFLICT (key) DO NOTHING;

ALTER TABLE coach_l1.audit_logs ALTER COLUMN review_request_id DROP NOT NULL;
ALTER TABLE coach_l1.audit_logs ADD COLUMN IF NOT EXISTS details_json jsonb NOT NULL DEFAULT '{}';
ALTER TABLE coach_l1.audit_logs DROP CONSTRAINT IF EXISTS audit_logs_action_check;
ALTER TABLE coach_l1.audit_logs ADD CONSTRAINT audit_logs_action_check CHECK (
    (action='memar_settings_changed' AND review_request_id IS NULL) OR
    (review_request_id IS NOT NULL AND action IN ('requested','auto_referred','consent_granted','consent_revoked',
                                                 'claimed','approved','needs_clarification'))
);

CREATE OR REPLACE FUNCTION coach_l1.memar_rules()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT COALESCE(jsonb_object_agg(key,value_json),'{}') FROM coach_l1.system_settings WHERE left(key,6)='memar_';
$$;
REVOKE ALL ON FUNCTION coach_l1.memar_rules() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.memar_rules() TO history_app;

CREATE OR REPLACE FUNCTION coach_l1.coach_admin_settings(changes jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor text := NULLIF(current_setting('app.owner_id',true),'');
    rules jsonb;
    changes_to_memar jsonb;
BEGIN
    IF NOT coach_l1.is_coach_admin() THEN RETURN NULL; END IF;
    IF changes IS NOT NULL THEN
        PERFORM pg_advisory_xact_lock(25,1);
        SELECT jsonb_object_agg(c.key,c.value) INTO changes_to_memar
        FROM jsonb_each(changes) c LEFT JOIN coach_l1.system_settings s ON s.key=c.key
        WHERE left(c.key,6)='memar_' AND s.value_json IS DISTINCT FROM c.value;
        INSERT INTO coach_l1.system_settings (key,value_json,updated_by)
        SELECT key,value,actor FROM jsonb_each(changes)
        ON CONFLICT (key) DO UPDATE SET value_json=EXCLUDED.value_json,updated_by=EXCLUDED.updated_by,
            updated_at=clock_timestamp();
        rules := coach_l1.memar_rules();
        IF (rules->>'memar_emergency_months_default')::int NOT BETWEEN
           (rules->>'memar_emergency_months_min')::int AND (rules->>'memar_emergency_months_max')::int THEN
            RAISE EXCEPTION 'Invalid Memar emergency months' USING ERRCODE='23514';
        END IF;
        IF changes_to_memar IS NOT NULL THEN
            INSERT INTO coach_l1.audit_logs(owner_id,action,details_json)
            VALUES (actor,'memar_settings_changed',changes_to_memar);
        END IF;
    END IF;
    RETURN COALESCE((SELECT jsonb_object_agg(key,value_json) FROM coach_l1.system_settings),'{}'::jsonb);
END;
$$;

CREATE OR REPLACE FUNCTION coach_l1.review_user(operation text, code text, input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    item coach_l1.specialist_review_requests;
    snapshot coach_l1.financial_snapshots;
    worksheet coach_l1.user_worksheets;
    attempt coach_l1.assessment_attempts;
    definition coach_l1.assessment_versions;
    kind text := input->>'source_type';
    source text := '';
    safe_data jsonb := '{}';
    granted boolean;
BEGIN
    IF actor IS NULL THEN RETURN NULL; END IF;
    IF operation='list' THEN
        RETURN (SELECT COALESCE(jsonb_agg(coach_l1.review_card(r) || jsonb_build_object(
            'verified_by_specialist', r.status='approved',
            'final_specialist_response', CASE WHEN r.status='approved' THEN r.final_specialist_response END,
            'clarification', CASE WHEN r.status='needs_clarification' THEN r.final_specialist_response END
        ) ORDER BY r.created_at DESC,r.id DESC),'[]') FROM coach_l1.specialist_review_requests r WHERE r.user_id=actor);
    END IF;
    IF operation='request' THEN
        IF kind='profile_risk' THEN
            SELECT * INTO snapshot FROM coach_l1.financial_snapshots
            WHERE owner_id=actor AND (input->>'source_id' IS NULL OR id::text=input->>'source_id')
            ORDER BY id DESC LIMIT 1;
            IF NOT FOUND THEN RETURN NULL; END IF;
            source := snapshot.id::text;
            safe_data := coach_l1.review_profile_data(snapshot);
        ELSIF kind='worksheet' THEN
            SELECT * INTO worksheet FROM coach_l1.user_worksheets
            WHERE user_id=actor AND id::text=input->>'source_id';
            IF NOT FOUND THEN RETURN NULL; END IF;
            source := worksheet.id::text;
            -- Do not copy worksheet titles, narrative answers, names or account labels.
            safe_data := jsonb_strip_nulls(jsonb_build_object('worksheet_type',worksheet.worksheet_type,
                'worksheet_status',worksheet.status,'narrative_present',worksheet.worksheet_type<>'purchase_filter',
                'amount',CASE WHEN worksheet.worksheet_type='purchase_filter' THEN worksheet.payload_json->'amount' END,
                'recommendation',worksheet.computed_summary_json->'recommendation',
                'item_count',worksheet.computed_summary_json->'item_count',
                'completed_steps',worksheet.computed_summary_json->'completed_steps',
                'uninsured_count',worksheet.computed_summary_json->'uninsured_count'));
        ELSIF kind='assessment' THEN
            SELECT * INTO attempt FROM coach_l1.assessment_attempts a WHERE a.user_id=actor AND a.status='submitted'
              AND EXISTS (SELECT 1 FROM coach_l1.assessment_versions v WHERE v.id=a.version_id
                          AND (input->>'source_id' IS NULL OR v.version_code=input->>'source_id'))
              ORDER BY a.submitted_at DESC,a.version_id DESC LIMIT 1;
            IF NOT FOUND THEN RETURN NULL; END IF;
            SELECT * INTO definition FROM coach_l1.assessment_versions WHERE id=attempt.version_id;
            source := attempt.version_id::text;
            safe_data := coach_l1.review_assessment_data(attempt,definition);
        ELSIF kind IS DISTINCT FROM 'manual_request' THEN
            RETURN NULL;
        END IF;
        item := coach_l1.review_enqueue(actor,kind,source,'manual','normal',safe_data);
        -- Synchronize optional consent with decisions on an existing case.
        SELECT * INTO item FROM coach_l1.specialist_review_requests r WHERE r.id=item.id FOR UPDATE;
    ELSIF operation='consent' THEN
        SELECT * INTO item FROM coach_l1.specialist_review_requests
        WHERE case_code=code AND user_id=actor FOR UPDATE;
    ELSE
        RETURN NULL;
    END IF;
    IF item.id IS NULL THEN RETURN NULL; END IF;
    IF input ? 'granted' THEN
        granted := (input->>'granted')::boolean;
        UPDATE coach_l1.specialist_review_requests SET identity_consent_granted=granted,
            contact_identity_json=CASE WHEN granted THEN COALESCE(input->'contact_identity',item.contact_identity_json) END,
            contact_names_for_redaction=CASE
                WHEN granted AND input->'contact_identity'->>'name' IS NOT NULL
                  AND NOT (input->'contact_identity'->>'name'=ANY(item.contact_names_for_redaction))
                THEN array_append(item.contact_names_for_redaction,input->'contact_identity'->>'name')
                ELSE item.contact_names_for_redaction END,
            updated_at=clock_timestamp()
        WHERE id=item.id RETURNING * INTO item;
        INSERT INTO coach_l1.audit_logs(owner_id,review_request_id,action)
        VALUES (actor,item.id,CASE WHEN granted THEN 'consent_granted' ELSE 'consent_revoked' END);
    END IF;
    RETURN coach_l1.review_card(item);
END;
$$;

COMMIT;
