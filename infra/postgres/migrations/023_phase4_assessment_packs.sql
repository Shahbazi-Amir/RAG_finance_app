BEGIN;

ALTER TABLE coach_l1.assessment_versions
    ADD COLUMN IF NOT EXISTS pack_code text CHECK (pack_code ~ '^[a-z0-9][a-z0-9_-]{0,47}$'),
    ADD COLUMN IF NOT EXISTS description text NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS renderer_type text NOT NULL DEFAULT 'standard_likert'
        CHECK (renderer_type IN ('radar_24','radar_6','ladder_5','allocation_band','standard_likert')),
    ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'archived' CHECK (status IN ('draft','published','archived')),
    ADD COLUMN IF NOT EXISTS is_primary boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS sort_order integer NOT NULL DEFAULT 100,
    ADD COLUMN IF NOT EXISTS source_reference jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS scoring_config_json jsonb NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS published_at timestamptz,
    ADD COLUMN IF NOT EXISTS created_by text REFERENCES auth_l1.owners(owner_id);

ALTER TABLE coach_l1.assessment_versions NO FORCE ROW LEVEL SECURITY;
DROP TRIGGER IF EXISTS immutable_assessment_version ON coach_l1.assessment_versions;
UPDATE coach_l1.assessment_versions
SET pack_code = 'quick_15',
    status = CASE WHEN is_active THEN 'published' ELSE 'archived' END,
    published_at = CASE WHEN is_active THEN created_at END,
    scoring_config_json = scoring_rules_json
WHERE pack_code IS NULL AND owner_id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS assessment_one_published_per_pack
    ON coach_l1.assessment_versions (pack_code) WHERE status = 'published';

INSERT INTO coach_l1.assessment_versions (
    pack_code, version_code, title, description, renderer_type, status, is_primary,
    sort_order, source_reference, questions_json, scoring_config_json, scoring_rules_json, published_at
)
SELECT p.pack_code, p.version_code, p.title, p.description, p.renderer_type, p.status,
       p.is_primary, p.sort_order, p.source_reference, p.questions_json, p.scoring_config_json,
       '{}', CASE WHEN p.status = 'published' THEN statement_timestamp() END
