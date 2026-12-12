# کارنامهٔ برش‌های ۱ تا ۱۳

این کارنامه از تگ‌ها، diff کامیت‌ها و دفتر تصمیم‌های همین مخزن استخراج شده است. SHAها کامل‌اند؛ مسیرهای زیر فهرست فایل‌های اصلی‌اند و diff گیت مرجع کامل تغییرات است. نتایج تست، سابقهٔ ثبت‌شده‌اند و در این کار مستندسازی دوباره اجرا نشده‌اند.

## Slice 1 — p4-slice1-router

- تگ گیت: `p4-slice1-router`؛ SHA: `e2dcebf02df14a89a56e925f53e62e3312f61694`.
- هدف: روتر Tool-Calling (`src/phase4/orchestrator`) با ۸ حالت ورودی + اتصال `worker.py` به عنوان Tool + پرامپت نهایی + SMTP فراموشی رمز Keycloak.
- میگریشن: ندارد؛ استفاده از ساختار برش‌های قبل.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `src/phase3/rag_runtime/arvan_live_dispatch.py`
  - `src/phase4/orchestrator/__init__.py`
  - `src/phase4/orchestrator/prompts.py`
  - `src/phase4/orchestrator/router.py`
  - `src/phase4/orchestrator/schemas.py`
  - `tests/phase4/test_orchestrator_matrix.py`

- شواهد ثبت‌شده: 

- تگ برش ۱ شامل دو کامیت `e55e67e` و `e2dcebf` است؛ SHA گیت به کامیت دوم اشاره می‌کند.

## Slice 2 — p4-slice2-profile

- تگ گیت: `p4-slice2-profile`؛ SHA: `af6a2df90e692db706e3fc1108ee9935ea399118`.
- هدف: میگریشن `018` (`coach_l1.financial_snapshots` با RLS) + محاسبه‌گرهای قطعی و نرمال‌ساز ریال/تومان (`src/phase4/calculators`) + API `/v1/profile`.
- میگریشن: 018.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/api/product_session_api.py`
  - `apps/api/routers/profile.py`
  - `infra/postgres/migrations/018_financial_snapshots.up.sql`
  - `src/phase4/calculators/config.py`
  - `src/phase4/calculators/currency.py`
  - `src/phase4/calculators/health.py`
  - `src/phase4/calculators/thresholds.json`
  - `src/phase4/profile/service.py`
  - `tests/phase4/test_calculators_and_profile.py`

- شواهد ثبت‌شده: 

## Slice 3 — p4-slice3-assessment

- تگ گیت: `p4-slice3-assessment`؛ SHA: `4d75c887515ffb25fa1ff1392283c676a5572176`.
- هدف: میگریشن `019` (`assessment_versions` و `assessment_attempts` با ذخیرهٔ خودکار `draft`) + تزریق زندهٔ اسنپ‌شات وضعیت کاربر به چت.
- میگریشن: 019.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/api/product_session_api.py`
  - `apps/api/routers/assessments.py`
  - `infra/postgres/migrations/019_assessments.up.sql`
  - `src/phase3/rag_runtime/arvan_live_dispatch.py`
  - `src/phase4/assessments/context.py`
  - `src/phase4/assessments/sample.json`
  - `src/phase4/assessments/service.py`
  - `src/phase4/calculators/assessment.py`
  - `tests/phase4/test_assessments_and_context.py`

- شواهد ثبت‌شده: 

## Slice 4 — p4-slice4-ui-actions

