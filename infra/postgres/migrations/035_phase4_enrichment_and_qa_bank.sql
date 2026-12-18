BEGIN;

CREATE TABLE coach_l1.unanswered_questions_queue (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id text REFERENCES auth_l1.owners(owner_id) ON DELETE SET NULL,
    question text NOT NULL UNIQUE,
    occurrences bigint NOT NULL DEFAULT 1,
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','handled','dismissed')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE coach_l1.enrichment_drafts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id text REFERENCES auth_l1.owners(owner_id) ON DELETE SET NULL,
    queue_id uuid REFERENCES coach_l1.unanswered_questions_queue(id),
    kind text NOT NULL CHECK (kind IN ('approved_answer','new_source')),
    question text NOT NULL CHECK (char_length(btrim(question)) BETWEEN 1 AND 2000),
    content text NOT NULL CHECK (char_length(btrim(content)) BETWEEN 1 AND 50000),
    source_title text NOT NULL CHECK (char_length(btrim(source_title)) BETWEEN 1 AND 500),
    credit_role text NOT NULL CHECK (credit_role IN ('direct_author','editorial_supervision')),
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','reviewed','approved','published')),
    approved_by text REFERENCES auth_l1.owners(owner_id) ON DELETE RESTRICT,
    approved_at timestamptz,
    revision bigint NOT NULL DEFAULT 0,
    CHECK ((status IN ('approved','published')) = (approved_by IS NOT NULL AND approved_at IS NOT NULL))
);

DO $$
DECLARE relation regclass;
BEGIN
    FOREACH relation IN ARRAY ARRAY[
        'coach_l1.unanswered_questions_queue'::regclass,
        'coach_l1.enrichment_drafts'::regclass
    ] LOOP
        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', relation);
        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', relation);
        EXECUTE format('REVOKE ALL ON %s FROM PUBLIC, history_app', relation);
        EXECUTE format('CREATE POLICY enrichment_management ON %s TO %I USING (true) WITH CHECK (true)',
                       relation, current_user);
    END LOOP;
END;
$$;

CREATE VIEW coach_l1.qa_bank_entries AS
    SELECT id, question, content AS answer, source_title, credit_role, revision
    FROM coach_l1.enrichment_drafts
    WHERE status='published' AND kind='approved_answer';
REVOKE ALL ON coach_l1.qa_bank_entries FROM PUBLIC, history_app;

-- Only fixed public text enters the anonymous queue, even through direct SQL calls.
CREATE FUNCTION coach_l1.enrichment_enqueue(topic text)
RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $$
    INSERT INTO coach_l1.unanswered_questions_queue(question)
    VALUES (CASE topic
        WHEN 'budget' THEN 'چگونه بودجه‌بندی کنیم؟'
        WHEN 'debt' THEN 'چگونه بدهی‌ها را مدیریت کنیم؟'
        WHEN 'saving' THEN 'چگونه پس‌انداز کنیم؟'
        WHEN 'investment' THEN 'اصول سرمایه‌گذاری چیست؟'
        ELSE 'چه مفاهیم مدیریت مالی شخصی نیاز به منابع تکمیلی دارند؟' END)
    ON CONFLICT (question) DO UPDATE SET occurrences=unanswered_questions_queue.occurrences+1,
        status='pending';
$$;

