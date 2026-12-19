BEGIN;

ALTER TABLE coach_l1.enrichment_drafts
    ADD COLUMN published_at timestamptz,
    ADD COLUMN sync_status text CHECK (sync_status IN ('pending_sync','synced','sync_failed')),
    ADD COLUMN synced_revision bigint,
    ADD COLUMN sync_error text CHECK (sync_error IN ('INDEX_UNAVAILABLE','UNSAFE_CONTENT'));

-- Existing publications and rollback tombstones are queued for reconciliation.
UPDATE coach_l1.enrichment_drafts
SET published_at=CASE WHEN status='published' THEN approved_at END,
    sync_status='pending_sync'
WHERE revision>0;

CREATE FUNCTION coach_l1.enrichment_queue_sync()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF NEW.revision IS DISTINCT FROM OLD.revision THEN
        NEW.sync_status := 'pending_sync';
        NEW.sync_error := NULL;
        NEW.published_at := CASE WHEN NEW.status='published' THEN clock_timestamp() END;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER enrichment_queue_sync BEFORE UPDATE ON coach_l1.enrichment_drafts
FOR EACH ROW EXECUTE FUNCTION coach_l1.enrichment_queue_sync();
REVOKE ALL ON FUNCTION coach_l1.enrichment_queue_sync() FROM PUBLIC;

CREATE INDEX enrichment_sync_pending_idx ON coach_l1.enrichment_drafts(id)
WHERE sync_status IN ('pending_sync','sync_failed');

CREATE FUNCTION coach_l1.enrichment_index_sync(operation text, item_id uuid, input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    item coach_l1.enrichment_drafts;
BEGIN
    IF NULLIF(current_setting('app.owner_id',true),'') IS NULL OR NOT coach_l1.is_coach_admin() THEN
        RETURN '{"error":"forbidden"}';
    END IF;
    IF operation='list' THEN
        RETURN (SELECT COALESCE(jsonb_agg(to_jsonb(d) ORDER BY d.id),'[]')
            FROM (SELECT id, revision, sync_status, synced_revision, sync_error
                  FROM coach_l1.enrichment_drafts WHERE sync_status IS NOT NULL
                  AND (NOT COALESCE((input->>'pending_only')::boolean,false)
                       OR sync_status IN ('pending_sync','sync_failed'))
                  ORDER BY id LIMIT 100 OFFSET COALESCE((input->>'offset')::integer,0)) d);
    END IF;

    SELECT * INTO item FROM coach_l1.enrichment_drafts WHERE id=item_id FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    IF item.sync_status IS NULL THEN RETURN '{"error":"conflict"}'; END IF;
    IF operation='claim' THEN
        RETURN jsonb_build_object('id',item.id,'revision',item.revision,
            'sync_status',item.sync_status,'status',item.status,'published_at',item.published_at,
            'reindex',jsonb_build_object('document_id','enrichment-' || item.id,
                'revision',item.revision,'operation',CASE WHEN item.status='published' THEN 'upsert' ELSE 'delete' END,
                'document',CASE WHEN item.status='published' THEN jsonb_build_object(
                    'kind',item.kind,'question',item.question,'text',item.content,
                    'source_title',item.source_title,'credit_role',item.credit_role) END));
    ELSIF operation='finish' AND item.revision=(input->>'revision')::bigint
            AND input->>'status' IN ('synced','sync_failed') THEN
        UPDATE coach_l1.enrichment_drafts SET sync_status=input->>'status',
            synced_revision=CASE WHEN input->>'status'='synced' THEN revision ELSE synced_revision END,
            sync_error=CASE WHEN input->>'status'='sync_failed' THEN input->>'error' END
        WHERE id=item_id RETURNING * INTO item;
        RETURN jsonb_build_object('id',item.id,'revision',item.revision,'sync_status',item.sync_status,
            'synced_revision',item.synced_revision,'sync_error',item.sync_error);
    END IF;
    RETURN '{"error":"conflict"}';
END;
$$;

REVOKE ALL ON FUNCTION coach_l1.enrichment_index_sync(text,uuid,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.enrichment_index_sync(text,uuid,jsonb) TO history_app;

COMMIT;