FROM jsonb_to_recordset($packs$
[
  {
    "pack_code": "memar_wheel_24",
    "version_code": "memar_wheel_24-v1",
    "title": "کاربرگ ۲: خودآزمایی ۲۴سؤالی و چرخ زندگی مالی",
    "description": "",
    "renderer_type": "radar_24",
    "status": "published",
    "is_primary": true,
    "sort_order": 10,
    "source_reference": {
      "title": "معمار عمارت"
    },
    "questions_json": [
      {
        "id": "1",
        "text": "درآمدم کفاف هزینه‌های زندگی‌ام را می‌دهد.",
        "group": "خرج و پس‌انداز",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "2",
        "text": "همه مستندات مالی (مانند انواع سندها، فاکتورها، ضمانت‌نامه‌ها و رسیدها) را در جایی معین و به شکلی منظم نگهداری می‌کنم.",
        "group": "خرج و پس‌انداز",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "3",
        "text": "همواره از خریدهایم راضی هستم.",
        "group": "خرج و پس‌انداز",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "4",
        "text": "همیشه پولی برای آینده یا روز مبادا دارم.",
        "group": "خرج و پس‌انداز",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "5",
        "text": "خیلی سخت خودم را بدهکار می‌کنم. به سادگی قرض نمی‌گیرم.",
        "group": "اعتبار و بدهی",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "6",
        "text": "همیشه بدهی‌هایم (قرض دیگران یا اقساط وام) را به‌موقع می‌پردازم و عقب نمی‌افتند.",
        "group": "اعتبار و بدهی",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "7",
        "text": "با آگاهی از وضعیت مالی‌ام در آینده، می‌دانم ماهانه چقدر می‌توانم قسط بدهم.",
        "group": "اعتبار و بدهی",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "8",
        "text": "کمتر از ۵۰ درصد درآمدم همان ابتدا به پرداخت اجاره، اقساط و بازپرداخت بدهی اختصاص می‌یابد.",
        "group": "اعتبار و بدهی",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "9",
        "text": "مسیر درستی در انتخاب شغل رفته‌ام و پشیمان نیستم.",
        "group": "کاریابی و درآمد",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "10",
        "text": "کارم را در مقایسه با شاغلان همین شغل درست‌تر و حرفه‌ای‌تر انجام می‌دهم.",
        "group": "کاریابی و درآمد",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "11",
        "text": "شغلم در راستای علاقه و استعدادهایم است.",
        "group": "کاریابی و درآمد",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "12",
        "text": "از درآمدم راضی هستم.",
        "group": "کاریابی و درآمد",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "13",
        "text": "موقع انجام کار متوجه گذر زمان نمی‌شوم.",
        "group": "کاریابی و درآمد",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "14",
        "text": "در شغلم حق انتخاب دارم و به ایده‌ها و خلاقیتم بها داده می‌شود.",
        "group": "کاریابی و درآمد",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "15",
        "text": "به خوبی سرمایه‌گذاری کرده‌ام و از آن درآمد دارم یا سرمایه‌ام در حال رشد است.",
        "group": "سرمایه‌گذاری",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "16",
        "text": "از خطرهایی که سرمایه‌ام را تهدید می‌کند، آگاهم و برای آن‌ها برنامه دارم و اقدام کرده‌ام.",
        "group": "سرمایه‌گذاری",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "17",
        "text": "می‌دانم مسیر سرمایه‌گذاری را چگونه ادامه دهم تا دست‌کم درآمدی به اندازهٔ درآمد شغلم از آن داشته باشم.",
        "group": "سرمایه‌گذاری",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "18",
        "text": "سرمایه‌گذاری را زود شروع کرده‌ام و پیوسته و بدون وقفه آن را ادامه داده‌ام.",
        "group": "سرمایه‌گذاری",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "19",
        "text": "می‌دانم از دارایی‌های ارزشمندم چگونه مواظبت کنم و اقدام‌های لازم را انجام داده‌ام.",
        "group": "مدیریت ریسک و بیمه",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "20",
        "text": "به خوبی از قوانین و مقررات بیمه و شرکت‌های بیمه آگاهم و از حداکثر ظرفیت بیمه برای پوشش بیماری یا خسارت دارایی‌ها استفاده می‌کنم.",
        "group": "مدیریت ریسک و بیمه",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "21",
        "text": "به خوبی دارایی‌هایم را مدیریت می‌کنم و در طول سه سال گذشته بر آن افزوده‌ام.",
        "group": "تصمیمات مالی",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "22",
        "text": "همیشه قبل از انتخاب یک گزینه، آن را با یک یا چند گزینهٔ دیگر مقایسه می‌کنم و بعد تصمیم می‌گیرم.",
        "group": "تصمیمات مالی",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "23",
        "text": "همه باورها و ارزش‌های من کمک می‌کنند مدیر مالی خوبی برای زندگی‌ام باشم.",
        "group": "تصمیمات مالی",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      },
      {
        "id": "24",
        "text": "از وضعیت مالی خود به‌طور روشن و دقیق آگاهم و برنامهٔ مناسبی برای ارتقای آن در آینده دارم.",
        "group": "تصمیمات مالی",
        "choices": {
          "1": "کاملاً مخالف",
          "2": "مخالف",
          "3": "نه موافق و نه مخالف",
          "4": "موافق",
          "5": "کاملاً موافق"
        }
      }
    ],
    "scoring_config_json": {}
  },
  {
    "pack_code": "memar_ladder_5",
    "version_code": "memar_ladder_5-v1",
    "title": "خودارزیابی ۱: موقعیت من در پلکان توانمندی مالی",
    "description": "",
    "renderer_type": "ladder_5",
    "status": "published",
    "is_primary": false,
    "sort_order": 20,
    "source_reference": {
      "title": "معمار عمارت"
    },
    "questions_json": [
      {
        "id": "stage",
        "text": "خودتان را در کدام پلهٔ توانمندی مالی می‌بینید؟",
        "choices": {
          "1": "ناتوانی مالی",
          "2": "تقلای مالی",
          "3": "تعادل مالی",
          "4": "تاب‌آوری مالی",
          "5": "رفاه مالی"
        }
      }
    ],
    "scoring_config_json": {}
  },
  {
    "pack_code": "memar_job_satisfaction_6",
    "version_code": "memar_job_satisfaction_6-v1",
    "title": "درس ۱۶: نمودار رضایت شغلی",
    "description": "",
    "renderer_type": "radar_6",
    "status": "published",
    "is_primary": false,
    "sort_order": 30,
    "source_reference": {
      "title": "معمار عمارت"
    },
    "questions_json": [
      {
        "id": "1",
        "text": "خودِ کار"
      },
      {
        "id": "2",
        "text": "مافوق"
      },
      {
        "id": "3",
        "text": "حقوق"
      },
      {
        "id": "4",
        "text": "همکاران"
      },
      {
        "id": "5",
        "text": "رشد"
      },
      {
        "id": "6",
        "text": "نگهداشت"
      }
    ],
    "scoring_config_json": {}
  },
  {
    "pack_code": "memar_risk_allocation",
    "version_code": "memar_risk_allocation-v1",
    "title": "آزمون ریسک‌پذیری و ترکیب سرمایه‌گذاری",
    "description": "",
    "renderer_type": "allocation_band",
    "status": "draft",
    "is_primary": false,
    "sort_order": 40,
    "source_reference": {
      "title": "معمار عمارت"
    },
    "questions_json": [
      {
        "id": "9",
        "text": "منابع درآمدی شما چقدر باثبات هستند؟"
      },
      {
        "id": "10",
        "text": "چه تجربه‌ای در سرمایه‌گذاری در صندوق سهامی یا صندوق درآمد ثابت دارید؟"
      }
    ],
    "scoring_config_json": {
      "question_count": 10,
      "bands": [
        {
          "min": 7,
          "max": 22,
          "equity": 0,
          "fixed_income": 100
        },
        {
          "min": 23,
          "max": 28,
          "equity": 20,
          "fixed_income": 80
        },
        {
          "min": 29,
          "max": 35,
          "equity": 30,
          "fixed_income": 70
        },
        {
          "min": 36,
          "max": 41,
          "equity": 40,
          "fixed_income": 60
        },
        {
          "min": 42,
          "max": 48,
          "equity": 50,
          "fixed_income": 50
        },
        {
          "min": 49,
          "max": 54,
          "equity": 60,
          "fixed_income": 40
        },
        {
          "min": 55,
          "max": 61,
          "equity": 70,
          "fixed_income": 30
        },
        {
          "min": 62,
          "max": 68,
          "equity": 80,
          "fixed_income": 20
        },
        {
          "min": 69,
          "max": 75,
          "equity": 100,
          "fixed_income": 0
        }
      ]
    }
  }
]
$packs$::jsonb) AS p(pack_code text, version_code text, title text, description text, renderer_type text,
    status text, is_primary boolean, sort_order integer, source_reference jsonb, questions_json jsonb,
    scoring_config_json jsonb)
