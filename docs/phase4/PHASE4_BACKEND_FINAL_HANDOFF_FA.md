# تحویل نهایی بک‌اند فاز ۴ — G5

دامنهٔ تحویل محلی `phase4/main` شامل A تا F2 و G0 تا G5 بر PostgreSQL 17.11 و میگریشن‌های محصول `018..041` است. مبنای سفر E2E و هم‌ترازی بسته، کامیت `857109d` در G5-A است. G5-B smoke امضاشده و راه‌انداز محلی Standalone را اضافه کرد. `p4-backend-complete` نام تگ آمادهٔ ثبت پس از بازبینی مالک است. بستهٔ انتقال از همان تگ بازبینی‌شده ساخته می‌شود.

G1 تا G5 تکمیل و در محیط محلی با PostgreSQL 17.11 تأیید شدند. اجرای کامل محلی `pytest tests/phase4 -q -rs` در ۲۰ دسامبر ۲۰۲۶ روی PostgreSQL 17.11 واقعی شامل ۵۱۲ تست موفق، صفر شکست، ۴۹ skip و یک هشدار Starlette در ۲۵۵٫۷۷ ثانیه بود. ۴۸ skip مربوط به گیت اختیاری مدل واقعی و یک skip مربوط به نبود `pypdf` در آزمون شخصی‌سازی بود. صادرات OpenAPI بدون drift بود.

| برش | خروجی تحویل محلی |
|---|---|
| G1 | میگریشن `040`، حافظهٔ کیفی مالک‌محور، رضایت پرونده و بستهٔ ارجاع نسخه‌دار |
| G2 | میگریشن `041`، نقشهٔ چهارسبدی، پرسش موقعیت‌سنجی، چک‌این و تغییر شاخص‌های قطعی |
| G3 | ده نمای زنده و هشت اکشن تایپ‌شده، اجرای مجاز و replay با رسیدهای موجود |
| G4 | خوانش انتشار جاریِ همگام‌شده کنار Frozen V4، ابطال کش با تغییر انتشار و شخصی‌سازی خصوصی |
| G5 | سفر E2E، هم‌ترازی بسته، smoke امضاشده، راه‌انداز loopback و قفل OpenAPI |

## ۱. ماتریس تطابق ۹ بند قرارداد فاز ۴ (پیوست ۱)

شماره‌بندی و عناوین جدول مطابق پیوست ۱ قرارداد نهایی است. شواهد فنی بر اساس `PROJECT_BRIEF.md`، [نقشهٔ ساخت فاز ۴](MASTER_BUILD_MAP_FA.md) و [کارنامهٔ تحویل قبلی](PHASE4_CLOSURE_AND_HANDOFF_REPORT.md) ثبت شده‌اند.

