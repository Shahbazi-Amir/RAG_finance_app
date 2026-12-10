BEGIN;

-- Preserve immutable assessment content and all attempts on rollback.
ALTER TABLE coach_l1.assessment_versions NO FORCE ROW LEVEL SECURITY;
UPDATE coach_l1.assessment_versions SET is_active = false
WHERE owner_id IS NULL AND version_code = 'financial-capability-fa-1';
UPDATE coach_l1.assessment_versions SET is_active = true
WHERE owner_id IS NULL AND version_code = 'sample-fa-1'
  AND NOT EXISTS (SELECT 1 FROM coach_l1.assessment_versions WHERE owner_id IS NULL AND is_active);
ALTER TABLE coach_l1.assessment_versions FORCE ROW LEVEL SECURITY;

COMMIT;