CREATE FUNCTION coach_l1.enrichment_manage(operation text, item_id uuid, input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    item coach_l1.enrichment_drafts;
    queue_item coach_l1.unanswered_questions_queue;
    target text;
BEGIN
    IF actor IS NULL OR NOT (coach_l1.is_coach_admin() OR coach_l1.is_coach_specialist()) THEN
        RETURN '{"error":"forbidden"}';
    END IF;
    IF operation='queue' THEN
        RETURN (SELECT COALESCE(jsonb_agg(to_jsonb(q)-'owner_id' ORDER BY q.created_at,q.id),'[]')
            FROM coach_l1.unanswered_questions_queue q);
    ELSIF operation='queue_status' THEN
        UPDATE coach_l1.unanswered_questions_queue SET status=input->>'status',owner_id=actor
        WHERE id=item_id RETURNING * INTO queue_item;
        RETURN to_jsonb(queue_item)-'owner_id';
    ELSIF operation='list' THEN
        RETURN (SELECT COALESCE(jsonb_agg(to_jsonb(d) ORDER BY d.id),'[]') FROM coach_l1.enrichment_drafts d);
    ELSIF operation='create' THEN
        INSERT INTO coach_l1.enrichment_drafts(owner_id,queue_id,kind,question,content,source_title,credit_role)
        VALUES (actor,(input->>'queue_id')::uuid,input->>'kind',input->>'question',input->>'content',
                input->>'source_title',input->>'credit_role') RETURNING * INTO item;
        RETURN to_jsonb(item);
    ELSIF operation='access' THEN
        RETURN '{"allowed":true}';
    END IF;

    SELECT * INTO item FROM coach_l1.enrichment_drafts WHERE id=item_id FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    IF operation='edit' AND item.status='draft' THEN
        UPDATE coach_l1.enrichment_drafts SET
            question=COALESCE(input->>'question',question), content=COALESCE(input->>'content',content),
            source_title=COALESCE(input->>'source_title',source_title),
            credit_role=COALESCE(input->>'credit_role',credit_role)
        WHERE id=item_id RETURNING * INTO item;
    ELSIF operation='review' AND item.status='draft' THEN
        UPDATE coach_l1.enrichment_drafts SET status='reviewed' WHERE id=item_id RETURNING * INTO item;
    ELSIF operation='approve' AND item.status='reviewed' THEN
        UPDATE coach_l1.enrichment_drafts SET status='approved',approved_by=actor,approved_at=clock_timestamp()
        WHERE id=item_id RETURNING * INTO item;
    ELSIF operation='publish' AND item.status='approved' THEN
        UPDATE coach_l1.enrichment_drafts SET status='published',revision=revision+1
        WHERE id=item_id RETURNING * INTO item;
    ELSIF operation='rollback' AND item.status='published' THEN
        UPDATE coach_l1.enrichment_drafts SET status='draft',approved_by=NULL,approved_at=NULL,revision=revision+1
        WHERE id=item_id RETURNING * INTO item;
    ELSIF operation='export' AND item.revision>0 THEN
        NULL;
    ELSE
        RETURN '{"error":"conflict"}';
    END IF;
    IF operation IN ('publish','rollback','export') THEN
        target := CASE WHEN item.status='published' THEN 'upsert' ELSE 'delete' END;
        RETURN to_jsonb(item) || jsonb_build_object('reindex',jsonb_build_object(
            'document_id','enrichment-' || item.id,'revision',item.revision,'operation',target,
            'document',CASE WHEN target='upsert' THEN jsonb_build_object(
                'kind',item.kind,'question',item.question,'text',item.content,
                'source_title',item.source_title,'credit_role',item.credit_role) END));
    END IF;
    RETURN to_jsonb(item);
END;
$$;

CREATE FUNCTION coach_l1.enrichment_bank(search text, page_limit integer, page_offset integer)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT CASE WHEN NULLIF(current_setting('app.owner_id',true),'') IS NULL
        THEN '{"error":"forbidden"}'::jsonb
        ELSE jsonb_build_object('items',COALESCE(jsonb_agg(to_jsonb(q) ORDER BY q.id),'[]'),
            'limit',page_limit,'offset',page_offset) END
    FROM (SELECT * FROM coach_l1.qa_bank_entries
          WHERE strpos(lower(question || ' ' || answer || ' ' || source_title),lower(search))>0 OR search=''
          ORDER BY id LIMIT least(greatest(page_limit,1),100) OFFSET greatest(page_offset,0)) q;
$$;

REVOKE ALL ON FUNCTION coach_l1.enrichment_enqueue(text),
    coach_l1.enrichment_manage(text,uuid,jsonb), coach_l1.enrichment_bank(text,integer,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.enrichment_enqueue(text),
    coach_l1.enrichment_manage(text,uuid,jsonb), coach_l1.enrichment_bank(text,integer,integer) TO history_app;

COMMIT;
