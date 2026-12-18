BEGIN;

CREATE TABLE coach_l1.subscription_plans (
    code text PRIMARY KEY,
    owner_id text REFERENCES auth_l1.owners(owner_id) ON DELETE SET NULL,
    title text NOT NULL,
    tier integer NOT NULL UNIQUE CHECK (tier BETWEEN 0 AND 4),
    question_limit bigint NOT NULL CHECK (question_limit BETWEEN 0 AND 1000000000),
    token_limit bigint NOT NULL CHECK (token_limit BETWEEN 0 AND 1000000000),
    modules text[] NOT NULL,
    price_toman bigint NOT NULL CHECK (price_toman BETWEEN 0 AND 1000000000000),
    CHECK ((tier=0 AND price_toman=0) OR (tier>0 AND price_toman>0))
);
INSERT INTO coach_l1.subscription_plans(code,title,tier,question_limit,token_limit,modules,price_toman) VALUES
    ('basic','پایه محدود',0,20,30000,ARRAY['chat','profile'],0),
    ('education','آموزشی',1,100,150000,ARRAY['chat','profile','learning','assessments','actions'],100000),
    ('consultation','مشاوره ماهانه',2,200,300000,ARRAY['chat','profile','learning','assessments','actions','consultation'],250000),
    ('professional','حرفه‌ای کامل',3,500,1000000,ARRAY['chat','profile','learning','assessments','actions','consultation','documents','ledger'],500000),
    ('organization','سازمانی',4,2000,4000000,ARRAY['chat','profile','learning','assessments','actions','consultation','documents','ledger','organization'],1000000);

CREATE TABLE coach_l1.owner_subscriptions (
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    plan_code text NOT NULL REFERENCES coach_l1.subscription_plans(code),
    activated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at timestamptz NOT NULL,
    mode text NOT NULL CHECK (mode IN ('sandbox','gateway')),
    PRIMARY KEY(owner_id,mode)
);
CREATE TABLE coach_l1.usage_meters (
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    period_start date NOT NULL,
    questions bigint NOT NULL DEFAULT 0 CHECK (questions>=0),
    tokens bigint NOT NULL DEFAULT 0 CHECK (tokens>=0),
    PRIMARY KEY(owner_id,period_start),
    CHECK (extract(day FROM period_start)=1)
);
CREATE TABLE coach_l1.usage_events (
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    event_key text NOT NULL CHECK (char_length(event_key) BETWEEN 1 AND 128),
    period_start date NOT NULL,
    questions bigint NOT NULL CHECK (questions>=0),
    tokens bigint NOT NULL CHECK (tokens>=0),
    PRIMARY KEY(owner_id,event_key),
    FOREIGN KEY(owner_id,period_start) REFERENCES coach_l1.usage_meters(owner_id,period_start) ON DELETE CASCADE,
    CHECK (questions>0 OR tokens>0)
);
CREATE TABLE coach_l1.payment_orders (
    id uuid PRIMARY KEY,
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    request_key uuid NOT NULL,
    plan_code text NOT NULL REFERENCES coach_l1.subscription_plans(code),
    amount_toman bigint NOT NULL CHECK (amount_toman>0),
    mode text NOT NULL CHECK (mode IN ('sandbox','gateway')),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','verified','failed','cancelled')),
    authority text,
    checkout_url text,
    verification_reference text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    verified_at timestamptz,
    UNIQUE(owner_id,request_key),
    UNIQUE(mode,authority),
    UNIQUE(mode,verification_reference),
    CHECK ((status='verified')=(verification_reference IS NOT NULL AND verified_at IS NOT NULL))
);
CREATE UNIQUE INDEX payment_one_pending_per_owner ON coach_l1.payment_orders(owner_id,mode) WHERE status='pending';

