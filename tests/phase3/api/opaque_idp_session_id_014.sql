BEGIN;
-- Match the existing signed Product bridge in disposable schema-only databases.
GRANT USAGE ON SCHEMA auth_l1 TO history_app;
GRANT EXECUTE ON FUNCTION auth_l1.admit_session_fenced(text,text,bigint,integer) TO history_app;
INSERT INTO auth_l1.owners(owner_id) VALUES ('policy014-a'),('policy014-b');
INSERT INTO auth_l1.sessions (
 digest_sha256,owner_id,session_epoch,generation,status,created_at,last_activity_at,
 idle_expires_at,absolute_expires_at,idle_seconds,sliding_policy,device_id
) SELECT repeat(d,64),owner,0,0,'active',now(),now(),now()+interval '10 minutes',
 now()+interval '1 hour',600,true,target::uuid
FROM (VALUES ('a','policy014-a','00000000-0000-4000-8000-000000000001'),
 ('b','policy014-a','00000000-0000-4000-8000-000000000002'),
 ('c','policy014-a','00000000-0000-4000-8000-000000000003'),
 ('d','policy014-b','00000000-0000-4000-8000-000000000004')) s(d,owner,target);
SET LOCAL ROLE history_app;
DO $$
DECLARE r jsonb;
BEGIN
 IF has_table_privilege(current_user,'auth_l1.sessions','SELECT')
    OR has_table_privilege(current_user,'auth_l1.sessions','UPDATE') THEN
   RAISE EXCEPTION '014 granted direct session table access';
 END IF;
 r:=auth_l1.manage_session_devices('policy014-a',repeat('a',64),0,0,'list',NULL,NULL,NULL,NULL,NULL,false);
 IF jsonb_array_length(r)<>3 OR EXISTS (
   SELECT 1 FROM jsonb_array_elements(r) x WHERE x ? 'idp_session_id' OR x ? 'digest_sha256'
 ) OR NOT EXISTS(SELECT 1 FROM jsonb_array_elements(r) x WHERE x @> '{"is_current":true}') THEN
   RAISE EXCEPTION '014 list leaked or lost data';
 END IF;
 r:=auth_l1.manage_session_devices('policy014-a',repeat('a',64),0,0,'revoke',
    '00000000-0000-4000-8000-000000000004',NULL,NULL,NULL,NULL,false);
 IF (r->>'revoked')::int<>0 OR NOT auth_l1.admit_session_fenced('policy014-b',repeat('d',64),0,0) THEN
   RAISE EXCEPTION '014 cross-owner mutation';
 END IF;
 IF NOT auth_l1.valid_idp_session_id('00000000-0000-4000-8000-000000000010')
   OR NOT auth_l1.valid_idp_session_id('Keycloak_26-opaque-ID_01')
   OR EXISTS (SELECT 1 FROM unnest(ARRAY['','tooShort','abcdefgh/ijk','abcdefgh..ij',
       'abcdefgh?ij','abcdefgh#ij', E'abcdefgh\n',NULL]) id
       WHERE auth_l1.valid_idp_session_id(id)) THEN
   RAISE EXCEPTION '014 invalid validator result';
 END IF;
 BEGIN
   PERFORM auth_l1.manage_session_devices('policy014-a',repeat('b',64),0,0,'register',NULL,
    '192.0.2.1','mobile','Firefox','abcdefgh/ijk',false);
   RAISE EXCEPTION '014 invalid ID passed to registration';
 EXCEPTION WHEN invalid_parameter_value THEN NULL;
 END;
 r:=auth_l1.manage_session_devices('policy014-a',repeat('a',64),0,0,'register',NULL,
    '192.0.2.1','desktop','Firefox','00000000-0000-4000-8000-000000000010',false);
 IF r IS DISTINCT FROM '{"registered":true}'::jsonb THEN
   RAISE EXCEPTION '014 UUID registration failed';
 END IF;
 r:=auth_l1.manage_session_devices('policy014-a',repeat('b',64),0,0,'register',NULL,
    '192.0.2.1','mobile','Firefox','Keycloak_26-opaque-ID_01',false);
 IF r IS DISTINCT FROM '{"registered":true}'::jsonb THEN
   RAISE EXCEPTION '014 opaque registration failed';
 END IF;
 r:=auth_l1.manage_session_devices('policy014-a',repeat('a',64),0,0,'revoke',
    '00000000-0000-4000-8000-000000000002',NULL,NULL,NULL,NULL,false);
 IF NOT (r @> '{"idp_unavailable":true}') OR NOT auth_l1.admit_session_fenced('policy014-a',repeat('b',64),0,0) THEN
   RAISE EXCEPTION '014 unprovisioned IdP mutation';
 END IF;
 r:=auth_l1.manage_session_devices('policy014-a',repeat('a',64),0,0,'revoke',
    '00000000-0000-4000-8000-000000000002',NULL,NULL,NULL,NULL,true);
 IF (r->>'revoked')::int<>1 OR r->'idp_sessions' <> '["Keycloak_26-opaque-ID_01"]'::jsonb
   OR auth_l1.admit_session_fenced('policy014-a',repeat('b',64),0,0)
   OR NOT auth_l1.admit_session_fenced('policy014-a',repeat('a',64),0,0) THEN
   RAISE EXCEPTION '014 single revocation';
 END IF;
 PERFORM auth_l1.complete_session_device_revocation('policy014-a',repeat('a',64),0,0,
    ARRAY['Keycloak_26-opaque-ID_01']);
 r:=auth_l1.manage_session_devices('policy014-a',repeat('a',64),0,0,'revoke_others',NULL,NULL,NULL,NULL,NULL,true);
 IF (r->>'revoked')::int<>1 OR (r->>'legacy_unbound')::int<>1 OR auth_l1.admit_session_fenced('policy014-a',repeat('c',64),0,0)
   OR NOT auth_l1.admit_session_fenced('policy014-a',repeat('a',64),0,0)
   OR NOT auth_l1.admit_session_fenced('policy014-b',repeat('d',64),0,0) THEN
   RAISE EXCEPTION '014 other devices revocation';
 END IF;
END $$;
ROLLBACK;