- تگ گیت: `p4-slice4-ui-actions`؛ SHA: `3e9cdac60648cf49326221af3acdca9886ec86d1`.
- هدف: میگریشن `020` (`action_tasks`) + ارتقای `apps/web` به الگوی ۳ (۴ تب متصل، کارت‌های Dual-Channel وسط چت، چک‌لیست تیک‌خور، `100dvh` موبایل).
- میگریشن: 020.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/api/product_session_api.py`
  - `apps/api/routers/actions.py`
  - `apps/api/routers/assessments.py`
  - `apps/api/routers/profile.py`
  - `apps/web/app/api/history/[...path]/route.ts`
  - `apps/web/app/history/history.css`
  - `apps/web/src/auth/server/product-session.ts`
  - `apps/web/src/history/client.ts`
  - `apps/web/src/history/proxy.ts`
  - `apps/web/src/ui/answer-markdown.tsx`
  - `apps/web/src/ui/coach-panels.tsx`
  - `apps/web/src/ui/product-chat.tsx`
  - `infra/postgres/migrations/020_action_tasks.up.sql`
  - `src/phase4/actions/service.py`
  - `src/phase4/assessments/service.py`
  - `tests/phase4/test_actions_and_slice4.py`
  - `tests/phase4/test_slice4_web.mjs`

- شواهد ثبت‌شده: 

## Slice 5 — p4-slice5-admin-hr

- تگ گیت: `p4-slice5-admin-hr`؛ SHA: `bc792614443598150d0fa4b37d39794971cb3822`.
- هدف: میگریشن `021` + پنل مدیریت و کنترل نقش و عضویت + گزارش ناشناس HR با حد نصاب سازمانی و کف SQL پنج نفر.
- میگریشن: 021.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/api/product_session_api.py`
  - `apps/api/routers/admin.py`
  - `apps/web/app/history/history.css`
  - `apps/web/src/auth/server/product-session.ts`
  - `apps/web/src/history/proxy.ts`
  - `apps/web/src/ui/admin-panels.tsx`
  - `apps/web/src/ui/answer-markdown.tsx`
  - `apps/web/src/ui/coach-panels.tsx`
  - `apps/web/src/ui/product-chat.tsx`
  - `infra/postgres/migrations/021_admin_and_b2b_hr.up.sql`
  - `src/phase4/admin/service.py`
  - `tests/phase4/test_admin_and_hr.py`

- شواهد ثبت‌شده: 

## Slice 6 — p4-slice6-domain-grounding

- تگ گیت: `p4-slice6-domain-grounding`؛ SHA: `cf00f58e25fae25ad872a1b45de54f877dcd55a0`.
- هدف: پلکان پنج‌مرحله‌ای و تاکسونومی دامنه + آزمون پنج‌بُعدی نسخه‌دار در `022` + اقدام‌های متناسب و زمینهٔ خصوصی چت.
- میگریشن: 022.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `infra/postgres/migrations/022_domain_assessment.up.sql`
  - `src/phase4/actions/service.py`
  - `src/phase4/assessments/context.py`
  - `src/phase4/assessments/financial_capability_v1.json`
  - `src/phase4/calculators/assessment.py`
  - `src/phase4/domain/competency_ladder.json`
  - `src/phase4/domain/domain_taxonomy.json`
  - `src/phase4/domain/ladder.py`
  - `src/phase4/domain/validator.py`
  - `tests/phase4/test_domain_grounding.py`

- شواهد ثبت‌شده: 

## Slice 7 — p4-slice7-eval-e2e

