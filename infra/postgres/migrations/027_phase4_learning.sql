BEGIN;

CREATE TABLE coach_l1.lesson_progress (
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    module_code text NOT NULL CHECK (module_code IN ('cash','reserve','debt','saving','risk','choices')),
    best_correct integer NOT NULL CHECK (best_correct BETWEEN 0 AND 3),
    PRIMARY KEY (owner_id, module_code)
);

CREATE TABLE coach_l1.learning_certificates (
    owner_id text PRIMARY KEY REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    code text NOT NULL UNIQUE CHECK (code ~ '^FIN-[A-F0-9]{32}$'),
    recipient text NOT NULL CHECK (length(btrim(recipient)) BETWEEN 2 AND 100),
    issued_at timestamptz NOT NULL DEFAULT statement_timestamp(),
    score integer NOT NULL CHECK (score BETWEEN 0 AND 100)
);

ALTER TABLE coach_l1.lesson_progress ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.lesson_progress FORCE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.learning_certificates ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.learning_certificates FORCE ROW LEVEL SECURITY;

CREATE POLICY owner_only ON coach_l1.lesson_progress TO history_app
    USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
    WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));
CREATE POLICY owner_only ON coach_l1.learning_certificates TO history_app
    USING (owner_id = nullif(current_setting('app.owner_id', true), ''))
    WITH CHECK (owner_id = nullif(current_setting('app.owner_id', true), ''));

GRANT SELECT, INSERT ON coach_l1.lesson_progress, coach_l1.learning_certificates TO history_app;
GRANT UPDATE (best_correct) ON coach_l1.lesson_progress TO history_app;

CREATE POLICY certificate_lookup ON coach_l1.learning_certificates FOR SELECT TO CURRENT_USER USING (true);
CREATE FUNCTION coach_l1.verify_learning_certificate(lookup_code text)
RETURNS TABLE(code text, issued_at timestamptz, score integer)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT c.code, c.issued_at, c.score FROM coach_l1.learning_certificates c
    WHERE c.code = lookup_code AND lookup_code ~ '^FIN-[A-F0-9]{32}$'
$$;
REVOKE ALL ON FUNCTION coach_l1.verify_learning_certificate(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION coach_l1.verify_learning_certificate(text) TO history_app;

COMMIT;