| بند رسمی قرارداد | ماژول‌ها و میگریشن‌ها | شاهد محلی و وضعیت پذیرش |
|---|---|---|
| 1. ارتقای موتور RAG و شاخص‌های فنی دانش‌بنیان | Worker فریز، `orchestrator/retrieval_quality.py`، `orchestrator/answer_policy.py` و تله‌متری بازیابی؛ حفظ موتور و دارایی پین‌شده | `test_retrieval_quality.py`، `test_retrieval_telemetry.py`، `test_answer_policy.py`؛ پذیرش مدل واقعی، دو تست دارایی پین‌شده و شاخص‌های عملکرد مقصد باز |
| 2. چت هوشمند یکپارچه، حافظه مشترک و موقعیت‌سنجی فعال (الگوی ۳، ویجت‌های تعاملی، Query Rewriting، رفع خطای چندبخشی، پیام انتظار ۴مرحله‌ای، تفکیک ۵ حالت عدم پاسخ‌دهی) | `orchestrator/`، روتر مربی، تاریخچهٔ مشترک و جریان کارت‌ها، `030..033`؛ قرارداد API و UI فعلی | `test_orchestrator_matrix.py`، `test_slice_a_unified_financial_gate.py`، `test_slice16_cleo_parity_and_ledger.py`، `test_slice22_clarification.py`؛ رگرسیون محلی بک‌اند تأیید شده، مدل واقعی، لحن فارسی و پذیرش رابط جدید باز |
| 3. داشبورد سلامت مالی، سنجش سریع ۹۰ ثانیه‌ای، پلکان توانمندی مالی، مدل سه‌صندوقی و برنامه اقدام هفتگی | `profile/`، `calculators/`، `domain/`، `assessments/` و `actions/`؛ `018..020,022,025,029` | `test_calculators_and_profile.py`، `test_assessments_and_context.py`، `test_domain_grounding.py`، `test_slice12_memar_financial_engine.py`، `test_slice16_cleo_parity_and_ledger.py`؛ محاسبات قطعی و اقدامات مالک‌محور آزموده شده، تأیید علمی پلکان و پذیرش رابط باز |
| 4. پنل تولید و غنی‌سازی دانش دکتر رودی (Gate دوگانه: پاسخ تأییدشده + منبع جدید، API مدل دوم، صف بازبینی و بانک سؤالات Q&A Bank) | `enrichment/`، `apps/api/routers/enrichment.py`؛ `035,039` | `test_slice18_enrichment.py`؛ پیش‌نویس، تأیید علمی، انتشار، rollback، تولید آزمایشی مدل دوم و sync آزموده شده، کلید واقعی مدل دوم و بازیابی از کالکشن مقصد باز |
| 5. مدیریت و یکپارچه‌سازی آزمون‌ها (حدود ۱۰۰ آزمون، دسته‌بندی/تجمیع، اجرای دوطرفه در چت) و آکادمی دوره‌ها (۲ دورهٔ سواد مالی و تربیت مربی + ۴ کاربرگ عملیاتی) | `assessments/packs.py`، `assessments/hub.py`، `assessments/bulk_import.py`، `assessments/learning.py`، `assessments/courses.py` و `assessments/worksheets.py`؛ `019,022,023,025,027,028,033,036` | `test_slice10_assessment_packs.py`، `test_slice12_memar_financial_engine.py`، `test_slice15_learning.py`، `test_slice19_consultation_and_assessments.py`، `test_slice_f1_bulk_assessments.py`؛ ۱۰۰ بستهٔ فنی و تکرار ایدمپوتنت آزموده شده، دریافت فایل واقعی آزمون‌ها و تأیید محتوای دوره و کاربرگ‌ها باز |
| 6. دفتر ریزتراکنش دستی، ورود فایل Excel/CSV با تشخیص تکرار و چسباندن متن پیامک بانکی | `ingestion/ledger.py`، `ingestion/ledger_import.py` و روتر ledger؛ `034` | `test_slice17_ledger.py`، `test_slice_e2_rls_and_contracts.py`؛ CRUD، پیش‌نمایش، تأیید، تشخیص تکرار و جداسازی مالک آزموده شده‌اند؛ اتصال خودکار بانکی در دامنهٔ فاز ۵ است |
| 7. مسیر ارجاع به دکتر مشاور و ارسال پکیج وضعیت کاربر (پیش‌شرط تکمیل حداقلی پروفایل + پاسخ متنی یا فایل صوتی/پادکست) | `reviews/` و `apps/api/routers/reviews.py`؛ `024,036` | `test_slice11_specialist_review.py`، `test_slice19_consultation_and_assessments.py`، `test_slice_e2_rls_and_contracts.py`؛ پیش‌شرط پروفایل، بستهٔ مشاوره، رضایت و صوت خصوصی آزموده شده، ذخیرهٔ صوت و پذیرش مشاور در مقصد باز |
| 8. پلن‌بندی، سقف مصرف (توکن/پرسش)، تفکیک سطوح دسترسی و اتصال درگاه پرداخت واسط (مشروط به تحویل مرچنت‌کد و اینماد) | `billing/`، `support/`، `admin/`، `standalone.py` و Keycloak/PKCE؛ `021,037,038` و RLS مالک‌محور | `test_slice20_billing_and_support.py`، `test_slice_e2_rls_and_contracts.py`؛ سهمیه، پرداخت آفلاین و ترنسپورت آزمایشی زرین‌پال، RBAC و Signed/Bearer آزموده شده، مرچنت‌کد، اینماد، قیمت و درگاه حقیقی باز |
| 9. استقرار عملیاتی روی ابر آروان، تنظیم دامنه‌ها و ایمیل بازیابی رمز (SMTP)، مستندات دانش‌بنیان، آموزش و ۳۰ روز کاری پشتیبانی رفع باگ | `release/`، `scripts/phase4/`، `infra/phase4/`، `keycloak-recovery-provider/`، API مستقل و قرارداد OpenAPI؛ runner `018..041` | `test_keycloak_recovery.py`، `test_slice_e_standalone_openapi.py`، `test_slice8_release_pack.py`، `test_slice9_turnkey_deploy.py`، `test_p7a_preflight.py`؛ بستهٔ انتشار و مستندات تحویل محلی آماده، استقرار آروان، DNS، SMTP واقعی، CI مقصد، آموزش کارفرما و دورهٔ ۳۰ روز کاری پشتیبانی عملیاتی باز |

## ۲. بستهٔ تحویل تیم React + Tailwind