- تگ گیت: `p4-slice7-eval-e2e`؛ SHA: `7babd3ead01412962763307174131c3afa9ac6fb`.
- هدف: کارت‌های خصوصی شاخص‌ها، پلکان و اقدام ۳۰روزه در چت + سناریوهای سرتاسری ثبت پروفایل، آزمون، برنامه اقدام و بازیابی پاسخ.
- میگریشن: ندارد؛ استفاده از ساختار برش‌های قبل.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/api/product_session_api.py`
  - `apps/web/src/history/client.ts`
  - `apps/web/src/ui/coach-panels.tsx`
  - `apps/web/src/ui/product-chat.tsx`
  - `src/phase3/rag_runtime/arvan_live_dispatch.py`
  - `src/phase4/actions/service.py`
  - `src/phase4/assessments/context.py`
  - `src/phase4/orchestrator/cards.py`
  - `tests/phase4/test_slice7_eval_and_e2e.py`
  - `tests/phase4/test_slice7_web.mjs`

- شواهد ثبت‌شده: 

## Slice 8 — p4-slice8-release-pack

- تگ گیت: `p4-slice8-release-pack`؛ SHA: `230b0817f29e50847929972de19cc747fb3b5901`.
- هدف: runner تراکنشی میگریشن‌های `018..022`، پیش‌پرواز AVX2 و پیکربندی، تست سلامت امضاشده و راهنمای انتقال و بازگشت.
- میگریشن: ندارد؛ runner 018..022 در زمان برش.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `scripts/phase4/run_migrations.py`
  - `scripts/phase4/smoke_test.py`
  - `src/phase4/release/migrations.py`
  - `src/phase4/release/preflight.py`
  - `tests/phase4/test_slice8_release_pack.py`

- شواهد ثبت‌شده: 

## Slice 9 — p4-slice9-turnkey-deploy

- تگ گیت: `p4-slice9-turnkey-deploy`؛ SHA: `39035d8f8e90081957cca7984c7261f8254b68ab`.
- هدف: Compose دوحالته، bootstrap تک‌فرمانی، بستهٔ انتقال هش‌دار، seed ایزوله و پاک‌سازی سرور آزمون.
- میگریشن: ندارد؛ استفاده از ساختار برش‌های قبل.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/web/app/phase4-preview/page.tsx`
  - `apps/web/app/phase4-preview/preview.tsx`
  - `infra/phase4/Dockerfile.api`
  - `infra/phase4/Dockerfile.api.dockerignore`
  - `infra/phase4/Dockerfile.web`
  - `infra/phase4/Dockerfile.web.dockerignore`
  - `infra/phase4/deploy_config.py`
  - `infra/phase4/docker-compose.phase4.yml`
  - `infra/phase4/entrypoint.py`
  - `infra/phase4/preview.py`
  - `infra/phase4/proxy/ip_test.conf`
  - `infra/phase4/proxy/production.conf`
  - `scripts/phase4/bootstrap_server.sh`
  - `scripts/phase4/build_transfer_bundle.sh`
  - `scripts/phase4/deploy_common.sh`
  - `scripts/phase4/seed_ephemeral_test_data.py`
  - `scripts/phase4/teardown_server.sh`
  - `src/phase4/release/preflight.py`
  - `tests/phase4/test_slice9_turnkey_deploy.py`

- شواهد ثبت‌شده: 

## Slice 10 — p4-slice10-assessment-packs

- تگ گیت: `p4-slice10-assessment-packs`؛ SHA: `b98170c64f5f3af2a6ac0bbaeba9378c7895c86f`.
- هدف: میگریشن `023`، بسته‌های نسخه‌دار «معمار عمارت»، نمودار راداری SVG و ویرایشگر بسته‌ها با اعتبارسنجی، انتشار و ممیزی.
- میگریشن: 023.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/api/product_session_api.py`
  - `apps/api/routers/assessment_packs.py`
  - `apps/web/src/auth/server/product-session.ts`
  - `apps/web/src/history/proxy.ts`
  - `apps/web/src/ui/AssessmentPackEditor.tsx`
  - `apps/web/src/ui/RadarWheelChart.tsx`
  - `apps/web/src/ui/admin-panels.tsx`
  - `apps/web/src/ui/coach-panels.tsx`
  - `infra/postgres/migrations/023_phase4_assessment_packs.sql`
  - `src/phase4/actions/service.py`
  - `src/phase4/assessments/context.py`
  - `src/phase4/assessments/packs.py`
  - `src/phase4/assessments/service.py`
  - `src/phase4/calculators/pack_scoring.py`
  - `src/phase4/domain/pack_validator.py`
  - `src/phase4/domain/packs/memar.json`
  - `src/phase4/release/migrations.py`
  - `tests/phase4/test_slice10_assessment_packs.py`

- شواهد ثبت‌شده: 

## Slice 11 — p4-slice11-specialist-review

- تگ گیت: `p4-slice11-specialist-review`؛ SHA: `bf6362c732a060327401d616a3696e096cae826f`.
- هدف: میگریشن `024`، ارجاع دستی و خودکار، کارتابل متخصص، رضایت موردی برای نمایش تماس و ممیزی تصمیم.
- میگریشن: 024.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/api/product_session_api.py`
  - `apps/api/routers/reviews.py`
  - `apps/web/app/phase4-preview/preview.tsx`
  - `apps/web/src/auth/server/product-session.ts`
  - `apps/web/src/history/proxy.ts`
  - `apps/web/src/ui/admin-panels.tsx`
  - `apps/web/src/ui/coach-panels.tsx`
  - `apps/web/src/ui/product-chat.tsx`
  - `apps/web/src/ui/review-panels.tsx`
  - `infra/postgres/migrations/024_phase4_specialist_review.sql`
  - `scripts/phase4/seed_ephemeral_test_data.py`
  - `src/phase4/admin/service.py`
  - `src/phase4/release/migrations.py`
  - `src/phase4/reviews/sanitizer.py`
  - `src/phase4/reviews/service.py`
  - `tests/phase4/test_slice10_assessment_packs.py`
  - `tests/phase4/test_slice11_specialist_review.py`
  - `tests/phase4/test_slice9_turnkey_deploy.py`

