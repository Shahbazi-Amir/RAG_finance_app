BEGIN;

CREATE TABLE IF NOT EXISTS coach_l1.uploaded_documents (
    id uuid PRIMARY KEY,
    user_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    original_filename text NOT NULL CHECK (char_length(original_filename) BETWEEN 1 AND 200),
    source_kind text NOT NULL CHECK (source_kind IN ('excel','csv','image','pdf')),
    mime_type text NOT NULL,
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    sha256_hex text NOT NULL CHECK (sha256_hex ~ '^[0-9a-f]{64}$'),
    storage_rel_path text NOT NULL,
    exif_stripped boolean NOT NULL DEFAULT false,
    extraction_method text NOT NULL CHECK (extraction_method IN
        ('deterministic_excel','deterministic_csv','pdf_text','vision_llm','manual_fallback')),
    status text NOT NULL DEFAULT 'uploaded' CHECK (status IN ('uploaded','staged','confirmed','discarded','failed')),
    error_message text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id,user_id)
);
CREATE INDEX IF NOT EXISTS uploaded_documents_owner_idx ON coach_l1.uploaded_documents(user_id,created_at DESC,id);
CREATE TABLE IF NOT EXISTS coach_l1.extraction_drafts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id uuid NOT NULL UNIQUE,
    user_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    target_type text NOT NULL CHECK (target_type IN ('financial_snapshot','worksheet','specialist_review','chat_context')),
    extracted_payload_json jsonb NOT NULL CHECK (jsonb_typeof(extracted_payload_json)='object'),
    edited_payload_json jsonb CHECK (jsonb_typeof(edited_payload_json)='object'),
    warnings_json jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(warnings_json)='array'),
    confidence_meta_json jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(confidence_meta_json)='object'),
    status text NOT NULL DEFAULT 'staged' CHECK (status IN ('staged','confirmed','discarded')),
    confirmed_at timestamptz,
    committed_ref_json jsonb,
    revision integer NOT NULL DEFAULT 1 CHECK (revision > 0),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (document_id,user_id) REFERENCES coach_l1.uploaded_documents(id,user_id) ON DELETE CASCADE,
    CHECK ((status='confirmed')=(confirmed_at IS NOT NULL AND committed_ref_json IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS extraction_drafts_chat_idx ON coach_l1.extraction_drafts(user_id,confirmed_at DESC,id)
    WHERE status='confirmed' AND target_type='chat_context';

DO $$
DECLARE relation regclass;
BEGIN
    FOREACH relation IN ARRAY ARRAY['coach_l1.uploaded_documents'::regclass,'coach_l1.extraction_drafts'::regclass] LOOP
        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY',relation);
        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY',relation);
        EXECUTE format('DROP POLICY IF EXISTS owner_only ON %s',relation);
        EXECUTE format('CREATE POLICY owner_only ON %s TO history_app
            USING (user_id=NULLIF(current_setting(''app.owner_id'',true),''''))
            WITH CHECK (user_id=NULLIF(current_setting(''app.owner_id'',true),''''))',relation);
    END LOOP;
END;
$$;

GRANT SELECT, INSERT, DELETE ON coach_l1.uploaded_documents TO history_app;
GRANT UPDATE (status,error_message,updated_at) ON coach_l1.uploaded_documents TO history_app;
GRANT SELECT, INSERT ON coach_l1.extraction_drafts TO history_app;
GRANT UPDATE (edited_payload_json,target_type,status,confirmed_at,committed_ref_json,updated_at,revision)
    ON coach_l1.extraction_drafts TO history_app;

ALTER TABLE coach_l1.system_settings DROP CONSTRAINT IF EXISTS upload_settings_check;
ALTER TABLE coach_l1.system_settings ADD CONSTRAINT upload_settings_check CHECK (CASE key
    WHEN 'upload_max_size_mb' THEN CASE WHEN jsonb_typeof(value_json)='number'
        THEN (value_json #>> '{}')::numeric BETWEEN 1 AND 10
             AND trunc((value_json #>> '{}')::numeric)=(value_json #>> '{}')::numeric ELSE false END
    WHEN 'vision_extraction_enabled' THEN jsonb_typeof(value_json)='boolean'
    ELSE true END);

CREATE OR REPLACE FUNCTION coach_l1.upload_settings()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT COALESCE(jsonb_object_agg(key,value_json),'{}') FROM coach_l1.system_settings
    WHERE key IN ('upload_max_size_mb','vision_extraction_enabled');
$$;
REVOKE ALL ON FUNCTION coach_l1.upload_settings() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.upload_settings() TO history_app;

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
    WHEN key IN ('upload_max_size_mb','vision_extraction_enabled') THEN true
    ELSE false END);
INSERT INTO coach_l1.system_settings(key,value_json) VALUES
    ('upload_max_size_mb','10'), ('vision_extraction_enabled','false')
ON CONFLICT (key) DO NOTHING;

-- Only a finalized draft can enter the specialist queue.
CREATE OR REPLACE FUNCTION coach_l1.confirm_document_review(draft_id uuid)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    caller text := NULLIF(current_setting('app.owner_id',true),'');
    draft coach_l1.extraction_drafts;
    payload jsonb;
    safe_data jsonb;
    item coach_l1.specialist_review_requests;
BEGIN
    SELECT * INTO draft FROM coach_l1.extraction_drafts
    WHERE id=draft_id AND user_id=caller AND target_type='specialist_review' AND status='confirmed';
    IF NOT FOUND THEN RETURN NULL; END IF;
    payload := COALESCE(draft.edited_payload_json,draft.extracted_payload_json);
    SELECT COALESCE(jsonb_object_agg(metric.key,metric.value::numeric),'{}') INTO safe_data
    FROM jsonb_each_text(COALESCE(payload->'profile','{}')) metric
    WHERE metric.key IN ('monthly_income','monthly_expenses','monthly_installments','monthly_housing_rent')
      AND metric.value ~ '^[0-9]{1,19}$';
    safe_data := jsonb_build_object('monthly_income_toman',safe_data->'monthly_income',
        'monthly_expenses_toman',safe_data->'monthly_expenses',
        'monthly_installments_toman',safe_data->'monthly_installments',
        'document_import',true,'item_count',jsonb_array_length(COALESCE(payload->'transactions','[]')));
    item := coach_l1.review_enqueue(caller,'manual_request','document:'||draft.id::text,'manual','normal',
                                    jsonb_strip_nulls(safe_data));
    RETURN item.case_code;
END;
$$;

DROP POLICY IF EXISTS document_confirm_read ON coach_l1.extraction_drafts;
DO $$
BEGIN
    EXECUTE format($policy$CREATE POLICY document_confirm_read ON coach_l1.extraction_drafts FOR SELECT TO %I
                    USING (user_id=NULLIF(current_setting('app.owner_id',true),''))$policy$,current_user);
END;
$$;
REVOKE ALL ON FUNCTION coach_l1.confirm_document_review(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.confirm_document_review(uuid) TO history_app;

COMMIT;
