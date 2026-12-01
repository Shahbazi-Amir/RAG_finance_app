-- Additive device-session policy. Ownership and grants of the replaced functions stay intact.
BEGIN;

ALTER TABLE auth_l1.sessions ADD COLUMN IF NOT EXISTS sliding_policy boolean NOT NULL DEFAULT false;
ALTER TABLE auth_l1.sessions DROP CONSTRAINT sessions_idle_seconds_check;
ALTER TABLE auth_l1.sessions ADD CONSTRAINT sessions_idle_seconds_check
 CHECK(idle_seconds > 0 AND idle_seconds <= 7776000);

CREATE OR REPLACE FUNCTION auth_l1.issue_initial_login_pending(
 p_attempt uuid,p_principal text,p_initiator_sha256 text,p_owner text,
 p_issuer text,p_subject text,p_epoch bigint,p_digest text,
 p_idle_seconds integer,p_absolute_seconds integer
) RETURNS jsonb LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog AS $$
DECLARE o record; a record; mapped_owner text; issued_receipt uuid;
        now_db timestamptz; absolute_deadline timestamptz;
BEGIN
 IF p_attempt IS NULL OR p_principal IS NULL OR p_initiator_sha256 IS NULL
    OR p_owner IS NULL OR length(btrim(p_owner))=0
    OR p_issuer IS NULL OR p_subject IS NULL OR length(p_subject) NOT BETWEEN 1 AND 255
    OR p_epoch IS NULL OR p_epoch<0
    OR p_digest IS NULL OR p_digest !~ '^[0-9a-f]{64}$'
    OR p_idle_seconds IS NULL OR p_idle_seconds NOT BETWEEN 1 AND 7776000
    OR p_absolute_seconds IS NULL OR p_absolute_seconds<p_idle_seconds
    OR p_absolute_seconds>7776000 THEN
  RAISE EXCEPTION 'LOGIN_ISSUE_INVALID' USING ERRCODE='P0001';
 END IF;
 LOCK TABLE auth_l1.owners IN ACCESS SHARE MODE;
 -- Noncommitted attempt or claim must NOT wait for another worker's COMMIT.
 PERFORM 1 FROM auth_l1.initial_login_attempts
  WHERE attempt_id=p_attempt AND bff_principal=p_principal
    AND initiator_sha256=p_initiator_sha256 AND state='EXCHANGE_STARTED';
 IF NOT FOUND THEN
  RAISE EXCEPTION 'LOGIN_ISSUE_UNCOMMITTED_OR_INVALID' USING ERRCODE='P0001';
 END IF;
 SELECT * INTO o FROM auth_l1.owners WHERE owner_id=p_owner FOR UPDATE;
 IF NOT FOUND OR o.state<>'active' OR o.reset_gate<>'open'
    OR o.session_epoch IS DISTINCT FROM p_epoch THEN
  RAISE EXCEPTION 'LOGIN_OWNER_EPOCH_OR_GATE_DENIED' USING ERRCODE='P0001';
 END IF;
 SELECT * INTO a FROM auth_l1.initial_login_attempts
  WHERE attempt_id=p_attempt FOR UPDATE;
 IF NOT FOUND OR a.state<>'EXCHANGE_STARTED'
    OR a.bff_principal IS DISTINCT FROM p_principal
    OR a.initiator_sha256 IS DISTINCT FROM p_initiator_sha256
    OR a.expected_issuer IS DISTINCT FROM p_issuer
    OR clock_timestamp()>=a.expires_at OR a.session_digest IS NOT NULL THEN
  RAISE EXCEPTION 'LOGIN_ISSUE_ALREADY_CLAIMED_OR_EXPIRED' USING ERRCODE='P0001';
 END IF;
 SELECT owner_id INTO mapped_owner FROM auth_l1.identity_links
 WHERE issuer=p_issuer AND subject=p_subject;
 IF NOT FOUND OR mapped_owner IS DISTINCT FROM p_owner THEN
  RAISE EXCEPTION 'LOGIN_VERIFIED_OWNER_MISMATCH' USING ERRCODE='P0001';
 END IF;
 now_db:=clock_timestamp();
 absolute_deadline:=now_db+make_interval(secs=>p_absolute_seconds);
 issued_receipt:=gen_random_uuid();
 INSERT INTO auth_l1.sessions(
   digest_sha256,owner_id,session_epoch,generation,status,created_at,
   last_activity_at,idle_expires_at,absolute_expires_at,idle_seconds,sliding_policy)
 VALUES(p_digest,p_owner,p_epoch,0,'PENDING_BINDING',now_db,now_db,
   LEAST(now_db+make_interval(secs=>p_idle_seconds),absolute_deadline),
   absolute_deadline,p_idle_seconds,true);
 UPDATE auth_l1.initial_login_attempts SET
   state='ISSUED_PENDING_BINDING',state_version=state_version+1,
   session_digest=p_digest,receipt_id=issued_receipt,
   owner_id=p_owner,issued_epoch=p_epoch,issued_at=now_db
 WHERE attempt_id=p_attempt;
 RETURN jsonb_build_object(
   'issue_status','ISSUED_PENDING_BINDING','attempt_id',p_attempt,
   'receipt_id',issued_receipt,'owner_id',p_owner,'epoch',p_epoch,
   'generation',0,'idle_expires_at',
       LEAST(now_db+make_interval(secs=>p_idle_seconds),absolute_deadline),
   'absolute_expires_at',absolute_deadline);
