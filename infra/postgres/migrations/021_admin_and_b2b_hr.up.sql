BEGIN;

CREATE TABLE IF NOT EXISTS coach_l1.organizations (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 160),
    slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{0,62}$'),
    k_anonymity_min integer NOT NULL DEFAULT 5 CHECK (k_anonymity_min >= 5),
    created_by text REFERENCES auth_l1.owners(owner_id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE IF NOT EXISTS coach_l1.organization_members (
    org_id bigint NOT NULL REFERENCES coach_l1.organizations(id) ON DELETE CASCADE,
    user_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    role text NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'hr_viewer', 'admin')),
    is_active boolean NOT NULL DEFAULT true,
    joined_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (org_id, user_id)
);
CREATE INDEX IF NOT EXISTS organization_members_user_idx
    ON coach_l1.organization_members (user_id, org_id);

CREATE TABLE IF NOT EXISTS coach_l1.system_settings (
    key text PRIMARY KEY CHECK (key IN ('threshold_version', 'knowledge_sources')),
    value_json jsonb NOT NULL,
    updated_by text REFERENCES auth_l1.owners(owner_id) ON DELETE SET NULL,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK ((key = 'threshold_version' AND jsonb_typeof(value_json) = 'string')
        OR (key = 'knowledge_sources' AND jsonb_typeof(value_json) = 'object'))
);

ALTER TABLE coach_l1.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.organizations FORCE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.organization_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.organization_members FORCE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.system_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.system_settings FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS owner_only ON coach_l1.organization_members;
CREATE POLICY owner_only ON coach_l1.organization_members FOR SELECT TO history_app
    USING (user_id = NULLIF(current_setting('app.owner_id',true),''));
DROP POLICY IF EXISTS member_only ON coach_l1.organizations;
CREATE POLICY member_only ON coach_l1.organizations FOR SELECT TO history_app
    USING (EXISTS (SELECT 1 FROM coach_l1.organization_members m
                   WHERE m.org_id = id AND m.user_id = NULLIF(current_setting('app.owner_id',true),'')
                     AND m.is_active));
GRANT SELECT ON coach_l1.organizations, coach_l1.organization_members TO history_app;

-- The migration owner owns the narrowly scoped SECURITY DEFINER entry points below.
-- history_app retains only its owner-scoped policies and cannot assume that role.
DO $$
DECLARE relation regclass;
BEGIN
    IF current_user = 'history_app' THEN
        RAISE EXCEPTION 'administrative migration requires the migration owner';
    END IF;
    FOREACH relation IN ARRAY ARRAY[
        'coach_l1.organizations'::regclass, 'coach_l1.organization_members'::regclass,
        'coach_l1.system_settings'::regclass
    ] LOOP
        EXECUTE format('DROP POLICY IF EXISTS coach_management ON %s', relation);
        EXECUTE format('CREATE POLICY coach_management ON %s TO %I USING (true) WITH CHECK (true)',
                       relation, current_user);
    END LOOP;
    FOREACH relation IN ARRAY ARRAY[
        'auth_l1.owners'::regclass, 'coach_l1.financial_snapshots'::regclass,
        'coach_l1.assessment_attempts'::regclass, 'coach_l1.action_tasks'::regclass
    ] LOOP
        EXECUTE format('DROP POLICY IF EXISTS coach_management_read ON %s', relation);
        EXECUTE format('CREATE POLICY coach_management_read ON %s FOR SELECT TO %I USING (true)',
                       relation, current_user);
    END LOOP;
END;
$$;

CREATE OR REPLACE FUNCTION coach_l1.is_coach_admin()
RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT EXISTS (
        SELECT 1 FROM coach_l1.organization_members
        WHERE user_id = NULLIF(current_setting('app.owner_id',true),'')
          AND is_active AND role = 'admin'
    );
$$;

CREATE OR REPLACE FUNCTION coach_l1.coach_access()
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT jsonb_build_object(
        'admin', coach_l1.is_coach_admin(),
        'organizations', COALESCE((
            SELECT jsonb_agg(jsonb_build_object('slug', o.slug, 'name', o.name) ORDER BY o.slug)
            FROM coach_l1.organization_members m
            JOIN coach_l1.organizations o ON o.id = m.org_id
            WHERE m.user_id = NULLIF(current_setting('app.owner_id',true),'')
              AND m.is_active AND m.role IN ('hr_viewer', 'admin')
        ), '[]'::jsonb)
    );
$$;

