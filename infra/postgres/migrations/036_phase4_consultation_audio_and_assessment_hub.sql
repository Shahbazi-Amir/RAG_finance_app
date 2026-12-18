BEGIN;

CREATE TABLE coach_l1.consultation_packages (
    review_id bigint PRIMARY KEY REFERENCES coach_l1.specialist_review_requests(id) ON DELETE CASCADE,
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    package jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE coach_l1.consultation_audio (
    review_id bigint PRIMARY KEY REFERENCES coach_l1.consultation_packages(review_id) ON DELETE CASCADE,
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    storage_key uuid NOT NULL UNIQUE,
    format text NOT NULL CHECK (format IN ('mp3','m4a','ogg','wav')),
    size_bytes integer NOT NULL CHECK (size_bytes BETWEEN 1 AND 10485760),
    uploaded_by text REFERENCES auth_l1.owners(owner_id) ON DELETE SET NULL,
    published boolean NOT NULL DEFAULT false
);
CREATE TABLE coach_l1.assessment_categories (
    pack_code text PRIMARY KEY CHECK (pack_code ~ '^[a-z0-9][a-z0-9_-]{0,47}$'),
    owner_id text REFERENCES auth_l1.owners(owner_id) ON DELETE SET NULL,
    category text NOT NULL CHECK (char_length(btrim(category)) BETWEEN 1 AND 100),
    level integer NOT NULL CHECK (level BETWEEN 1 AND 5),
    estimated_minutes integer NOT NULL CHECK (estimated_minutes BETWEEN 1 AND 180),
    priority integer NOT NULL CHECK (priority BETWEEN 1 AND 1000),
    chat_key text NOT NULL UNIQUE CHECK (chat_key ~ '^[a-z0-9][a-z0-9_-]{0,47}$')
);

DO $$
DECLARE relation regclass;
BEGIN
    FOREACH relation IN ARRAY ARRAY[
        'coach_l1.consultation_packages'::regclass, 'coach_l1.consultation_audio'::regclass,
        'coach_l1.assessment_categories'::regclass
    ] LOOP
        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', relation);
        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', relation);
        EXECUTE format('REVOKE ALL ON %s FROM PUBLIC, history_app', relation);
        EXECUTE format('CREATE POLICY consultation_management ON %s TO %I USING (true) WITH CHECK (true)',
                       relation, current_user);
    END LOOP;
END;
$$;

CREATE FUNCTION coach_l1.consultation_request(input jsonb)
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
    item := coach_l1.review_enqueue(actor,'manual_request',input->>'key','manual','normal',
                                    coach_l1.review_profile_data(snapshot));
    INSERT INTO coach_l1.consultation_packages(review_id,owner_id,package)
    VALUES (item.id,actor,dossier);
    RETURN coach_l1.review_card(item);
END;
$$;

CREATE FUNCTION coach_l1.consultation_case(operation text, code text, input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    item coach_l1.specialist_review_requests;
    dossier coach_l1.consultation_packages;
    audio coach_l1.consultation_audio;
    staff boolean;
BEGIN
    IF actor IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
    SELECT * INTO item FROM coach_l1.specialist_review_requests WHERE case_code=code FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    staff := coach_l1.is_coach_admin() OR
        (coach_l1.is_coach_specialist() AND item.assigned_specialist_id IS NOT DISTINCT FROM actor);
    IF NOT staff AND item.user_id<>actor THEN RETURN NULL; END IF;
    SELECT * INTO dossier FROM coach_l1.consultation_packages WHERE review_id=item.id;
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT * INTO audio FROM coach_l1.consultation_audio WHERE review_id=item.id;
    IF operation='package' THEN
        RETURN jsonb_build_object('case_code',code,'package',dossier.package,
            'audio_available',COALESCE(audio.published AND item.status='approved',false));
    ELSIF operation='download' THEN
        IF audio.review_id IS NULL OR (NOT staff AND NOT (audio.published AND item.status='approved')) THEN
            RETURN NULL;
        END IF;
    ELSIF operation='upload' THEN
        IF NOT staff THEN RETURN '{"error":"forbidden"}'; END IF;
        IF item.status NOT IN ('in_review','approved') OR audio.review_id IS NOT NULL THEN
            RETURN '{"error":"conflict"}';
        END IF;
        INSERT INTO coach_l1.consultation_audio(review_id,owner_id,storage_key,format,size_bytes,uploaded_by)
        VALUES (item.id,item.user_id,(input->>'storage_key')::uuid,input->>'format',
                (input->>'size_bytes')::integer,actor) RETURNING * INTO audio;
    ELSIF operation='publish' THEN
        IF NOT staff THEN RETURN '{"error":"forbidden"}'; END IF;
        IF item.status<>'approved' OR audio.review_id IS NULL THEN RETURN '{"error":"conflict"}'; END IF;
        UPDATE coach_l1.consultation_audio SET published=true WHERE review_id=item.id RETURNING * INTO audio;
    ELSE
        RETURN '{"error":"invalid"}';
    END IF;
    RETURN to_jsonb(audio)-'owner_id'-'uploaded_by'-'review_id';
END;
$$;

CREATE FUNCTION coach_l1.assessment_grouping(input jsonb DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE actor text := NULLIF(current_setting('app.owner_id',true),'');
BEGIN
    IF actor IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
    IF input IS NOT NULL THEN
        IF NOT coach_l1.is_coach_admin() THEN RETURN '{"error":"forbidden"}'; END IF;
        IF NOT EXISTS (SELECT 1 FROM coach_l1.assessment_versions WHERE pack_code=input->>'pack_code' AND owner_id IS NULL) THEN
            RETURN NULL;
        END IF;
        PERFORM pg_advisory_xact_lock(18036, 1);
        IF EXISTS (SELECT 1 FROM coach_l1.assessment_categories
                   WHERE chat_key=input->>'chat_key' AND pack_code<>input->>'pack_code')
           OR EXISTS (SELECT 1 FROM coach_l1.assessment_versions
                      WHERE pack_code=input->>'chat_key' AND pack_code<>input->>'pack_code') THEN
            RETURN '{"error":"conflict"}';
        END IF;
        INSERT INTO coach_l1.assessment_categories(pack_code,owner_id,category,level,estimated_minutes,priority,chat_key)
        VALUES (input->>'pack_code',actor,input->>'category',(input->>'level')::integer,
                (input->>'estimated_minutes')::integer,(input->>'priority')::integer,input->>'chat_key')
        ON CONFLICT(pack_code) DO UPDATE SET owner_id=actor,category=EXCLUDED.category,level=EXCLUDED.level,
            estimated_minutes=EXCLUDED.estimated_minutes,priority=EXCLUDED.priority,chat_key=EXCLUDED.chat_key;
    END IF;
    RETURN (SELECT COALESCE(jsonb_agg(to_jsonb(c)-'owner_id'),'[]'::jsonb)
            FROM coach_l1.assessment_categories c WHERE EXISTS (
                SELECT 1 FROM coach_l1.assessment_versions v WHERE v.pack_code=c.pack_code
                AND v.owner_id IS NULL AND (v.status='published' OR coach_l1.is_coach_admin())));
END;
$$;

REVOKE ALL ON FUNCTION coach_l1.consultation_request(jsonb), coach_l1.consultation_case(text,text,jsonb),
    coach_l1.assessment_grouping(jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.consultation_request(jsonb), coach_l1.consultation_case(text,text,jsonb),
    coach_l1.assessment_grouping(jsonb) TO history_app;

COMMIT;
