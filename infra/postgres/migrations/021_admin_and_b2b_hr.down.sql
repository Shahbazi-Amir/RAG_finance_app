BEGIN;

DROP FUNCTION IF EXISTS coach_l1.coach_hr_report(text);
DROP FUNCTION IF EXISTS coach_l1.coach_update_member(text,text,text,boolean);
DROP FUNCTION IF EXISTS coach_l1.coach_admin_users(text);
DROP FUNCTION IF EXISTS coach_l1.coach_admin_overview();
DROP FUNCTION IF EXISTS coach_l1.coach_admin_settings(jsonb);
DROP FUNCTION IF EXISTS coach_l1.coach_access();
DROP FUNCTION IF EXISTS coach_l1.is_coach_admin();

DROP POLICY IF EXISTS coach_management_read ON coach_l1.action_tasks;
DROP POLICY IF EXISTS coach_management_read ON coach_l1.assessment_attempts;
DROP POLICY IF EXISTS coach_management_read ON coach_l1.financial_snapshots;
DROP POLICY IF EXISTS coach_management_read ON auth_l1.owners;
DROP POLICY IF EXISTS member_only ON coach_l1.organizations;
DROP TABLE IF EXISTS coach_l1.system_settings;
DROP TABLE IF EXISTS coach_l1.organization_members;
DROP TABLE IF EXISTS coach_l1.organizations;

COMMIT;