- شواهد ثبت‌شده: 

## Slice 12 — p4-slice12-memar-financial-engine

- تگ گیت: `p4-slice12-memar-financial-engine`؛ SHA: `16da539ed73e2b4236b209bcaf72e56210f21ba0`.
- هدف: میگریشن `025`، موتور سه صندوق، ترازنامه و دایرهٔ نیاز و خواسته، کاربرگ‌های عملیاتی و کارت‌های تصمیم چت.
- میگریشن: 025.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/api/product_session_api.py`
  - `apps/api/routers/memar.py`
  - `apps/web/src/auth/server/product-session.ts`
  - `apps/web/src/history/client.ts`
  - `apps/web/src/history/proxy.ts`
  - `apps/web/src/ui/admin-panels.tsx`
  - `apps/web/src/ui/coach-panels.tsx`
  - `apps/web/src/ui/memar-panels.tsx`
  - `apps/web/src/ui/review-panels.tsx`
  - `infra/postgres/migrations/025_phase4_memar_financial_engine.sql`
  - `src/phase4/actions/service.py`
  - `src/phase4/admin/service.py`
  - `src/phase4/assessments/context.py`
  - `src/phase4/assessments/worksheets.py`
  - `src/phase4/calculators/memar_engine.py`
  - `src/phase4/orchestrator/cards.py`
  - `src/phase4/orchestrator/prompts.py`
  - `src/phase4/orchestrator/router.py`
  - `src/phase4/orchestrator/schemas.py`
  - `src/phase4/profile/service.py`
  - `src/phase4/release/migrations.py`
  - `src/phase4/reviews/sanitizer.py`
  - `tests/phase4/test_slice11_specialist_review.py`
  - `tests/phase4/test_slice12_memar_financial_engine.py`

- شواهد ثبت‌شده: 

## Slice 13 — p4-slice13-document-ingestion

- تگ گیت: `p4-slice13-document-ingestion`؛ SHA: `20aaf9aacbe5d29e77d63bd38ac152993ff7ace5`.
- هدف: میگریشن `026`، ورود اسناد با استخراج قطعی و Vision اختیاری، حذف EXIF و پیش‌نمایش و تأیید مالک.
- میگریشن: 026.

- مسیرهای اصلی ایجاد/تغییریافته:
  - `apps/api/product_session_api.py`
  - `apps/api/routers/documents.py`
  - `apps/web/src/auth/server/product-session.ts`
  - `apps/web/src/history/bounded-body.ts`
  - `apps/web/src/history/proxy.ts`
  - `apps/web/src/ui/admin-panels.tsx`
  - `apps/web/src/ui/coach-panels.tsx`
  - `apps/web/src/ui/document-panel.tsx`
  - `apps/web/src/ui/product-chat.tsx`
  - `infra/phase4/Dockerfile.api`
  - `infra/phase4/deploy_config.py`
  - `infra/phase4/docker-compose.phase4.yml`
  - `infra/phase4/preview.py`
  - `infra/phase4/proxy/ip_test.conf`
  - `infra/phase4/proxy/production.conf`
  - `infra/postgres/migrations/026_phase4_document_ingestion.sql`
  - `src/phase4/admin/service.py`
  - `src/phase4/assessments/context.py`
  - `src/phase4/ingestion/service.py`
  - `src/phase4/ingestion/storage.py`
  - `src/phase4/ingestion/tabular_parser.py`
  - `src/phase4/ingestion/vision_adapter.py`
  - `src/phase4/release/migrations.py`
  - `src/phase4/reviews/sanitizer.py`
  - `tests/phase4/test_slice12_memar_financial_engine.py`
  - `tests/phase4/test_slice13_document_ingestion.py`

- شواهد ثبت‌شده: 