END $$;

CREATE OR REPLACE FUNCTION auth_l1.ack_initial_login_binding(
 p_attempt uuid,p_receipt uuid,p_principal text,p_initiator_sha256 text,
 p_owner text,p_epoch bigint,p_alias_sha256 text
) RETURNS boolean LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog AS $$
DECLARE o record; a record; s record; scoped_owner text; now_db timestamptz;
BEGIN
 IF p_attempt IS NULL OR p_receipt IS NULL OR p_principal IS NULL
    OR p_initiator_sha256 IS NULL OR p_owner IS NULL
    OR p_epoch IS NULL OR p_epoch<0
    OR p_alias_sha256 IS NULL OR p_alias_sha256 !~ '^[0-9a-f]{64}$' THEN
  RAISE EXCEPTION 'LOGIN_ACK_INVALID' USING ERRCODE='P0001';
 END IF;
 LOCK TABLE auth_l1.owners IN ACCESS SHARE MODE;
 SELECT owner_id INTO scoped_owner FROM auth_l1.initial_login_attempts
 WHERE attempt_id=p_attempt AND receipt_id=p_receipt
   AND bff_principal=p_principal AND initiator_sha256=p_initiator_sha256;
 IF NOT FOUND OR scoped_owner IS DISTINCT FROM p_owner THEN
  RAISE EXCEPTION 'LOGIN_ACK_SCOPE_DENIED' USING ERRCODE='P0001';
 END IF;
 SELECT * INTO o FROM auth_l1.owners WHERE owner_id=p_owner FOR UPDATE;
 SELECT * INTO a FROM auth_l1.initial_login_attempts
 WHERE attempt_id=p_attempt FOR UPDATE;
 IF NOT FOUND OR a.owner_id IS DISTINCT FROM p_owner
    OR a.receipt_id IS DISTINCT FROM p_receipt
    OR a.bff_principal IS DISTINCT FROM p_principal
    OR a.initiator_sha256 IS DISTINCT FROM p_initiator_sha256
    OR a.issued_epoch IS DISTINCT FROM p_epoch THEN
  RAISE EXCEPTION 'LOGIN_ACK_SCOPE_DENIED' USING ERRCODE='P0001';
 END IF;
 SELECT * INTO s FROM auth_l1.sessions WHERE digest_sha256=a.session_digest FOR UPDATE;
 now_db:=clock_timestamp();
 IF s.digest_sha256 IS NULL OR s.owner_id IS DISTINCT FROM p_owner
    OR s.session_epoch IS DISTINCT FROM p_epoch
    OR o.state<>'active' OR o.reset_gate<>'open'
    OR o.session_epoch IS DISTINCT FROM p_epoch
    OR now_db>=s.idle_expires_at OR now_db>=s.absolute_expires_at THEN
  RAISE EXCEPTION 'LOGIN_ACK_STALE_OR_REVOKED' USING ERRCODE='P0001';
 END IF;
 IF a.state='ACTIVE' AND s.status='active'
    AND a.alias_sha256=p_alias_sha256 THEN
  RETURN true; -- Same receipt and alias idempotency, never re-issue.
 END IF;
 IF a.state<>'ISSUED_PENDING_BINDING' OR s.status<>'PENDING_BINDING'
    OR now_db>=a.expires_at OR a.alias_sha256 IS NOT NULL THEN
  RAISE EXCEPTION 'LOGIN_ACK_CONFLICT' USING ERRCODE='P0001';
 END IF;
 UPDATE auth_l1.sessions SET status='active' WHERE digest_sha256=a.session_digest;
 -- The owner lock serializes ACKs. Keep the just-acknowledged session
 -- plus the two most recent previously active sessions (FIFO eviction).
 UPDATE auth_l1.sessions SET status='revoked' WHERE digest_sha256 IN (
  SELECT x.digest_sha256 FROM auth_l1.sessions x
  WHERE x.owner_id=p_owner AND x.session_epoch=p_epoch AND x.status='active'
    AND x.digest_sha256<>a.session_digest
    AND x.idle_expires_at>now_db AND x.absolute_expires_at>now_db
  ORDER BY x.created_at DESC,x.digest_sha256 DESC
  OFFSET 2
 );
 UPDATE auth_l1.initial_login_attempts
 SET state='ACTIVE',alias_sha256=p_alias_sha256,acked_at=now_db,
     state_version=state_version+1 WHERE attempt_id=p_attempt;
 RETURN true;