WHERE NOT EXISTS (SELECT 1 FROM coach_l1.assessment_versions v WHERE v.version_code = p.version_code)
ON CONFLICT (version_code) DO NOTHING;

CREATE OR REPLACE FUNCTION coach_l1.guard_assessment_version()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF OLD.status = 'draft' AND NEW.status IN ('draft','published')
           AND (OLD.id, OLD.version_code, OLD.pack_code, OLD.owner_id, OLD.created_at, OLD.created_by)
               IS NOT DISTINCT FROM
               (NEW.id, NEW.version_code, NEW.pack_code, NEW.owner_id, NEW.created_at, NEW.created_by) THEN
            RETURN NEW;
        END IF;
        IF (to_jsonb(OLD) - ARRAY['status','is_active']) = (to_jsonb(NEW) - ARRAY['status','is_active'])
           AND (OLD.status = NEW.status OR NEW.status = 'archived') THEN
            RETURN NEW;
        END IF;
    END IF;
    RAISE EXCEPTION 'published assessment versions are immutable' USING ERRCODE = '23514';
END;
$$;
CREATE TRIGGER immutable_assessment_version BEFORE UPDATE OR DELETE
    ON coach_l1.assessment_versions FOR EACH ROW EXECUTE FUNCTION coach_l1.guard_assessment_version();
