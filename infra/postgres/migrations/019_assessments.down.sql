BEGIN;

DROP TABLE IF EXISTS coach_l1.assessment_attempts;
DROP TABLE IF EXISTS coach_l1.assessment_versions;
DROP FUNCTION IF EXISTS coach_l1.guard_assessment_attempt();
DROP FUNCTION IF EXISTS coach_l1.guard_assessment_version();

COMMIT;
