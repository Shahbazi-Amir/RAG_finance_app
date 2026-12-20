# تحویل نهایی بک‌اند فاز ۴ — F2

شاخهٔ تحویل `phase4/main` | PostgreSQL 17.11 | دامنهٔ میگریشن محصول `018..039` | افزوده‌های A تا F2. کد و پذیرش محلی آمادهٔ تحویل‌اند. برای انتشار روی مقصد، تگ بازبینی‌شده و گیت‌های عملیاتی پایین لازم است. اجرای نهایی محلی `pytest tests/phase4 -q -rs` روی PostgreSQL 17.11: ۴۹۱ موفق، صفر شکست، ۴۸ skip گیت پذیرش مدل واقعی و یک هشدار deprecation در TestClient (۱۰۱٫۹۸ ثانیه). خروجی `export_openapi.py` بدون drift بود. ساخت و اعتبارسنجی آرشیو با تگ مصنوعی در fixture موقت تأیید شد؛ بستهٔ واقعی F2 پس از ثبت و تگ مالک ساخته می‌شود.

## ۱. ماتریس تطابق ۹ حوزهٔ قرارداد فاز ۴

مبنای ماتریس، `PROJECT_BRIEF.md`، [نقشهٔ ساخت فاز ۴](MASTER_BUILD_MAP_FA.md) و [کارنامهٔ تحویل قبلی](PHASE4_CLOSURE_AND_HANDOFF_REPORT.md) است. متن اصلی شماره‌گذاری‌شدهٔ پیوست ۱ قرارداد در فایل‌های قابل‌دسترسی مخزن پیدا نشد. تطبیق لفظ‌به‌لفظ شمارهٔ بندها با نسخهٔ رسمی قرارداد نیازمند دریافت آن است. جدول زیر پوشش فنی ۹ حوزهٔ ثبت‌شدهٔ پروژه و شواهد قابل بازاجرای آن‌ها را نشان می‌دهد.

| حوزهٔ تحویل | ماژول‌ها و میگریشن‌ها | شاهد محلی و وضعیت پذیرش |
|---|---|---|
| ۱. مربی هوشمند، دانش مستند و گفت‌وگو | `orchestrator/`، Worker فریز، `030..033` | `test_orchestrator_matrix.py`، `test_slice_a_unified_financial_gate.py`، `test_slice16_cleo_parity_and_ledger.py`؛ مدل واقعی و کیفیت فارسی مقصد باز |
| ۲. پرونده، محاسبات سلامت و دفتر مالی | `profile/`، `calculators/`، `ingestion/ledger.py`، `018,025,026,029,034` | `test_calculators_and_profile.py`، `test_slice12_memar_financial_engine.py`، `test_slice17_ledger.py`؛ محاسبه و RLS محلی |
| ۳. سنجش، پلکان و آزمون‌های نسخه‌دار | `assessments/`، `domain/`، `019,022,023,036`، ابزار F1 | `test_slice10_assessment_packs.py`، `test_slice19_consultation_and_assessments.py`، `test_slice_f1_bulk_assessments.py`؛ فایل واقعی آزمون و تأیید علمی باز |
| ۴. اقدام، کاربرگ، آموزش و گواهی | `actions/`، `assessments/learning.py` و `courses.py`، `020,025,027,028,033` | `test_slice12_memar_financial_engine.py`، `test_slice15_learning.py`، `test_p6_personalization.py`؛ محتوای دوره و کاربرگ‌ها نیازمند نظر نهایی کارفرما |
| ۵. ارجاع تخصصی و پاسخ صوتی | `reviews/`، `024,036` | `test_slice11_specialist_review.py`، `test_slice19_consultation_and_assessments.py`؛ بستهٔ مشاوره، رضایت و صوت خصوصی آزموده شده، ذخیرهٔ مقصد باز |
| ۶. غنی‌سازی علمی و بانک پرسش‌ها | `enrichment/`، `035,039` | `test_slice18_enrichment.py`؛ پیش‌نویس، تأیید، انتشار، rollback و sync آزموده شده، تقویت بازیابی روی کالکشن مقصد باز |
| ۷. پلن، پرداخت، کنتور و پشتیبانی | `billing/`، `support/`، `037,038` | `test_slice20_billing_and_support.py`؛ پرداخت آفلاین، آداپتور زرین‌پال با ترنسپورت آزمایشی، سهمیه و تیکت آزموده شده، مرچنت و قیمت حقیقی باز |
| ۸. هویت، امنیت مالک، مدیریت و HR | Keycloak/PKCE، `admin/`، `021` و RLS همهٔ جداول، `standalone.py` | `test_keycloak_recovery.py`، `test_slice_e2_rls_and_contracts.py` و smoke؛ Bearer و Signed BFF روی دیتابیس واقعی، کنترل نقش و کف SQL پنج نفر؛ ایمیل واقعی و CI مقصد باز |
| ۹. تحویل API، استقرار و رابط ماژولار | `apps/api/standalone.py`، `apps/api/schemas.py`، `release/`، `scripts/phase4/`، `infra/phase4/`، runner `018..039` | `test_slice_e_standalone_openapi.py`، `test_slice8_release_pack.py`، `test_slice9_turnkey_deploy.py`، `test_p7a_preflight.py`؛ قرارداد، بسته و پیش‌پرواز محلی آماده، رابط جدید و استقرار مقصد باز |

