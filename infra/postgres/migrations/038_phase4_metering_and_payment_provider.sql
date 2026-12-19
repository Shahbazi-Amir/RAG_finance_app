BEGIN;

ALTER TABLE coach_l1.payment_orders ADD COLUMN provider text;
UPDATE coach_l1.payment_orders SET provider=CASE WHEN mode='sandbox' THEN 'offline_sandbox' ELSE 'legacy_gateway' END;
ALTER TABLE coach_l1.payment_orders ALTER COLUMN provider SET NOT NULL;
ALTER TABLE coach_l1.payment_orders ADD CHECK (
    (mode='sandbox' AND provider IN ('offline_sandbox','zarinpal_sandbox')) OR
    (mode='gateway' AND provider IN ('legacy_gateway','zarinpal_production')));
ALTER TABLE coach_l1.usage_events ADD COLUMN estimated boolean NOT NULL DEFAULT false;

CREATE OR REPLACE FUNCTION coach_l1.billing_payment(operation text, order_id uuid, input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    item coach_l1.payment_orders;
    desired coach_l1.subscription_plans;
    current_plan coach_l1.subscription_plans;
    outcome text;
BEGIN
    IF actor IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(actor,37));
    IF operation='list' THEN
        RETURN (SELECT COALESCE(jsonb_agg(to_jsonb(p)-'owner_id' ORDER BY p.created_at DESC),'[]')
            FROM coach_l1.payment_orders p WHERE p.owner_id=actor);
    ELSIF operation='start' THEN
        SELECT * INTO item FROM coach_l1.payment_orders WHERE owner_id=actor AND request_key=(input->>'request_key')::uuid;
        IF FOUND THEN
            IF item.plan_code<>input->>'plan_code' OR item.mode<>input->>'mode' OR item.provider<>input->>'provider' THEN RETURN '{"error":"conflict"}'; END IF;
            RETURN to_jsonb(item)-'owner_id';
        END IF;
        IF EXISTS(SELECT 1 FROM coach_l1.payment_orders WHERE owner_id=actor AND mode=input->>'mode' AND status='pending') THEN
            RETURN '{"error":"conflict"}';
        END IF;
        SELECT * INTO desired FROM coach_l1.subscription_plans WHERE code=input->>'plan_code' FOR SHARE;
        current_plan := coach_l1.billing_plan(actor,input->>'mode');
        IF desired.code IS NULL OR desired.tier<=current_plan.tier THEN RETURN '{"error":"invalid"}'; END IF;
        INSERT INTO coach_l1.payment_orders(id,owner_id,request_key,plan_code,amount_toman,mode,provider)
        VALUES(order_id,actor,(input->>'request_key')::uuid,desired.code,desired.price_toman,input->>'mode',input->>'provider')
        RETURNING * INTO item;
    ELSE
        SELECT * INTO item FROM coach_l1.payment_orders WHERE id=order_id AND owner_id=actor FOR UPDATE;
        IF NOT FOUND THEN RETURN NULL; END IF;
        IF operation='attach' THEN
            IF item.status<>'pending' OR item.authority IS NOT NULL THEN RETURN '{"error":"conflict"}'; END IF;
            UPDATE coach_l1.payment_orders SET authority=input->>'authority',checkout_url=input->>'checkout_url'
            WHERE id=item.id RETURNING * INTO item;
        ELSIF operation='finish' THEN
            IF item.authority IS NULL OR item.authority IS DISTINCT FROM input->>'authority' THEN RETURN '{"error":"invalid"}'; END IF;
            IF item.status<>'pending' THEN RETURN to_jsonb(item)-'owner_id'; END IF;
            outcome := input->>'status';
            IF outcome IS NULL OR outcome NOT IN ('verified','failed','cancelled') THEN RETURN '{"error":"invalid"}'; END IF;
            IF outcome='verified' THEN
                IF COALESCE(btrim(input->>'reference'),'')='' THEN RETURN '{"error":"invalid"}'; END IF;
                IF EXISTS(SELECT 1 FROM coach_l1.payment_orders WHERE mode=item.mode AND verification_reference=input->>'reference') THEN
                    RETURN '{"error":"conflict"}';
                END IF;
                UPDATE coach_l1.payment_orders SET status=outcome,verification_reference=input->>'reference',
                    verified_at=clock_timestamp() WHERE id=item.id RETURNING * INTO item;
                INSERT INTO coach_l1.owner_subscriptions(owner_id,plan_code,expires_at,mode)
                VALUES(actor,item.plan_code,clock_timestamp()+interval '1 month',item.mode)
                ON CONFLICT(owner_id,mode) DO UPDATE SET plan_code=EXCLUDED.plan_code,activated_at=clock_timestamp(),
                    expires_at=EXCLUDED.expires_at,mode=EXCLUDED.mode;
            ELSE
                UPDATE coach_l1.payment_orders SET status=outcome WHERE id=item.id RETURNING * INTO item;
            END IF;
        ELSIF operation<>'get' THEN
            RETURN '{"error":"invalid"}';
        END IF;
    END IF;
    RETURN to_jsonb(item)-'owner_id';
END;
$$;

CREATE FUNCTION coach_l1.record_llm_usage(event_key text, token_count bigint, estimated boolean, billing_mode text)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    result jsonb;
BEGIN
    IF actor IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(actor,37));
    IF EXISTS(SELECT 1 FROM coach_l1.usage_events e WHERE e.owner_id=actor AND e.event_key=record_llm_usage.event_key) THEN
        RETURN coach_l1.billing_state('current',jsonb_build_object('mode',billing_mode)) || '{"replayed":true}'::jsonb;
    END IF;
    result := coach_l1.billing_state('observe',jsonb_build_object('key',event_key,'tokens',token_count,'mode',billing_mode));
    IF NOT result ? 'error' THEN
        UPDATE coach_l1.usage_events e SET estimated=record_llm_usage.estimated
        WHERE e.owner_id=actor AND e.event_key=record_llm_usage.event_key;
    END IF;
    RETURN result;
END;
$$;
REVOKE ALL ON FUNCTION coach_l1.record_llm_usage(text,bigint,boolean,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.record_llm_usage(text,bigint,boolean,text) TO history_app;

COMMIT;