END $$;

CREATE OR REPLACE FUNCTION auth_l1.admit_session_fenced(
 p_owner text, p_digest text, p_epoch bigint, p_generation integer
) RETURNS boolean
LANGUAGE plpgsql VOLATILE SECURITY DEFINER
SET search_path=pg_catalog AS $$
DECLARE
 digest_owner text;
 renew boolean;
 o record;
 s record;
 admission_at timestamptz;
BEGIN
 -- The SQL boundary, not only Python, rejects malformed/untrusted CAS inputs.
 IF p_owner IS NULL OR length(btrim(p_owner))=0
    OR p_digest IS NULL OR p_digest !~ '^[0-9a-f]{64}$'
    OR p_epoch IS NULL OR p_epoch<0
    OR p_generation IS NULL OR p_generation<0 THEN
  RAISE EXCEPTION 'SESSION_ADMISSION_INVALID_INPUT' USING ERRCODE='P0001';
 END IF;

 -- Lock ordering MUST match 003 rotate/touch/revoke: owner first, session second.
 -- Preliminary digest lookup is not an admission or a trusted authorization.
 SELECT x.owner_id,x.sliding_policy INTO digest_owner,renew
   FROM auth_l1.sessions x WHERE x.digest_sha256=p_digest;
 IF NOT FOUND OR digest_owner IS DISTINCT FROM p_owner THEN RETURN false; END IF;

 -- Owner precedes session in both modes. Keep the existing shared
 -- admission locks for sessions created before the sliding policy.
 IF renew THEN
  SELECT x.* INTO o FROM auth_l1.owners x WHERE x.owner_id=p_owner FOR UPDATE;
  IF NOT FOUND THEN RETURN false; END IF;
  SELECT x.* INTO s FROM auth_l1.sessions x WHERE x.digest_sha256=p_digest FOR UPDATE;
 ELSE
  SELECT x.* INTO o FROM auth_l1.owners x WHERE x.owner_id=p_owner FOR SHARE;
  IF NOT FOUND THEN RETURN false; END IF;
  SELECT x.* INTO s FROM auth_l1.sessions x WHERE x.digest_sha256=p_digest FOR SHARE;
 END IF;
 IF NOT FOUND THEN RETURN false; END IF;

 -- Single authoritative PostgreSQL wall-clock decision AFTER both locks.
 -- Clock passing expiry AFTER admission does not revoke an already accepted
 -- SQL transaction; only new admissions observe expiry.
 admission_at:=clock_timestamp();
 IF NOT (
    o.state='active' AND o.reset_gate='open'
    AND o.session_epoch=p_epoch
    AND s.owner_id=p_owner
    AND s.status='active'
    AND s.session_epoch=p_epoch
    AND s.generation=p_generation
    AND admission_at<s.idle_expires_at
    AND admission_at<s.absolute_expires_at
 ) THEN RETURN false; END IF;
 IF renew AND admission_at-s.last_activity_at>=interval '30 seconds' THEN
  UPDATE auth_l1.sessions
    SET last_activity_at=admission_at,
        idle_expires_at=LEAST(admission_at+make_interval(secs=>s.idle_seconds),s.absolute_expires_at)
    WHERE digest_sha256=p_digest;
 END IF;
 RETURN true;
END $$;

COMMIT;
