BEGIN;

CREATE TABLE coach_l1.course_progress (
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    course_code text NOT NULL CHECK (course_code ~ '^[a-z][a-z-]{1,39}$'),
    item_code text NOT NULL CHECK (item_code ~ '^[a-z][a-z0-9-]{1,63}$'),
    score integer NOT NULL CHECK (score BETWEEN 0 AND 100),
    PRIMARY KEY (owner_id, course_code, item_code)
);
CREATE TABLE coach_l1.course_certificates (
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    course_code text NOT NULL CHECK (course_code ~ '^[a-z][a-z-]{1,39}$'),
    code text NOT NULL UNIQUE CHECK (code ~ '^FIN-[A-F0-9]{32}$'),
    recipient text NOT NULL CHECK (length(btrim(recipient)) BETWEEN 2 AND 100),
    issued_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    score integer NOT NULL CHECK (score BETWEEN 0 AND 100),
    PRIMARY KEY (owner_id, course_code)
);

ALTER TABLE coach_l1.course_progress ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.course_progress FORCE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.course_certificates ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.course_certificates FORCE ROW LEVEL SECURITY;
CREATE POLICY owner_only ON coach_l1.course_progress TO history_app
  USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
  WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));
CREATE POLICY owner_only ON coach_l1.course_certificates TO history_app
  USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
  WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));
CREATE POLICY certificate_lookup ON coach_l1.course_certificates FOR SELECT TO CURRENT_USER USING (true);
GRANT SELECT, INSERT ON coach_l1.course_progress, coach_l1.course_certificates TO history_app;
GRANT UPDATE (score) ON coach_l1.course_progress TO history_app;
CREATE FUNCTION coach_l1.verify_course_certificate(lookup_code text)
RETURNS TABLE(code text, issued_at timestamptz, score integer, course_code text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
 SELECT c.code,c.issued_at,c.score,c.course_code FROM coach_l1.course_certificates c
 WHERE c.code=lookup_code AND lookup_code ~ '^FIN-[A-F0-9]{32}$'
$$;
REVOKE ALL ON FUNCTION coach_l1.verify_course_certificate(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.verify_course_certificate(text) TO history_app;

COMMIT;