CREATE TABLE coach_l1.support_tickets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    subject text NOT NULL CHECK (char_length(btrim(subject)) BETWEEN 1 AND 160),
    category text NOT NULL CHECK (category IN ('technical','billing','account','content','other')),
    message text NOT NULL CHECK (char_length(btrim(message)) BETWEEN 1 AND 4000),
    status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_progress','resolved')),
    response text CHECK (char_length(btrim(response)) BETWEEN 1 AND 4000),
    responded_by text REFERENCES auth_l1.owners(owner_id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX support_tickets_owner_idx ON coach_l1.support_tickets(owner_id,created_at DESC,id);
CREATE INDEX support_tickets_queue_idx ON coach_l1.support_tickets(status,created_at,id);

DO $$
DECLARE relation regclass;
BEGIN
    FOREACH relation IN ARRAY ARRAY[
        'coach_l1.subscription_plans'::regclass, 'coach_l1.owner_subscriptions'::regclass,
        'coach_l1.usage_meters'::regclass, 'coach_l1.usage_events'::regclass,
        'coach_l1.payment_orders'::regclass, 'coach_l1.support_tickets'::regclass
    ] LOOP
        EXECUTE format('ALTER TABLE %s ENABLE ROW LEVEL SECURITY', relation);
        EXECUTE format('ALTER TABLE %s FORCE ROW LEVEL SECURITY', relation);
        EXECUTE format('REVOKE ALL ON %s FROM PUBLIC, history_app', relation);
        EXECUTE format('CREATE POLICY billing_management ON %s TO %I USING (true) WITH CHECK (true)',
                       relation, current_user);
    END LOOP;
END;
$$;

CREATE FUNCTION coach_l1.billing_plan(actor text, billing_mode text)
RETURNS coach_l1.subscription_plans LANGUAGE sql STABLE SET search_path = pg_catalog AS $$
    SELECT p FROM coach_l1.subscription_plans p
    WHERE p.code=COALESCE((SELECT s.plan_code FROM coach_l1.owner_subscriptions s
                          WHERE s.owner_id=actor AND s.mode=billing_mode AND s.expires_at>statement_timestamp()),'basic');
$$;

CREATE FUNCTION coach_l1.billing_state(operation text, input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    plan coach_l1.subscription_plans;
    billing_mode text := COALESCE(input->>'mode','sandbox');
    meter coach_l1.usage_meters;
    event coach_l1.usage_events;
    month_start date := date_trunc('month',statement_timestamp() AT TIME ZONE 'Asia/Tehran')::date;
    q bigint := COALESCE((input->>'questions')::bigint,0);
    t bigint := COALESCE((input->>'tokens')::bigint,0);
    result jsonb;
BEGIN
    IF actor IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
    IF billing_mode NOT IN ('sandbox','gateway') THEN RETURN '{"error":"invalid"}'; END IF;
    IF operation='plans' THEN
        RETURN (SELECT jsonb_agg(to_jsonb(p)-'owner_id' ORDER BY p.tier) FROM coach_l1.subscription_plans p);
    ELSIF operation='admin_update' THEN
        IF NOT coach_l1.is_coach_admin() THEN RETURN '{"error":"forbidden"}'; END IF;
        UPDATE coach_l1.subscription_plans SET
            question_limit=COALESCE((input->>'question_limit')::bigint,question_limit),
            token_limit=COALESCE((input->>'token_limit')::bigint,token_limit),
            price_toman=COALESCE((input->>'price_toman')::bigint,price_toman),
            modules=CASE WHEN input ? 'modules' THEN ARRAY(SELECT jsonb_array_elements_text(input->'modules')) ELSE modules END,
            owner_id=actor
        WHERE code=input->>'code' RETURNING * INTO plan;
        RETURN to_jsonb(plan)-'owner_id';
    END IF;
    IF operation NOT IN ('current','check','consume','observe') OR q NOT BETWEEN 0 AND 1000000000 OR t NOT BETWEEN 0 AND 1000000000 THEN
        RETURN '{"error":"invalid"}';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(actor,37));
    plan := coach_l1.billing_plan(actor,billing_mode);
    SELECT * INTO plan FROM coach_l1.subscription_plans WHERE code=plan.code FOR SHARE;
    SELECT * INTO meter FROM coach_l1.usage_meters WHERE owner_id=actor AND period_start=month_start;
    result := jsonb_build_object('plan',to_jsonb(plan)-'owner_id','period_start',month_start,
        'period_end',(month_start+interval '1 month')::date,
        'questions',COALESCE(meter.questions,0),'tokens',COALESCE(meter.tokens,0),
        'subscription',(SELECT to_jsonb(s)-'owner_id' FROM coach_l1.owner_subscriptions s
                        WHERE s.owner_id=actor AND s.mode=billing_mode AND s.expires_at>statement_timestamp()));
    IF operation='current' THEN RETURN result; END IF;
    IF operation IN ('consume','observe') THEN
        IF operation='observe' AND (q<>0 OR t=0) THEN RETURN '{"error":"invalid"}'; END IF;
        IF q+t=0 OR COALESCE(char_length(input->>'key'),0) NOT BETWEEN 1 AND 128 THEN RETURN '{"error":"invalid"}'; END IF;
        SELECT * INTO event FROM coach_l1.usage_events WHERE owner_id=actor AND event_key=input->>'key';
        IF FOUND THEN
            IF event.questions<>q OR event.tokens<>t THEN RETURN '{"error":"conflict"}'; END IF;
            RETURN result || '{"replayed":true}'::jsonb;
        END IF;
    END IF;
    IF operation<>'observe' AND (COALESCE(meter.questions,0)+q>plan.question_limit OR COALESCE(meter.tokens,0)+t>plan.token_limit) THEN
        RETURN result || '{"error":"quota_exceeded"}'::jsonb;
    END IF;
    IF operation IN ('consume','observe') THEN
        INSERT INTO coach_l1.usage_meters(owner_id,period_start,questions,tokens) VALUES(actor,month_start,q,t)
        ON CONFLICT(owner_id,period_start) DO UPDATE SET questions=usage_meters.questions+EXCLUDED.questions,
            tokens=usage_meters.tokens+EXCLUDED.tokens RETURNING * INTO meter;
        INSERT INTO coach_l1.usage_events VALUES(actor,input->>'key',month_start,q,t);
        result := result || jsonb_build_object('questions',meter.questions,'tokens',meter.tokens,'replayed',false);
    END IF;
    RETURN result;
END;
$$;

CREATE FUNCTION coach_l1.billing_payment(operation text, order_id uuid, input jsonb)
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
            IF item.plan_code<>input->>'plan_code' OR item.mode<>input->>'mode' THEN RETURN '{"error":"conflict"}'; END IF;
            RETURN to_jsonb(item)-'owner_id';
        END IF;
        IF EXISTS(SELECT 1 FROM coach_l1.payment_orders WHERE owner_id=actor AND mode=input->>'mode' AND status='pending') THEN
            RETURN '{"error":"conflict"}';
        END IF;
        SELECT * INTO desired FROM coach_l1.subscription_plans WHERE code=input->>'plan_code' FOR SHARE;
        current_plan := coach_l1.billing_plan(actor,input->>'mode');
        IF desired.code IS NULL OR desired.tier<=current_plan.tier THEN RETURN '{"error":"invalid"}'; END IF;
        INSERT INTO coach_l1.payment_orders(id,owner_id,request_key,plan_code,amount_toman,mode)
        VALUES(order_id,actor,(input->>'request_key')::uuid,desired.code,desired.price_toman,input->>'mode')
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

CREATE FUNCTION coach_l1.support_ticket(operation text, ticket_id uuid, input jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    actor text := NULLIF(current_setting('app.owner_id',true),'');
    admin boolean := coach_l1.is_coach_admin();
    item coach_l1.support_tickets;
BEGIN
    IF actor IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
    IF operation IN ('admin_list','respond') AND NOT admin THEN RETURN '{"error":"forbidden"}'; END IF;
    IF operation IN ('list','admin_list') THEN
        RETURN (SELECT COALESCE(jsonb_agg(to_jsonb(t)-'responded_by' ORDER BY t.created_at DESC,t.id),'[]')
            FROM (SELECT * FROM coach_l1.support_tickets WHERE (operation='admin_list' OR owner_id=actor)
                  AND (input->>'status' IS NULL OR status=input->>'status')
                  ORDER BY created_at DESC,id LIMIT 100 OFFSET COALESCE((input->>'offset')::integer,0)) t);
    ELSIF operation='create' THEN
        INSERT INTO coach_l1.support_tickets(owner_id,subject,category,message)
        VALUES(actor,input->>'subject',input->>'category',input->>'message') RETURNING * INTO item;
    ELSE
        SELECT * INTO item FROM coach_l1.support_tickets WHERE id=ticket_id AND
            (owner_id=actor OR (operation='respond' AND admin)) FOR UPDATE;
        IF NOT FOUND THEN RETURN NULL; END IF;
        IF operation='edit' THEN
            IF item.status<>'open' THEN RETURN '{"error":"conflict"}'; END IF;
            UPDATE coach_l1.support_tickets SET subject=input->>'subject',category=input->>'category',
                message=input->>'message',updated_at=clock_timestamp() WHERE id=item.id RETURNING * INTO item;
        ELSIF operation='respond' THEN
            UPDATE coach_l1.support_tickets SET status=input->>'status',response=input->>'response',
                responded_by=actor,updated_at=clock_timestamp() WHERE id=item.id RETURNING * INTO item;
        ELSIF operation<>'get' THEN RETURN '{"error":"invalid"}';
        END IF;
    END IF;
    RETURN to_jsonb(item)-'responded_by';
END;
$$;

REVOKE ALL ON FUNCTION coach_l1.billing_plan(text,text), coach_l1.billing_state(text,jsonb),
    coach_l1.billing_payment(text,uuid,jsonb), coach_l1.support_ticket(text,uuid,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.billing_state(text,jsonb), coach_l1.billing_payment(text,uuid,jsonb),
    coach_l1.support_ticket(text,uuid,jsonb) TO history_app;

COMMIT;