ALTER TABLE coach_l1.assessment_versions FORCE ROW LEVEL SECURITY;
GRANT EXECUTE ON FUNCTION coach_l1.is_coach_admin() TO history_app;
DROP POLICY IF EXISTS visible_version ON coach_l1.assessment_versions;
CREATE POLICY visible_version ON coach_l1.assessment_versions FOR SELECT TO history_app USING (
    (status <> 'draft' AND (owner_id IS NULL OR owner_id = NULLIF(current_setting('app.owner_id',true),'')))
    OR coach_l1.is_coach_admin()
);
DROP POLICY IF EXISTS assessment_admin_insert ON coach_l1.assessment_versions;
CREATE POLICY assessment_admin_insert ON coach_l1.assessment_versions FOR INSERT TO history_app WITH CHECK (
    coach_l1.is_coach_admin() AND owner_id IS NULL AND status = 'draft' AND NOT is_active
    AND created_by = NULLIF(current_setting('app.owner_id',true),'')
);
DROP POLICY IF EXISTS assessment_admin_update ON coach_l1.assessment_versions;
CREATE POLICY assessment_admin_update ON coach_l1.assessment_versions FOR UPDATE TO history_app
    USING (owner_id IS NULL AND coach_l1.is_coach_admin())
    WITH CHECK (owner_id IS NULL AND coach_l1.is_coach_admin());
GRANT INSERT, UPDATE ON coach_l1.assessment_versions TO history_app;
GRANT USAGE ON SEQUENCE coach_l1.assessment_versions_id_seq TO history_app;

CREATE TABLE IF NOT EXISTS coach_l1.assessment_pack_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id text NOT NULL REFERENCES auth_l1.owners(owner_id),
    version_id bigint REFERENCES coach_l1.assessment_versions(id),
    action text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE coach_l1.assessment_pack_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE coach_l1.assessment_pack_audit FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS assessment_audit_insert ON coach_l1.assessment_pack_audit;
CREATE POLICY assessment_audit_insert ON coach_l1.assessment_pack_audit FOR INSERT TO history_app
    WITH CHECK (coach_l1.is_coach_admin() AND owner_id = NULLIF(current_setting('app.owner_id',true),''));
GRANT INSERT ON coach_l1.assessment_pack_audit TO history_app;
GRANT USAGE ON SEQUENCE coach_l1.assessment_pack_audit_id_seq TO history_app;

-- Keep the existing HR metric comparable after self-assessment packs are introduced.
DROP POLICY IF EXISTS assessment_hr_catalog ON coach_l1.assessment_versions;
DROP POLICY IF EXISTS assessment_audit_read ON coach_l1.assessment_pack_audit;
DO $$
BEGIN
    EXECUTE format(
        'CREATE POLICY assessment_hr_catalog ON coach_l1.assessment_versions FOR SELECT TO %I USING (true)',
        current_user
    );
    EXECUTE format(
        'CREATE POLICY assessment_audit_read ON coach_l1.assessment_pack_audit FOR SELECT TO %I USING (true)',
        current_user
    );
END;
$$;

