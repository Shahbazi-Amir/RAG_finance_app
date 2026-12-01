-- Synthetic PostgreSQL assertions. No network or provider calls.
BEGIN;
DO $$
DECLARE
 n integer;
 d text;
 a uuid;
 r uuid;
 result jsonb;
 marked timestamptz;
 start_time timestamptz := clock_timestamp();
BEGIN
 INSERT INTO auth_l1.owners(owner_id) VALUES ('policy012-owner'),('policy012-other');
 INSERT INTO auth_l1.identity_links(issuer,subject,owner_id)
   VALUES ('urn:policy012','fixture','policy012-owner');

 FOR n IN 1..4 LOOP
   a := gen_random_uuid();
   d := lpad(n::text,64,'0');
   INSERT INTO auth_l1.initial_login_attempts(
     attempt_id,bff_principal,bff_attempt_id,start_key,request_sha256,state_sha256,
     initiator_sha256,expected_issuer,pkce_envelope,nonce_envelope,state,expires_at)
   VALUES(a,'policy012',gen_random_uuid(),n::text,repeat('a',64),d,
     repeat('b',64),'urn:policy012',decode(repeat('00',32),'hex'),
     decode(repeat('00',32),'hex'),'EXCHANGE_STARTED',clock_timestamp()+interval '2 minutes');
   result:=auth_l1.issue_initial_login_pending(a,'policy012',repeat('b',64),
     'policy012-owner','urn:policy012','fixture',0,d,2592000,7776000);
   r := (result->>'receipt_id')::uuid;
   IF result->>'issue_status'<>'ISSUED_PENDING_BINDING' OR r IS NULL
      OR NOT auth_l1.ack_initial_login_binding(a,r,'policy012',repeat('b',64),
          'policy012-owner',0,repeat('c',64)) THEN
     RAISE EXCEPTION '012 issue or ACK failed';
   END IF;
   IF n<4 AND (SELECT count(*) FROM auth_l1.sessions
             WHERE owner_id='policy012-owner' AND status='active')<>n THEN
     RAISE EXCEPTION '012 early eviction';
   END IF;
 END LOOP;

 IF (SELECT array_agg(status ORDER BY digest_sha256) FROM auth_l1.sessions
       WHERE owner_id='policy012-owner') IS DISTINCT FROM
    ARRAY['revoked','active','active','active'] THEN
   RAISE EXCEPTION '012 FIFO evicted the wrong session';
 END IF;
 IF auth_l1.admit_session_fenced('policy012-other',d,0,0) THEN
   RAISE EXCEPTION '012 cross-owner admission';
 END IF;
 IF EXISTS (SELECT 1 FROM auth_l1.sessions WHERE owner_id='policy012-owner'
     AND (idle_seconds<>2592000 OR absolute_expires_at-created_at<>interval '2160 hours')) THEN
   RAISE EXCEPTION '012 lifetime policy mismatch';
 END IF;
 UPDATE auth_l1.sessions SET created_at=start_time-interval '31 days',
    last_activity_at=start_time-interval '1 minute',absolute_expires_at=start_time+interval '1 day',
    idle_expires_at=start_time+interval '1 hour' WHERE digest_sha256=d;
 IF NOT auth_l1.admit_session_fenced('policy012-owner',d,0,0) THEN
   RAISE EXCEPTION '012 active session not admitted';
 END IF;
 SELECT last_activity_at INTO marked FROM auth_l1.sessions WHERE digest_sha256=d;
 IF marked<start_time OR NOT EXISTS(SELECT 1 FROM auth_l1.sessions
     WHERE digest_sha256=d AND idle_expires_at=absolute_expires_at) THEN
   RAISE EXCEPTION '012 idle did not renew to the absolute cap';
 END IF;
 IF NOT auth_l1.revoke_one(d,0) OR auth_l1.admit_session_fenced('policy012-owner',d,0,0)
    OR NOT auth_l1.admit_session_fenced('policy012-owner',lpad('3',64,'0'),0,0) THEN
   RAISE EXCEPTION '012 device-scoped revocation failed';
 END IF;
END $$;
ROLLBACK;
