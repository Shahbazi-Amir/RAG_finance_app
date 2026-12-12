BEGIN;

ALTER TABLE coach_l1.organization_members DROP CONSTRAINT IF EXISTS organization_members_role_check;
ALTER TABLE coach_l1.organization_members ADD CONSTRAINT organization_members_role_check
    CHECK (role IN ('member','user','hr_viewer','specialist','admin'));

CREATE TABLE IF NOT EXISTS coach_l1.specialist_review_requests (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    case_code text NOT NULL UNIQUE DEFAULT ('CASE-' || upper(replace(gen_random_uuid()::text,'-',''))),
    user_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    org_id bigint REFERENCES coach_l1.organizations(id) ON DELETE SET NULL,
    source_type text NOT NULL CHECK (source_type IN ('assessment','profile_risk','worksheet','manual_request')),
    source_id text NOT NULL DEFAULT '',
    trigger_reason text NOT NULL CHECK (trigger_reason IN ('narrative','debt_ratio','manual')),
    priority text NOT NULL DEFAULT 'normal' CHECK (priority IN ('normal','high','urgent')),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','in_review','approved','needs_clarification','closed')),
    anonymized_payload_json jsonb NOT NULL,
    ai_draft_analysis jsonb NOT NULL,
    identity_consent_granted boolean NOT NULL DEFAULT false,
    contact_identity_json jsonb,
    contact_names_for_redaction text[] NOT NULL DEFAULT ARRAY[]::text[],
    assigned_specialist_id text REFERENCES auth_l1.owners(owner_id) ON DELETE SET NULL,
    final_specialist_response text,
    reviewed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (user_id, source_type, source_id),
    CHECK (identity_consent_granted OR contact_identity_json IS NULL)
);
CREATE INDEX IF NOT EXISTS specialist_review_queue_idx
    ON coach_l1.specialist_review_requests (status, priority, created_at, id);
CREATE INDEX IF NOT EXISTS specialist_review_owner_idx
    ON coach_l1.specialist_review_requests (user_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS coach_l1.specialist_review_notes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    review_request_id bigint NOT NULL REFERENCES coach_l1.specialist_review_requests(id) ON DELETE CASCADE,
    author_user_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    author_role text NOT NULL CHECK (author_role IN ('specialist','admin')),
    visibility text NOT NULL CHECK (visibility IN ('internal_specialist','user_visible')),
    body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 2000),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS specialist_review_notes_case_idx
    ON coach_l1.specialist_review_notes (review_request_id, id);

