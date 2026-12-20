BEGIN;

CREATE TABLE coach_l1.qualitative_profiles (
    owner_id text PRIMARY KEY REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    occupation text CHECK (char_length(occupation) <= 160),
    income_stability text CHECK (char_length(income_stability) <= 80),
    family_status text CHECK (char_length(family_status) <= 80),
    dependents_count integer CHECK (dependents_count BETWEEN 0 AND 100),
    housing_status text CHECK (char_length(housing_status) <= 80),
    primary_concern text CHECK (char_length(primary_concern) <= 300),
    goals_json jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(goals_json) = 'array' AND jsonb_array_length(goals_json) <= 50),
    constraints_json jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(constraints_json) = 'array' AND jsonb_array_length(constraints_json) <= 50),
    provenance_json jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(provenance_json) = 'object'),
    revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE coach_l1.qualitative_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.qualitative_profiles FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON coach_l1.qualitative_profiles TO history_app
    USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
    WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));
GRANT SELECT, INSERT, UPDATE, DELETE ON coach_l1.qualitative_profiles TO history_app;
-- Existing explicit preferences are preserved, including opt-outs.
ALTER TABLE coach_l1.chat_preferences ALTER COLUMN profile_enabled SET DEFAULT true;
ALTER TABLE coach_l1.chat_preferences ALTER COLUMN documents_enabled SET DEFAULT false;
-- The consultation SECURITY DEFINER reads only the actor's snapshot, even
-- when migrations are owned by a non-superuser subject to FORCE RLS.
CREATE POLICY consultation_memory_read ON coach_l1.qualitative_profiles FOR SELECT TO CURRENT_USER
    USING (owner_id = nullif(current_setting('app.owner_id', true), ''));
CREATE POLICY consultation_preferences_read ON coach_l1.chat_preferences FOR SELECT TO CURRENT_USER
    USING (owner_id = nullif(current_setting('app.owner_id', true), ''));

CREATE OR REPLACE FUNCTION coach_l1.consultation_request(input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    snapshot coach_l1.financial_snapshots;
    item coach_l1.specialist_review_requests;
    dossier jsonb;
BEGIN
    IF actor IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
    IF jsonb_typeof(input) <> 'object' OR COALESCE(input->>'key','') !~ '^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$'
       OR COALESCE(char_length(btrim(input->>'question')),0) NOT BETWEEN 1 AND 2000
       OR COALESCE(char_length(btrim(input->>'concern')),0) NOT BETWEEN 1 AND 500 THEN
        RETURN '{"error":"invalid"}';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(actor || ':' || (input->>'key'),36));
    SELECT * INTO item FROM coach_l1.specialist_review_requests
    WHERE user_id=actor AND source_type='manual_request' AND source_id=input->>'key';
    IF FOUND THEN
        IF NOT EXISTS (SELECT 1 FROM coach_l1.consultation_packages
                       WHERE review_id=item.id AND package->>'question'=input->>'question'
                         AND package->>'concern'=input->>'concern') THEN
            RETURN '{"error":"conflict"}';
        END IF;
        RETURN coach_l1.review_card(item);
    END IF;
    SELECT * INTO snapshot FROM coach_l1.financial_snapshots WHERE owner_id=actor ORDER BY id DESC LIMIT 1;
    IF NOT FOUND THEN
        RETURN '{"error":"profile_incomplete","missing_fields":["monthly_income_toman","monthly_expenses_toman","monthly_installments_toman","emergency_fund_toman"]}';
    END IF;
    dossier := jsonb_build_object('question',input->>'question','concern',input->>'concern',
        'financial_status',coach_l1.review_profile_data(snapshot),
        'assessments',(SELECT COALESCE(jsonb_agg(to_jsonb(a) ORDER BY a.pack_code),'[]'::jsonb)
           FROM (SELECT DISTINCT ON (v.pack_code) v.pack_code,v.version_code,
                        a.computed_result_json AS result,a.submitted_at
                 FROM coach_l1.assessment_attempts a JOIN coach_l1.assessment_versions v ON v.id=a.version_id
                 WHERE a.user_id=actor AND a.status='submitted'
                 ORDER BY v.pack_code,a.submitted_at DESC,a.version_id DESC) a));
    IF COALESCE((SELECT profile_enabled FROM coach_l1.chat_preferences WHERE owner_id=actor), true) THEN
        dossier := dossier || jsonb_build_object('qualitative_profile', COALESCE((
            SELECT jsonb_strip_nulls(to_jsonb(q) - ARRAY['owner_id','provenance_json','revision','updated_at'])
            FROM coach_l1.qualitative_profiles q WHERE q.owner_id=actor), '{}'::jsonb));
    END IF;
    item := coach_l1.review_enqueue(actor,'manual_request',input->>'key','manual','normal',
                                    coach_l1.review_profile_data(snapshot));
    INSERT INTO coach_l1.consultation_packages(review_id,owner_id,package)
    VALUES (item.id,actor,dossier);
    RETURN coach_l1.review_card(item);
END;
$$;

COMMIT;