CREATE OR REPLACE FUNCTION coach_l1.coach_admin_settings(changes jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    IF NOT coach_l1.is_coach_admin() THEN RETURN NULL; END IF;
    IF changes IS NOT NULL THEN
        INSERT INTO coach_l1.system_settings (key, value_json, updated_by)
        SELECT key, value, NULLIF(current_setting('app.owner_id',true),'')
        FROM jsonb_each(changes)
        ON CONFLICT (key) DO UPDATE SET value_json = EXCLUDED.value_json,
            updated_by = EXCLUDED.updated_by, updated_at = clock_timestamp();
    END IF;
    RETURN COALESCE((SELECT jsonb_object_agg(key, value_json) FROM coach_l1.system_settings), '{}'::jsonb);
END;
$$;

CREATE OR REPLACE FUNCTION coach_l1.coach_admin_overview()
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    IF NOT coach_l1.is_coach_admin() THEN RETURN NULL; END IF;
    RETURN jsonb_build_object(
        'users', (SELECT COUNT(*) FROM auth_l1.owners),
        'profiles', (SELECT COUNT(DISTINCT owner_id) FROM coach_l1.financial_snapshots),
        'submitted_assessments', (SELECT COUNT(*) FROM coach_l1.assessment_attempts WHERE status = 'submitted'),
        'action_completion_rate', (SELECT COALESCE(
            round(100.0 * COUNT(*) FILTER (WHERE is_completed) / NULLIF(COUNT(*), 0), 1), 0)
            FROM coach_l1.action_tasks),
        'knowledge_sources', COALESCE(
            (SELECT value_json FROM coach_l1.system_settings WHERE key = 'knowledge_sources'),
            '{"status":"unconfigured"}'::jsonb)
    );
END;
$$;

CREATE OR REPLACE FUNCTION coach_l1.coach_admin_users(after_user text)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    IF NOT coach_l1.is_coach_admin() THEN RETURN NULL; END IF;
    RETURN (
        WITH page AS MATERIALIZED (
            SELECT owner_id FROM auth_l1.owners
            WHERE owner_id COLLATE "C" > COALESCE(after_user, '') COLLATE "C"
            ORDER BY owner_id COLLATE "C" LIMIT 51
        ), items AS (
            SELECT p.owner_id AS user_id,
                   EXISTS (SELECT 1 FROM coach_l1.financial_snapshots f WHERE f.owner_id = p.owner_id) AS has_profile,
                   (SELECT COUNT(*) FROM coach_l1.assessment_attempts a
                    WHERE a.user_id = p.owner_id AND a.status = 'submitted') AS submitted_assessments,
                   (SELECT COUNT(*) FROM coach_l1.action_tasks t
                    WHERE t.user_id = p.owner_id AND t.is_completed) AS completed_actions,
                   COALESCE((
                       SELECT jsonb_agg(jsonb_build_object('org_slug', o.slug, 'org_name', o.name,
                                                           'role', m.role, 'is_active', m.is_active) ORDER BY o.slug)
                       FROM coach_l1.organization_members m JOIN coach_l1.organizations o ON o.id = m.org_id
                       WHERE m.user_id = p.owner_id
                   ), '[]'::jsonb) AS memberships
            FROM (SELECT owner_id FROM page ORDER BY owner_id COLLATE "C" LIMIT 50) p
        )
        SELECT jsonb_build_object(
            'items', COALESCE(jsonb_agg(to_jsonb(items) ORDER BY user_id COLLATE "C"), '[]'::jsonb),
            'next_cursor', CASE WHEN (SELECT COUNT(*) FROM page) > 50 THEN MAX(user_id COLLATE "C") END
        ) FROM items
    );
END;
$$;

CREATE OR REPLACE FUNCTION coach_l1.coach_update_member(
    target_user text, target_org text, new_role text, new_active boolean
)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    caller text := NULLIF(current_setting('app.owner_id',true),'');
    organization bigint;
    changed coach_l1.organization_members;
BEGIN
    -- Serialize role/status edits, including concurrent edits of administrators.
    PERFORM pg_advisory_xact_lock(2100, 1);
    IF NOT coach_l1.is_coach_admin() OR target_user = caller THEN RETURN NULL; END IF;
    SELECT o.id INTO organization FROM coach_l1.organizations o
    WHERE o.slug = target_org OR (
        target_org IS NULL AND EXISTS (
            SELECT 1 FROM coach_l1.organization_members m
            WHERE m.org_id = o.id AND m.user_id = target_user
        )
    )
    ORDER BY o.slug LIMIT 1;
    IF organization IS NULL OR NOT EXISTS (
        SELECT 1 FROM coach_l1.organization_members
        WHERE org_id = organization AND user_id = target_user
    ) THEN RETURN '{}'::jsonb; END IF;
    UPDATE coach_l1.organization_members
    SET role = COALESCE(new_role, role), is_active = COALESCE(new_active, is_active)
    WHERE org_id = organization AND user_id = target_user RETURNING * INTO changed;
    RETURN jsonb_build_object(
        'user_id', changed.user_id, 'org_slug', (SELECT slug FROM coach_l1.organizations WHERE id = organization),
        'role', changed.role, 'is_active', changed.is_active
    );
END;
$$;

CREATE OR REPLACE FUNCTION coach_l1.coach_hr_report(requested_org text)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    organization bigint;
    minimum integer;
    report jsonb;
BEGIN
    SELECT o.id, o.k_anonymity_min INTO organization, minimum
    FROM coach_l1.organization_members m JOIN coach_l1.organizations o ON o.id = m.org_id
    WHERE m.user_id = NULLIF(current_setting('app.owner_id',true),'') AND m.is_active
      AND m.role IN ('hr_viewer', 'admin') AND (requested_org IS NULL OR o.slug = requested_org)
    ORDER BY o.slug LIMIT 1;
    IF NOT FOUND THEN RETURN NULL; END IF;

    WITH roster AS MATERIALIZED (
        SELECT user_id FROM coach_l1.organization_members WHERE org_id = organization AND is_active
    ), contributors AS (
        SELECT metric.data, profile.data AS profile_data
        FROM roster r
        LEFT JOIN LATERAL (
            SELECT computed_metrics AS data, created_at AS at
            FROM coach_l1.financial_snapshots WHERE owner_id = r.user_id ORDER BY id DESC LIMIT 1
        ) profile ON true
        LEFT JOIN LATERAL (
            SELECT computed_result_json AS data, submitted_at AS at
            FROM coach_l1.assessment_attempts WHERE user_id = r.user_id AND status = 'submitted'
            ORDER BY submitted_at DESC, version_id DESC LIMIT 1
        ) assessment ON true
        CROSS JOIN LATERAL (
            SELECT CASE WHEN assessment.data IS NOT NULL AND (profile.at IS NULL OR assessment.at >= profile.at)
                        THEN assessment.data ELSE profile.data END AS data
        ) metric
        WHERE jsonb_typeof(metric.data->'score') = 'number'
          AND metric.data->>'status' IN ('سبز', 'زرد', 'قرمز')
    ), aggregates AS (
        SELECT COUNT(*) AS n, round(avg((data->>'score')::numeric), 1) AS score,
            COUNT(*) FILTER (WHERE data->>'status' = 'سبز') AS green,
            COUNT(*) FILTER (WHERE data->>'status' = 'زرد') AS yellow,
            COUNT(*) FILTER (WHERE data->>'status' = 'قرمز') AS red,
            COUNT(*) FILTER (WHERE COALESCE((profile_data->'gaps'->>'installment_reduction_toman')::numeric, 0) > 0) AS debt,
            COUNT(*) FILTER (WHERE COALESCE((profile_data->'gaps'->>'monthly_savings_shortfall_toman')::numeric, 0) > 0) AS savings,
            COUNT(*) FILTER (WHERE COALESCE((profile_data->'gaps'->>'emergency_fund_shortfall_toman')::numeric, 0) > 0) AS emergency
        FROM contributors
        HAVING COUNT(*) >= 5 AND COUNT(*) >= minimum
    )
    SELECT jsonb_build_object(
        'suppressed', false,
        'participation_rate', round(100.0 * n / (SELECT COUNT(*) FROM roster), 1),
        'average_score', score,
        'distribution', jsonb_build_object(
            'green', round(100.0 * green / n, 1), 'yellow', round(100.0 * yellow / n, 1),
            'red', round(100.0 * red / n, 1)),
        'priorities', to_jsonb(array_remove(ARRAY[
            CASE WHEN debt >= minimum THEN 'debt' END,
            CASE WHEN savings >= minimum THEN 'savings' END,
            CASE WHEN emergency >= minimum THEN 'emergency' END
        ], NULL))
    ) INTO report FROM aggregates;
    RETURN COALESCE(report, jsonb_build_object('suppressed', true, 'min_required', minimum));
END;
$$;

REVOKE ALL ON FUNCTION coach_l1.is_coach_admin() FROM PUBLIC;
REVOKE ALL ON FUNCTION coach_l1.coach_access() FROM PUBLIC;
REVOKE ALL ON FUNCTION coach_l1.coach_admin_settings(jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION coach_l1.coach_admin_overview() FROM PUBLIC;
REVOKE ALL ON FUNCTION coach_l1.coach_admin_users(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION coach_l1.coach_update_member(text,text,text,boolean) FROM PUBLIC;
REVOKE ALL ON FUNCTION coach_l1.coach_hr_report(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.coach_access(), coach_l1.coach_admin_settings(jsonb),
    coach_l1.coach_admin_overview(), coach_l1.coach_admin_users(text),
    coach_l1.coach_update_member(text,text,text,boolean), coach_l1.coach_hr_report(text) TO history_app;

COMMIT;