CREATE TABLE IF NOT EXISTS coach_l1.audit_logs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    review_request_id bigint NOT NULL REFERENCES coach_l1.specialist_review_requests(id) ON DELETE CASCADE,
    action text NOT NULL CHECK (action IN ('requested','auto_referred','consent_granted','consent_revoked',
                                          'claimed','approved','needs_clarification')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Raw identifiers and consent data are accessible only to the scoped SQL entry points.
DO $$
DECLARE relation regclass;
BEGIN
    FOREACH relation IN ARRAY ARRAY[
        'coach_l1.specialist_review_requests'::regclass, 'coach_l1.specialist_review_notes'::regclass,
        'coach_l1.audit_logs'::regclass
    ] LOOP
        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', relation);
        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', relation);
        EXECUTE format('REVOKE ALL ON %s FROM PUBLIC, history_app', relation);
        EXECUTE format('DROP POLICY IF EXISTS specialist_review_management ON %s', relation);
        EXECUTE format('CREATE POLICY specialist_review_management ON %s TO %I USING (true) WITH CHECK (true)',
                       relation, current_user);
    END LOOP;
END;
$$;

ALTER TABLE coach_l1.system_settings DROP CONSTRAINT IF EXISTS system_settings_key_check;
ALTER TABLE coach_l1.system_settings DROP CONSTRAINT IF EXISTS system_settings_check;
ALTER TABLE coach_l1.system_settings ADD CONSTRAINT system_settings_check CHECK (CASE key
    WHEN 'threshold_version' THEN jsonb_typeof(value_json) = 'string'
    WHEN 'knowledge_sources' THEN jsonb_typeof(value_json) = 'object'
    WHEN 'review_auto_escalate_debt_ratio_pct' THEN CASE WHEN jsonb_typeof(value_json) = 'number'
        THEN (value_json #>> '{}')::numeric BETWEEN 0 AND 100
             AND trunc((value_json #>> '{}')::numeric) = (value_json #>> '{}')::numeric ELSE false END
    WHEN 'review_auto_escalate_narrative_assessments' THEN jsonb_typeof(value_json) = 'boolean'
    ELSE false END);

INSERT INTO coach_l1.system_settings (key,value_json) VALUES
    ('review_auto_escalate_debt_ratio_pct','50'),
    ('review_auto_escalate_narrative_assessments','true')
ON CONFLICT (key) DO NOTHING;

CREATE OR REPLACE FUNCTION coach_l1.is_coach_specialist()
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT EXISTS (SELECT 1 FROM coach_l1.organization_members
        WHERE user_id = NULLIF(current_setting('app.owner_id',true),'') AND is_active AND role = 'specialist');
$$;

CREATE OR REPLACE FUNCTION coach_l1.coach_access()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT jsonb_build_object(
        'admin', coach_l1.is_coach_admin(),
        'specialist', coach_l1.is_coach_specialist(),
        'organizations', COALESCE((
            SELECT jsonb_agg(jsonb_build_object('slug', o.slug, 'name', o.name) ORDER BY o.slug)
            FROM coach_l1.organization_members m JOIN coach_l1.organizations o ON o.id = m.org_id
            WHERE m.user_id = NULLIF(current_setting('app.owner_id',true),'')
              AND m.is_active AND m.role IN ('hr_viewer','admin')
        ), '[]'::jsonb)
    ) - CASE WHEN coach_l1.is_coach_specialist() THEN '' ELSE 'specialist' END;
$$;

CREATE OR REPLACE FUNCTION coach_l1.review_profile_data(snapshot coach_l1.financial_snapshots)
RETURNS jsonb LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
    SELECT jsonb_strip_nulls(jsonb_build_object(
        'monthly_income_toman', snapshot.monthly_income_toman,
        'monthly_expenses_toman', snapshot.monthly_expenses_toman,
        'monthly_installments_toman', snapshot.monthly_installments_toman,
        'emergency_fund_toman', snapshot.emergency_fund_toman,
        'debt_to_income', CASE WHEN jsonb_typeof(snapshot.computed_metrics->'dti') = 'number'
                               THEN snapshot.computed_metrics->'dti' END
    ));
$$;

CREATE OR REPLACE FUNCTION coach_l1.review_assessment_data(
    attempt coach_l1.assessment_attempts, definition coach_l1.assessment_versions
)
RETURNS jsonb LANGUAGE sql IMMUTABLE SET search_path = pg_catalog AS $$
    SELECT jsonb_strip_nulls(jsonb_build_object(
        'renderer_type', definition.renderer_type,
        'narrative_present', COALESCE(btrim(attempt.answers_json->>'_note') <> '',false),
        'score', CASE WHEN jsonb_typeof(attempt.computed_result_json->'score') = 'number'
                      THEN attempt.computed_result_json->'score' END,
        'answers', COALESCE((
            SELECT jsonb_agg(jsonb_build_object('question', q.position,
                                              'value', attempt.answers_json->>(q.item->>'id'))
                             ORDER BY q.position)
            FROM jsonb_array_elements(definition.questions_json) WITH ORDINALITY AS q(item,position)
            WHERE (attempt.answers_json->>(q.item->>'id')) ~ '^([0-9]{1,3}|[abc]|low|mid|high)$'
        ),'[]'::jsonb)
    ));
$$;

CREATE OR REPLACE FUNCTION coach_l1.review_enqueue(
    owner text, kind text, source text, reason text, urgency text, safe_data jsonb
)
RETURNS coach_l1.specialist_review_requests
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE item coach_l1.specialist_review_requests;
BEGIN
    INSERT INTO coach_l1.specialist_review_requests
        (user_id, source_type, source_id, trigger_reason, priority, anonymized_payload_json, ai_draft_analysis)
    VALUES (owner,kind,source,reason,urgency,safe_data,jsonb_build_object(
        'summary', CASE reason
            WHEN 'debt_ratio' THEN 'نسبت اقساط به درآمد از آستانهٔ ارجاع بالاتر است.'
            WHEN 'narrative' THEN 'کاربر در کنار پاسخ‌های ساخت‌یافته یادداشت توصیفی ثبت کرده است.'
            ELSE 'کاربر برای داده‌های ثبت‌شده درخواست بررسی داده است.' END,
        'evidence', safe_data,
        'next_step', CASE WHEN kind = 'profile_risk'
            THEN 'پایداری درآمد و زمان‌بندی تعهدات را با کاربر بررسی کنید.'
            ELSE 'پاسخ‌های ثبت‌شده را بررسی کنید و در صورت نیاز اطلاعات تکمیلی بخواهید.' END
    ))
    ON CONFLICT (user_id,source_type,source_id) DO NOTHING RETURNING * INTO item;
    IF FOUND THEN
        INSERT INTO coach_l1.audit_logs(owner_id,review_request_id,action)
        VALUES (owner,item.id,CASE WHEN reason='manual' THEN 'requested' ELSE 'auto_referred' END);
    ELSE
        SELECT * INTO item FROM coach_l1.specialist_review_requests
        WHERE user_id=owner AND source_type=kind AND source_id=source;
    END IF;
    RETURN item;
END;
$$;

CREATE OR REPLACE FUNCTION coach_l1.review_auto_referral()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    threshold numeric;
    definition coach_l1.assessment_versions;
BEGIN
    IF TG_TABLE_NAME = 'financial_snapshots' THEN
        SELECT (value_json #>> '{}')::numeric INTO threshold FROM coach_l1.system_settings
        WHERE key='review_auto_escalate_debt_ratio_pct' AND jsonb_typeof(value_json)='number';
        IF jsonb_typeof(NEW.computed_metrics->'dti')='number'
           AND (NEW.computed_metrics->>'dti')::numeric * 100 > COALESCE(threshold,50) THEN
            PERFORM coach_l1.review_enqueue(NEW.owner_id,'profile_risk',NEW.id::text,'debt_ratio','high',
                                            coach_l1.review_profile_data(NEW));
        END IF;
    ELSIF NEW.status='submitted' AND COALESCE(btrim(NEW.answers_json->>'_note'),'') <> ''
          AND COALESCE((SELECT value_json = 'true'::jsonb FROM coach_l1.system_settings
                        WHERE key='review_auto_escalate_narrative_assessments'),true) THEN
        SELECT * INTO definition FROM coach_l1.assessment_versions WHERE id=NEW.version_id;
        IF FOUND THEN
            PERFORM coach_l1.review_enqueue(NEW.user_id,'assessment',NEW.version_id::text,'narrative','normal',
                                            coach_l1.review_assessment_data(NEW,definition));
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS specialist_review_auto ON coach_l1.financial_snapshots;
CREATE TRIGGER specialist_review_auto AFTER INSERT ON coach_l1.financial_snapshots
    FOR EACH ROW EXECUTE FUNCTION coach_l1.review_auto_referral();
DROP TRIGGER IF EXISTS specialist_review_auto ON coach_l1.assessment_attempts;
CREATE TRIGGER specialist_review_auto AFTER INSERT OR UPDATE OF status ON coach_l1.assessment_attempts
    FOR EACH ROW EXECUTE FUNCTION coach_l1.review_auto_referral();

CREATE OR REPLACE FUNCTION coach_l1.review_card(item coach_l1.specialist_review_requests)
RETURNS jsonb LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT jsonb_build_object('case_code',item.case_code,'source_type',item.source_type,
        'trigger_reason',item.trigger_reason,'priority',item.priority,'status',item.status,
        'identity_consent_granted',item.identity_consent_granted,'created_at',item.created_at,
        'updated_at',item.updated_at);
$$;

CREATE OR REPLACE FUNCTION coach_l1.review_user(operation text, code text, input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    item coach_l1.specialist_review_requests;
    snapshot coach_l1.financial_snapshots;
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
        ELSIF kind IN ('assessment','worksheet') THEN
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

CREATE OR REPLACE FUNCTION coach_l1.review_specialist(operation text, code text, input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    admin boolean := coach_l1.is_coach_admin();
    item coach_l1.specialist_review_requests;
    response text := input->>'response';
    note text := input->>'internal_note';
    identity_value text;
    outcome text := input->>'decision';
BEGIN
    IF NOT (admin OR coach_l1.is_coach_specialist()) THEN RETURN '{"error":"forbidden"}'; END IF;
    IF operation='list' THEN
        RETURN (SELECT COALESCE(jsonb_agg(coach_l1.review_card(r) || CASE
                WHEN r.identity_consent_granted AND r.contact_identity_json IS NOT NULL
                THEN jsonb_build_object('contact_identity',r.contact_identity_json) ELSE '{}'::jsonb END
            ORDER BY array_position(ARRAY['urgent','high','normal'],r.priority),r.created_at,r.id),'[]')
            FROM (SELECT * FROM coach_l1.specialist_review_requests
                  WHERE (input->>'status' IS NULL OR status=input->>'status')
                    AND (input->>'priority' IS NULL OR priority=input->>'priority')
                  ) r);
    END IF;
    IF operation='detail' THEN
        SELECT * INTO item FROM coach_l1.specialist_review_requests WHERE case_code=code;
    ELSE
        SELECT * INTO item FROM coach_l1.specialist_review_requests WHERE case_code=code FOR UPDATE;
    END IF;
    IF item.id IS NULL THEN RETURN NULL; END IF;
    IF operation='claim' THEN
        IF item.status='in_review' AND item.assigned_specialist_id=actor THEN RETURN coach_l1.review_card(item); END IF;
        IF item.status NOT IN ('pending','needs_clarification') OR
           (item.assigned_specialist_id IS NOT NULL AND item.assigned_specialist_id<>actor AND NOT admin) THEN
            RETURN '{"error":"conflict"}';
        END IF;
        UPDATE coach_l1.specialist_review_requests SET status='in_review',assigned_specialist_id=actor,
            updated_at=clock_timestamp() WHERE id=item.id RETURNING * INTO item;
        INSERT INTO coach_l1.audit_logs(owner_id,review_request_id,action) VALUES (actor,item.id,'claimed');
    ELSIF operation='decision' THEN
        IF item.status<>'in_review' OR (item.assigned_specialist_id IS DISTINCT FROM actor AND NOT admin) THEN
            RETURN '{"error":"conflict"}';
        END IF;
        IF outcome IS NULL OR outcome NOT IN ('approved','needs_clarification') OR COALESCE(btrim(response),'')='' THEN
            RETURN '{"error":"invalid"}';
        END IF;
        -- A reviewer must not copy opt-in contact data into permanently visible text.
        FOR identity_value IN
            SELECT value FROM jsonb_each_text(COALESCE(item.contact_identity_json,'{}'))
            UNION SELECT unnest(item.contact_names_for_redaction)
            UNION SELECT item.user_id
        LOOP
            IF char_length(identity_value) > 0 THEN
                response := regexp_replace(response,'***=' || identity_value,'[حذف‌شده]','gi');
                note := regexp_replace(note,'***=' || identity_value,'[حذف‌شده]','gi');
            END IF;
        END LOOP;
        response := left(response,2000);
        note := left(note,2000);
        UPDATE coach_l1.specialist_review_requests SET status=outcome,final_specialist_response=response,
            reviewed_at=clock_timestamp(),updated_at=clock_timestamp()
        WHERE id=item.id RETURNING * INTO item;
        INSERT INTO coach_l1.specialist_review_notes(review_request_id,author_user_id,author_role,visibility,body)
        VALUES (item.id,actor,CASE WHEN admin THEN 'admin' ELSE 'specialist' END,'user_visible',response);
        IF COALESCE(btrim(note),'')<>'' THEN
            INSERT INTO coach_l1.specialist_review_notes(review_request_id,author_user_id,author_role,visibility,body)
            VALUES (item.id,actor,CASE WHEN admin THEN 'admin' ELSE 'specialist' END,'internal_specialist',note);
        END IF;
        INSERT INTO coach_l1.audit_logs(owner_id,review_request_id,action) VALUES (actor,item.id,outcome);
    ELSIF operation<>'detail' THEN
        RETURN NULL;
    END IF;
    RETURN coach_l1.review_card(item) || jsonb_build_object(
        'anonymized_payload_json',item.anonymized_payload_json,'ai_draft_analysis',item.ai_draft_analysis,
        'claimed_by_me',item.assigned_specialist_id=actor,
        'can_decide',item.status='in_review' AND (item.assigned_specialist_id=actor OR admin),
        'final_specialist_response',item.final_specialist_response,
        'reviewed_at',item.reviewed_at,
        'notes',(SELECT COALESCE(jsonb_agg(jsonb_build_object('visibility',n.visibility,'body',n.body,
                   'author_role',n.author_role,'created_at',n.created_at) ORDER BY n.id),'[]')
                 FROM coach_l1.specialist_review_notes n WHERE n.review_request_id=item.id)
    ) || CASE WHEN item.identity_consent_granted AND item.contact_identity_json IS NOT NULL
              THEN jsonb_build_object('contact_identity',item.contact_identity_json) ELSE '{}'::jsonb END;
END;
$$;

REVOKE ALL ON FUNCTION coach_l1.is_coach_specialist(), coach_l1.review_profile_data(coach_l1.financial_snapshots),
    coach_l1.review_assessment_data(coach_l1.assessment_attempts,coach_l1.assessment_versions),
    coach_l1.review_enqueue(text,text,text,text,text,jsonb), coach_l1.review_auto_referral(),
    coach_l1.review_card(coach_l1.specialist_review_requests), coach_l1.review_user(text,text,jsonb),
    coach_l1.review_specialist(text,text,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.review_user(text,text,jsonb), coach_l1.review_specialist(text,text,jsonb) TO history_app;

COMMIT;
