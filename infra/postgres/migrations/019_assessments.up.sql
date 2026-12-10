BEGIN;

CREATE TABLE IF NOT EXISTS coach_l1.assessment_versions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id text REFERENCES auth_l1.owners(owner_id),
    version_code text NOT NULL UNIQUE CHECK (char_length(version_code) BETWEEN 1 AND 64),
    title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
    questions_json jsonb NOT NULL CHECK (jsonb_typeof(questions_json) = 'array'),
    scoring_rules_json jsonb NOT NULL CHECK (jsonb_typeof(scoring_rules_json) = 'object'),
    is_active boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX IF NOT EXISTS assessment_one_active_public
    ON coach_l1.assessment_versions (is_active) WHERE is_active AND owner_id IS NULL;

ALTER TABLE coach_l1.assessment_versions ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS visible_version ON coach_l1.assessment_versions;
CREATE POLICY visible_version ON coach_l1.assessment_versions FOR SELECT TO history_app
    USING (owner_id IS NULL OR owner_id = NULLIF(current_setting('app.owner_id',true),''));
GRANT SELECT ON coach_l1.assessment_versions TO history_app;

CREATE OR REPLACE FUNCTION coach_l1.guard_assessment_version()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF (to_jsonb(OLD) - 'is_active') = (to_jsonb(NEW) - 'is_active') THEN
            RETURN NEW;
        END IF;
    END IF;
    RAISE EXCEPTION 'published assessment versions are immutable' USING ERRCODE = '23514';
END;
$$;
DROP TRIGGER IF EXISTS immutable_assessment_version ON coach_l1.assessment_versions;
CREATE TRIGGER immutable_assessment_version BEFORE UPDATE OR DELETE
    ON coach_l1.assessment_versions FOR EACH ROW EXECUTE FUNCTION coach_l1.guard_assessment_version();

CREATE TABLE IF NOT EXISTS coach_l1.assessment_attempts (
    user_id text NOT NULL REFERENCES auth_l1.owners(owner_id) ON DELETE CASCADE,
    version_id bigint NOT NULL REFERENCES coach_l1.assessment_versions(id),
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'submitted')),
    revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
    answers_json jsonb NOT NULL CHECK (jsonb_typeof(answers_json) = 'object'),
    computed_result_json jsonb CHECK (jsonb_typeof(computed_result_json) = 'object'),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    submitted_at timestamptz,
    PRIMARY KEY (user_id, version_id),
    CHECK ((status = 'submitted' AND computed_result_json IS NOT NULL AND submitted_at IS NOT NULL)
        OR (status = 'draft' AND computed_result_json IS NULL AND submitted_at IS NULL))
);
CREATE INDEX IF NOT EXISTS assessment_latest_submitted
    ON coach_l1.assessment_attempts (user_id, submitted_at DESC, version_id DESC)
    WHERE status = 'submitted';

ALTER TABLE coach_l1.assessment_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.assessment_attempts FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS owner_only ON coach_l1.assessment_attempts;
CREATE POLICY owner_only ON coach_l1.assessment_attempts TO history_app
    USING (user_id = NULLIF(current_setting('app.owner_id',true),''))
    WITH CHECK (user_id = NULLIF(current_setting('app.owner_id',true),'')
        AND EXISTS (SELECT 1 FROM coach_l1.assessment_versions WHERE id = version_id));
GRANT SELECT, INSERT ON coach_l1.assessment_attempts TO history_app;
GRANT UPDATE (status, revision, answers_json, computed_result_json, updated_at, submitted_at)
    ON coach_l1.assessment_attempts TO history_app;

CREATE OR REPLACE FUNCTION coach_l1.guard_assessment_attempt()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF OLD.status = 'submitted' THEN
        RAISE EXCEPTION 'submitted assessment attempts are immutable' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS immutable_submitted_assessment ON coach_l1.assessment_attempts;
CREATE TRIGGER immutable_submitted_assessment BEFORE UPDATE ON coach_l1.assessment_attempts
    FOR EACH ROW EXECUTE FUNCTION coach_l1.guard_assessment_attempt();

-- Published copy of sample.json. Publish revisions under a new version code.
ALTER TABLE coach_l1.assessment_versions NO FORCE ROW LEVEL SECURITY;
INSERT INTO coach_l1.assessment_versions
    (version_code, title, questions_json, scoring_rules_json, is_active)
VALUES (
    $sample$sample-fa-1$sample$, $sample$آزمون نمونهٔ سلامت مالی$sample$,
    $sample$[
  {
    "id": "budget",
    "text": "هر چند وقت یک‌بار هزینه‌هایتان را ثبت و بررسی می‌کنید؟",
    "choices": {
      "low": "به‌ندرت",
      "mid": "گاهی",
      "high": "هر ماه"
    }
  },
  {
    "id": "debt",
    "text": "پرداخت اقساط و بدهی‌ها چقدر بودجه‌تان را تحت فشار می‌گذارد؟",
    "choices": {
      "low": "زیاد",
      "mid": "تا حدودی",
      "high": "کم یا هیچ"
    }
  },
  {
    "id": "savings",
    "text": "هر چند وقت یک‌بار بخشی از درآمدتان را پس‌انداز می‌کنید؟",
    "choices": {
      "low": "به‌ندرت",
      "mid": "برخی ماه‌ها",
      "high": "بیشتر ماه‌ها"
    }
  },
  {
    "id": "emergency",
    "text": "ذخیرهٔ اضطراری شما هزینهٔ ضروری چند ماه را پوشش می‌دهد؟",
    "choices": {
      "low": "کمتر از یک ماه",
      "mid": "یک تا کمتر از سه ماه",
      "high": "سه ماه یا بیشتر"
    }
  },
  {
    "id": "planning",
    "text": "برای هدف‌های مالی آینده تا چه حد برنامه دارید؟",
    "choices": {
      "low": "برنامه ندارم",
      "mid": "هدف دارم",
      "high": "هدف و برنامه دارم"
    }
  }
]$sample$::jsonb,
    $sample${
  "weights": {
    "budget": 15,
    "debt": 25,
    "savings": 25,
    "emergency": 25,
    "planning": 10
  },
  "points": {
    "low": 0,
    "mid": 1,
    "high": 2
  },
  "green_score": 80,
  "yellow_score": 50
}$sample$::jsonb,
    true
) ON CONFLICT (version_code) DO NOTHING;

ALTER TABLE coach_l1.assessment_versions FORCE ROW LEVEL SECURITY;

COMMIT;