- [سند OpenAPI 3.1](openapi.json) شامل ۹۹ مسیر و ۱۱۶ عملیات با پوشش Schema موفق ۱۰۰٪ و [قرارداد فارسی مصرف API](FRONTEND_API_CONTRACT_FA.md). این دو فایل مبنای تولید نوع و اتصال UI هستند.
- سرویس مستقل FastAPI از `apps.api.standalone:app` روی پایگاه ایزولهٔ PostgreSQL 17.11 با خط‌مبنای `001..017` و میگریشن `018..041` اجرا می‌شود. در محیط API، `DB_APP_DSN` با نقش غیرسوپریوزر `history_app` و `AUTH_MAPPER_DSN` با نقش `auth_mapper` را خصوصی تنظیم کنید. `PHASE4_OIDC_ISSUER`، `PHASE4_OIDC_AUDIENCE`، `PHASE4_OIDC_JWKS_URL` و `PHASE4_CORS_ALLOWED_ORIGINS=http://localhost:5173` را برای IdP تست و origin واقعی UI تنظیم کنید.

```bash
python -m scripts.phase4.run_migrations
python scripts/phase4/run_standalone_local.py --print-dev-token
python scripts/phase4/export_openapi.py
npx openapi-typescript docs/phase4/openapi.json -o src/api/schema.d.ts
```

دستور migration را با `PHASE4_MIGRATION_DSN` و نقش مالک میگریشن اجرا کنید. برای راه‌انداز، DSN هر دو نقش را با `host=127.0.0.1` به همان پایگاه ایزوله وصل کنید. راه‌انداز آمادگی حافظه، نقشه، چک‌این و نگاشت هویت را بررسی می‌کند. Swagger در `http://127.0.0.1:8000/docs` و JSON در `/openapi.json` است. CORS محلی originهای `http://localhost:3000`، `http://127.0.0.1:3000`، `http://localhost:5173` و `null` را برای فایل HTML مستقیم می‌پذیرد.

گزینهٔ `--print-dev-token` هدر Bearer عضو آزمایشی را با کلید HS256 موقتِ همان اجرا و اعتبار ۳۰ دقیقه چاپ می‌کند. در اجرای عادی بدون این گزینه، Standalone از OIDC پیکربندی‌شده استفاده می‌کند. توکن آزمایشی را در ترمینال خصوصی نگه دارید. راه‌انداز در حالت production یا bind بیرون از `127.0.0.1` با کد غیرصفر متوقف می‌شود. در مقصد، Standalone از OIDC/PKCE و reverse proxy HTTPS استفاده می‌کند. مالک از issuer/sub نگاشت می‌شود و خطاها شناسهٔ `trace_id` دارند. قرارداد Signed BFF همچنان مسیر پشتهٔ پایهٔ Compose است.

## ۳. ورودی‌های کارفرما و محل فعال‌سازی

جدول برای آماده‌سازی سریع تنظیمات پس از فراهم‌شدن پیش‌نیازهای محیط ایزوله است. زمان دریافت اعتبارنامه، DNS، تأیید علمی و پذیرش درگاه تابع سرویس مقصد است.

