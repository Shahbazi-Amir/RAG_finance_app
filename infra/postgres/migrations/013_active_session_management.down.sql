BEGIN;
DROP FUNCTION auth_l1.complete_session_device_revocation(text,text,bigint,int,uuid[]);
DROP FUNCTION auth_l1.manage_session_devices(text,text,bigint,int,text,uuid,inet,text,text,uuid,boolean);
ALTER TABLE auth_l1.sessions DROP COLUMN idp_revocation_pending, DROP COLUMN idp_session_id, DROP COLUMN browser_kind,
    DROP COLUMN device_kind, DROP COLUMN device_ip, DROP COLUMN device_id;
COMMIT;