## ۲. بستهٔ تحویل تیم React + Tailwind

- [سند OpenAPI 3.1](openapi.json) شامل ۹۱ مسیر و ۱۰۶ عملیات با پوشش Schema موفق ۱۰۰٪ و [قرارداد فارسی مصرف API](FRONTEND_API_CONTRACT_FA.md). این دو فایل مبنای تولید نوع و اتصال UI هستند.
- سرویس مستقل FastAPI از `apps.api.standalone:app` روی پایگاه ایزولهٔ PostgreSQL 17.11 با خط‌مبنای `001..017` و میگریشن `018..039` اجرا می‌شود. در محیط API، `DB_APP_DSN` با نقش غیرسوپریوزر `history_app` و `AUTH_MAPPER_DSN` با نقش `auth_mapper` را خصوصی تنظیم کنید. `PHASE4_OIDC_ISSUER`، `PHASE4_OIDC_AUDIENCE`، `PHASE4_OIDC_JWKS_URL` و `PHASE4_CORS_ALLOWED_ORIGINS=http://localhost:5173` را برای IdP تست و origin واقعی UI تنظیم کنید.

```bash
python -m scripts.phase4.run_migrations
python -m uvicorn apps.api.standalone:app --host 127.0.0.1 --port 8081
python scripts/phase4/export_openapi.py
npx openapi-typescript docs/phase4/openapi.json -o src/api/schema.d.ts
```

دستور migration فقط در محیط مالک میگریشن با `PHASE4_MIGRATION_DSN` اجرا می‌شود. Swagger در `http://127.0.0.1:8081/docs` و JSON در `/openapi.json` است. رابط با جریان OIDC/PKCE توکن دسترسی معتبر می‌گیرد و `Authorization: Bearer <JWT>` می‌فرستد؛ مالک از issuer/sub در سرور نگاشت می‌شود و نقش JWT همراه با عضویت SQL کنترل می‌شود. CORS فهرست originهای کامل جداشده با ویرگول است. خطاها `application/problem+json` با `trace_id` دارند. قرارداد Signed BFF موجود برای پشتهٔ فعلی حفظ شده است. سرویس Standalone در مقصد جدید به reverse proxy HTTPS و پروفایل OIDC مستقلِ تأییدشده نیاز دارد؛ Compose پایه همچنان پشتهٔ BFF است.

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

- [ ] استقرار مقصد مستقل آروان با AVX2 قابل مشاهده در Worker، RAM/دیسک، بکاپ/restore و تگ بازبینی‌شدهٔ F2. سپس `build_transfer_bundle.sh --ref "$REVIEWED_TAG" --output phase4-release.tar.gz`، کنترل SHA-256، پیش‌پرواز و smoke طبق [runbook](DEPLOYMENT_RUNBOOK_AVX2.md).
- [ ] در checkout تمیز همان SHA، اجرای رگرسیون backend روی PostgreSQL 17 و پذیرش ۴۸ سناریوی مدل واقعی با `PHASE4_P1_REAL_MODEL_TEST=1` و `PHASE4_PREVIEW_LLM_URL/KEY/MODEL` و دو تست دارایی engine پین‌شده. `python -m src.phase4.release.acceptance --run --pack /path/to/phase4-release.tar.gz --target https://staging.example.test --test-tree /path/to/same-sha --manual-evidence /private/evidence.json`؛ هیچ skip در گیت مقصد پذیرفته نیست.
- [ ] ثبت CI سبز واقعی از workflow `.github/workflows/auth-idp.yml` روی SHA مورد پذیرش با Keycloak/Mailpit، delivery و انقضای توکن و ابطال نشست. تأیید SMTP واقعی مقصد جداگانه است.
- [ ] پذیرش علمی دکتر کمیل رودی: ترتیب پلکان، آزمون‌ها، منبع/اعتبار و لحن فارسی؛ فایل ۱۰۰ آزمون، تکمیل ریسک و تصویب قیمت‌ها.
- [ ] اتصال و پذیرش پوستهٔ جدید React + Tailwind در نقش‌های عضو، متخصص، ادمین و HR، smoke پرداخت واقعی، تست ذخیرهٔ صوت و همگام‌سازی Qdrant مقصد. اتصال خودکار پیامک بانکی و گرافیک اختصاصی آژانس در فاز ۵ باقی می‌مانند.
