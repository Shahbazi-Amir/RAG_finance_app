BEGIN;
CREATE FUNCTION auth_l1.valid_idp_session_id(value text) RETURNS boolean
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog
AS $$
    SELECT coalesce(length(value) BETWEEN 8 AND 128
        AND value COLLATE "C" !~ '[^A-Za-z0-9_~-]', false);
$$;
ALTER TABLE auth_l1.sessions
    ALTER COLUMN idp_session_id TYPE text USING idp_session_id::text,
    ADD CONSTRAINT sessions_idp_session_id_shape
        CHECK (idp_session_id IS NULL OR auth_l1.valid_idp_session_id(idp_session_id));

DROP FUNCTION auth_l1.manage_session_devices(text,text,bigint,int,text,uuid,inet,text,text,uuid,boolean);
DROP FUNCTION auth_l1.complete_session_device_revocation(text,text,bigint,int,uuid[]);

CREATE FUNCTION auth_l1.manage_session_devices(
    p_owner text, p_digest text, p_epoch bigint, p_generation int,
    p_action text, p_target uuid, p_ip inet, p_device text, p_browser text, p_idp text,
    p_idp_available boolean
) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER VOLATILE SET search_path = pg_catalog
AS $$
DECLARE
    now_at timestamptz;
    changed int;
    legacy_count int;
    idp_sessions jsonb;
BEGIN
    IF p_action IS NULL OR p_action NOT IN ('list','register','revoke','revoke_others')
       OR ((p_action = 'revoke') IS DISTINCT FROM (p_target IS NOT NULL))
       OR (p_idp IS NOT NULL AND NOT auth_l1.valid_idp_session_id(p_idp))
       OR (p_action <> 'register' AND (p_ip IS NOT NULL OR p_device IS NOT NULL
           OR p_browser IS NOT NULL OR p_idp IS NOT NULL)) THEN
        RAISE EXCEPTION 'INVALID_SESSION_DEVICE_ACTION' USING ERRCODE = '22023';
    END IF;
    -- The signed transaction already acquires these locks in owner-first order.
    -- Serialize concurrent mutations with 012 issue/ACK and expiry admission.
    IF p_action <> 'list' THEN
        PERFORM 1 FROM auth_l1.owners WHERE owner_id=p_owner FOR UPDATE NOWAIT;
    END IF;
    IF NOT auth_l1.admit_session_fenced(p_owner,p_digest,p_epoch,p_generation) THEN
        RETURN NULL;
    END IF;
    now_at := clock_timestamp();
    IF p_action = 'register' THEN
        UPDATE auth_l1.sessions SET device_ip=p_ip, device_kind=p_device,
            browser_kind=p_browser, idp_session_id=p_idp
          WHERE digest_sha256=p_digest AND owner_id=p_owner
            AND device_kind IS NULL AND browser_kind IS NULL;
        RETURN jsonb_build_object('registered', FOUND OR EXISTS (
            SELECT 1 FROM auth_l1.sessions
             WHERE digest_sha256=p_digest AND owner_id=p_owner
               AND idp_session_id IS NOT DISTINCT FROM p_idp
        ));
    ELSIF p_action = 'list' THEN
        RETURN COALESCE((
          SELECT jsonb_agg(jsonb_build_object(
            'session_id',device_id,'ip',host(device_ip),
            'device',device_kind,'browser',browser_kind,'created_at',created_at,
            'last_activity_at',last_activity_at,'is_current',digest_sha256=p_digest)
            ORDER BY created_at DESC,device_id)
          FROM auth_l1.sessions
          WHERE owner_id=p_owner AND session_epoch=p_epoch AND status='active'
            AND idle_expires_at>now_at AND absolute_expires_at>now_at
        ), '[]'::jsonb);
    END IF;
    -- Retain the IdP binding for a retry if transport fails after Product commit.
    SELECT COALESCE(jsonb_agg(DISTINCT target.idp_session_id), '[]'::jsonb) INTO idp_sessions
      FROM auth_l1.sessions target
      WHERE target.owner_id=p_owner AND target.session_epoch=p_epoch
        AND target.digest_sha256<>p_digest AND target.idp_session_id IS NOT NULL
        AND (p_action='revoke_others' OR target.device_id=p_target)
        AND (target.status='active' OR target.idp_revocation_pending)
        AND target.idle_expires_at>now_at AND target.absolute_expires_at>now_at
        AND NOT EXISTS (
          SELECT 1 FROM auth_l1.sessions survivor
          WHERE survivor.idp_session_id=target.idp_session_id AND survivor.status='active'
            AND survivor.idle_expires_at>now_at AND survivor.absolute_expires_at>now_at
            AND (survivor.owner_id<>p_owner OR survivor.session_epoch<>p_epoch
              OR survivor.digest_sha256=p_digest OR (p_action='revoke' AND survivor.device_id<>p_target))
        );
    IF idp_sessions <> '[]'::jsonb AND p_idp_available IS DISTINCT FROM true THEN
        RETURN jsonb_build_object('idp_unavailable',true);
    END IF;
    WITH revoked AS (
    UPDATE auth_l1.sessions SET status='revoked', idp_revocation_pending=COALESCE(
      idp_sessions ? idp_session_id::text,false)
      WHERE owner_id=p_owner AND session_epoch=p_epoch AND digest_sha256<>p_digest
        AND status='active' AND idle_expires_at>now_at AND absolute_expires_at>now_at
        AND (p_action='revoke_others' OR device_id=p_target)
      RETURNING idp_session_id
    )
    SELECT count(*), count(*) FILTER (WHERE idp_session_id IS NULL)
    INTO changed, legacy_count FROM revoked;
    RETURN jsonb_build_object('revoked',changed,'idp_sessions',idp_sessions,
                              'legacy_unbound',legacy_count);
END;
$$;
REVOKE ALL ON FUNCTION auth_l1.manage_session_devices(text,text,bigint,int,text,uuid,inet,text,text,text,boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth_l1.manage_session_devices(text,text,bigint,int,text,uuid,inet,text,text,text,boolean) TO history_app;
CREATE FUNCTION auth_l1.complete_session_device_revocation(
    p_owner text,p_digest text,p_epoch bigint,p_generation int,p_ids text[]
) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER VOLATILE SET search_path = pg_catalog
AS $$
BEGIN
    IF p_ids IS NULL OR EXISTS (SELECT 1 FROM unnest(p_ids) AS ids(id)
                               WHERE NOT auth_l1.valid_idp_session_id(id)) THEN
        RAISE EXCEPTION 'INVALID_IDP_SESSION_ID' USING ERRCODE = '22023';
    END IF;
    IF auth_l1.admit_session_fenced(p_owner,p_digest,p_epoch,p_generation) THEN
        UPDATE auth_l1.sessions SET idp_revocation_pending=false
          WHERE owner_id=p_owner AND session_epoch=p_epoch AND digest_sha256<>p_digest
            AND idp_revocation_pending AND idp_session_id=ANY(p_ids);
    END IF;
END;
$$;
REVOKE ALL ON FUNCTION auth_l1.complete_session_device_revocation(text,text,bigint,int,text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION auth_l1.complete_session_device_revocation(text,text,bigint,int,text[]) TO history_app;
COMMIT;