| تحویلی کارفرما | محل اتصال و فرمان |
|---|---|
| فایل حدود ۱۰۰ آزمون و سؤال‌های ۱ تا ۸ آزمون ریسک با گزینه، امتیاز و متادیتا | [قالب JSON](ASSESSMENT_BULK_IMPORT_TEMPLATE.json) یا [CSV](ASSESSMENT_BULK_IMPORT_TEMPLATE.csv). `python scripts/phase4/import_assessment_packs.py --input assessments.json --actor-owner-id "$ADMIN_OWNER_ID" --dry-run --report-json report.json`؛ پس از بررسی `--apply`، و پس از تأیید محتوایی `--publish`. برای ریسک ناقص گیت انتشار بسته است. |
| مرچنت‌کد معتبر زرین‌پال، URL بازگشت HTTPS، اینماد/شرایط درگاه | `PHASE4_PAYMENT_PROVIDER=zarinpal`، `PHASE4_PAYMENT_MODE=zarinpal_sandbox` یا بعد از پذیرش `zarinpal_production`، `PHASE4_PAYMENT_MERCHANT_CODE`، `PHASE4_PAYMENT_CALLBACK_URL`. رابط بازگشت Authority و Status را به callback سفارش می‌دهد. |
| URL کامل OpenAI-compatible، کلید و نام مدل دوم | `PHASE4_ENRICHMENT_LLM_URL`، `PHASE4_ENRICHMENT_LLM_KEY`، `PHASE4_ENRICHMENT_LLM_MODEL`. ایندکس مستقل با `PHASE4_ENRICHMENT_QDRANT_URL`، `PHASE4_ENRICHMENT_COLLECTION=phase4_enrichment_public` و در صورت نیاز `PHASE4_ENRICHMENT_QDRANT_KEY`. پس از تأیید علمی انتشار، `python scripts/phase4/sync_enrichment_index.py --owner "$ADMIN_OWNER_ID"`. |
| SMTP: میزبان، فرستنده، پورت، TLS و در صورت احراز، نام کاربری/رمز | `PHASE4_SMTP_HOST`، `PHASE4_SMTP_FROM`، `PHASE4_SMTP_SECURITY`، `PHASE4_SMTP_PORT`، `PHASE4_SMTP_USERNAME`، `PHASE4_SMTP_PASSWORD`. فایل خصوصی `smtp.json` در وضعیت استقرار render می‌شود یا `python infra/phase4/keycloak_recovery.py --credential-file /private/smtp-credential.json --output /private/smtp.json`. اپراتور Keycloak تنظیم transport را در realm کاندید اعمال و بازخوانی می‌کند؛ فعال‌سازی recovery تابع گیت ایمیل و ابطال نشست است. |
| دامنهٔ API/UI و IdP، گواهی و redirect مجاز | `DOMAIN`، `PHASE4_OIDC_ISSUER`، `PHASE4_OIDC_AUDIENCE`، `PHASE4_OIDC_JWKS_URL`، `PHASE4_CORS_ALLOWED_ORIGINS`؛ DNS و TLS و client/redirect/PKCE در IdP و proxy مقصد آماده شوند. |
| تأیید کتبی علمی ترتیب پلکان، فرمول، پرسش‌ها و لحن | بازبینی نسخهٔ `domain/competency_ladder.json` و بسته‌های `domain/packs/memar.json` و ثبت شناسهٔ تأیید. تأیید نسخهٔ موجود نیازمند تغییر کد نیست. اصلاح محتوای علمی باید به‌صورت نسخهٔ بازبینی‌شده و از مسیر اعتبارسنجی/انتشار انجام شود. |
| قیمت پنج پلن به تومان و سقف پرسش و توکن و امکانات | فهرست `GET /v1/billing/plans`؛ ادمین `PATCH /v1/admin/billing/plans/{code}` با `price_toman`، `question_limit`، `token_limit` و `modules` طبق OpenAPI. مقادیر اولیه آزمایشی‌اند. |
| فضای ذخیرهٔ صوت و اسناد در مقصد | `PHASE4_CONSULTATION_AUDIO_DIR=/var/lib/ragfinance/consultation-audio` در Compose و `PHASE4_UPLOADS_DIR` طبق runbook. دسترسی خصوصی سرویس و بکاپ هر دو مسیر لازم است. |

کلیدها و DSNها در فایل بیرون مخزن با مجوز محدود نگهداری شوند. شرایط اختیاری در [قالب محیط](../../infra/phase4/.env.phase4.example) آمده‌اند و `ip_test` با مقادیر خالی و sandbox آفلاین کار می‌کند.

## ۴. گیت‌های عملیاتی باقی‌مانده

- [ ] استقرار مقصد مستقل آروان با AVX2 قابل مشاهده در Worker، RAM/دیسک، بکاپ/restore و تگ بازبینی‌شدهٔ تحویل. سپس `build_transfer_bundle.sh --ref "$REVIEWED_TAG" --output phase4-release.tar.gz`، کنترل SHA-256، پیش‌پرواز و smoke طبق [runbook](DEPLOYMENT_RUNBOOK_AVX2.md).
- [ ] در checkout تمیز همان SHA، اجرای رگرسیون backend روی PostgreSQL 17 و پذیرش ۴۸ سناریوی مدل واقعی با `PHASE4_P1_REAL_MODEL_TEST=1` و `PHASE4_PREVIEW_LLM_URL/KEY/MODEL` و دو تست دارایی engine پین‌شده. `python -m src.phase4.release.acceptance --run --pack /path/to/phase4-release.tar.gz --target https://staging.example.test --test-tree /path/to/same-sha --manual-evidence /private/evidence.json`؛ هیچ skip در گیت مقصد پذیرفته نیست.
- [ ] ثبت CI سبز واقعی از workflow `.github/workflows/auth-idp.yml` روی SHA مورد پذیرش با Keycloak/Mailpit، delivery و انقضای توکن و ابطال نشست. تأیید SMTP واقعی مقصد جداگانه است.
- [ ] پذیرش علمی دکتر کمیل رودی: ترتیب پلکان، آزمون‌ها، منبع/اعتبار و لحن فارسی؛ فایل ۱۰۰ آزمون، تکمیل ریسک و تصویب قیمت‌ها.
- [ ] اتصال و پذیرش پوستهٔ جدید React + Tailwind در نقش‌های عضو، متخصص، ادمین و HR، smoke پرداخت واقعی، تست ذخیرهٔ صوت و همگام‌سازی Qdrant مقصد. اتصال خودکار پیامک بانکی و گرافیک اختصاصی آژانس در فاز ۵ باقی می‌مانند.