CREATE OR REPLACE FUNCTION coach_l1.coach_hr_report(requested_org text)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
DECLARE
    organization bigint;
    minimum integer;
    report jsonb;
BEGIN
    SELECT o.id, o.k_anonymity_min INTO organization, minimum
    FROM coach_l1.organization_members m JOIN coach_l1.organizations o ON o.id = m.org_id
    WHERE m.user_id = NULLIF(current_setting('app.owner_id',true),'') AND m.is_active
      AND m.role IN ('hr_viewer', 'admin') AND (requested_org IS NULL OR o.slug = requested_org)
    ORDER BY o.slug LIMIT 1;
    IF NOT FOUND THEN RETURN NULL; END IF;

    WITH roster AS MATERIALIZED (
        SELECT user_id FROM coach_l1.organization_members WHERE org_id = organization AND is_active
    ), contributors AS (
        SELECT metric.data, profile.data AS profile_data
        FROM roster r
        LEFT JOIN LATERAL (
            SELECT computed_metrics AS data, created_at AS at
            FROM coach_l1.financial_snapshots WHERE owner_id = r.user_id ORDER BY id DESC LIMIT 1
        ) profile ON true
        LEFT JOIN LATERAL (
            SELECT a.computed_result_json AS data, a.submitted_at AS at
            FROM coach_l1.assessment_attempts a
            JOIN coach_l1.assessment_versions v ON v.id = a.version_id
            WHERE a.user_id = r.user_id AND a.status = 'submitted'
              AND COALESCE(v.pack_code, 'quick_15') = 'quick_15'
            ORDER BY a.submitted_at DESC, a.version_id DESC LIMIT 1
        ) assessment ON true
        CROSS JOIN LATERAL (
            SELECT CASE WHEN assessment.data IS NOT NULL AND (profile.at IS NULL OR assessment.at >= profile.at)
                        THEN assessment.data ELSE profile.data END AS data
        ) metric
        WHERE jsonb_typeof(metric.data->'score') = 'number'
          AND metric.data->>'status' IN ('سبز', 'زرد', 'قرمز')
    ), aggregates AS (
        SELECT COUNT(*) AS n, round(avg((data->>'score')::numeric), 1) AS score,
            COUNT(*) FILTER (WHERE data->>'status' = 'سبز') AS green,
            COUNT(*) FILTER (WHERE data->>'status' = 'زرد') AS yellow,
            COUNT(*) FILTER (WHERE data->>'status' = 'قرمز') AS red,
            COUNT(*) FILTER (WHERE COALESCE((profile_data->'gaps'->>'installment_reduction_toman')::numeric, 0) > 0) AS debt,
            COUNT(*) FILTER (WHERE COALESCE((profile_data->'gaps'->>'monthly_savings_shortfall_toman')::numeric, 0) > 0) AS savings,
            COUNT(*) FILTER (WHERE COALESCE((profile_data->'gaps'->>'emergency_fund_shortfall_toman')::numeric, 0) > 0) AS emergency
        FROM contributors
        HAVING COUNT(*) >= 5 AND COUNT(*) >= minimum
    )
    SELECT jsonb_build_object(
        'suppressed', false,
        'participation_rate', round(100.0 * n / (SELECT COUNT(*) FROM roster), 1),
        'average_score', score,
        'distribution', jsonb_build_object(
            'green', round(100.0 * green / n, 1), 'yellow', round(100.0 * yellow / n, 1),
            'red', round(100.0 * red / n, 1)),
        'priorities', to_jsonb(array_remove(ARRAY[
            CASE WHEN debt >= minimum THEN 'debt' END,
            CASE WHEN savings >= minimum THEN 'savings' END,
            CASE WHEN emergency >= minimum THEN 'emergency' END
        ], NULL))
    ) INTO report FROM aggregates;
    RETURN COALESCE(report, jsonb_build_object('suppressed', true, 'min_required', minimum));
END;
$$;

COMMIT;
