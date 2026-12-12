# گزارش بستن فاز ۴ و ۴.۱ و تحویل فنی

## خلاصهٔ مدیریتی و حدود تحویل

شاخهٔ بررسی‌شده `phase4/main` است؛ ۱۳ برش از `p4-slice1-router` تا `p4-slice13-document-ingestion` تگ واقعی دارند. نقطهٔ نهایی کد `20aaf9a` است. کارنامهٔ [برش‌های ۱ تا ۱۳](SLICE_LEDGER_01_TO_13.md) SHA کامل، مسیر فایل‌ها و شواهد هر گیت را ثبت می‌کند. در این گزارش، فاز ۴ و توسعه‌های تکمیلی موسوم به ۴.۱ همان محدودهٔ این ۱۳ برش‌اند؛ تگ مستقل ۴.۱ در فهرست `p4-*` وجود ندارد.

پیاده‌سازی و تأیید محلی بسته شده است؛ تأیید عملیاتی میزبان مقصد و تأیید علمی نهایی باز هستند. بستن توسعه به معنی تأیید تولید یا تأیید علمی تمام فرمول‌ها نیست. منابع این گزارش `PROJECT_BRIEF.md`، `DECISIONS_LOG.md`، تاریخچهٔ تگ‌ها، SQLهای ۰۱۸ تا ۰۲۶ و کد جاری‌اند؛ آرشیو خوانده نشده است. نتایج آزمون زیر گزارش تاریخی مخزن هستند و در این تسک Docs-Only دوباره اجرا نشده‌اند.

## نقشهٔ معماری فنی

مرورگر RTL در `apps/web` با Next.js 16.4.5 و React 19.3.1، چهار تب مشاور و کارت‌های خصوصی چت، آزمون، مدیریت، متخصص و کاربرگ‌ها را ارائه می‌کند. BFF درخواست‌ها را به API خصوصی امضا می‌کند. پشتهٔ هدف Brief شامل Tailwind/shadcn، React Query و Recharts است؛ `apps/web/package.json` فعلی فقط Next/React/React DOM را به‌عنوان وابستگی اجرایی ثبت کرده و رادار برش ۱۰ با SVG پیاده شده است؛ نصب همهٔ کتابخانه‌های هدف ادعا نمی‌شود.

FastAPI مسیرهای جدید را از `apps/api/routers/` mount می‌کند. `product_session_api.py` نقطهٔ اتصال به تراکنش امضاشدهٔ موجود است. منطق جاری علاوه بر `orchestrator/`، `calculators/` و `assessments/` در `profile/`، `actions/`، `admin/`، `domain/`، `reviews/`، `ingestion/` و `release/` قرار دارد؛ این نقشه توصیف ساختار واقعی است. psycopg 3، HTTPX و ارکستراتور سبک بدون LangChain استفاده می‌شوند.

روتر Tool-Calling با تاریخچه و JSON اعتبارسنجی‌شده بین پاسخ مستقیم، رفع ابهام و فراخوانی RAG تصمیم می‌گیرد. محاسبه‌گرهای سلامت، امتیاز بسته و موتور سه صندوق قطعی‌اند؛ LLM مفسر و انتخاب‌کنندهٔ ابزار/کارت است. زمینهٔ خصوصی در هر پیام تازه خوانده می‌شود و به بازیابی عمومی فرستاده نمی‌شود. `Frozen V4` در `infra/nb23-v4/worker.py` ابزار دانش باقی مانده است. اتصال ارکستراتور در `src/phase3/rag_runtime/arvan_live_dispatch.py` وجود دارد؛ ایزوله‌سازی به معنی نبود این اتصال نیست. هستهٔ Worker و احراز هویت فاز ۳ حفظ شده‌اند.

هویت بر Keycloak/PKCE و پذیرش امضاشده، mTLS و تراکنش مالک تکیه دارد. `history_app` فاقد superuser و BYPASSRLS است؛ سیاست‌های `app.owner_id` و توابع کنترل‌شدهٔ مدیریتی، دسترسی مالک و نقش را محدود می‌کنند. جداول coach_l1 دارای ENABLE و FORCE RLS و ارجاع مالک هستند؛ ارجاع برخی جداول مرجع nullable است، نه الزام مالک غیرتهی برای تمام سطرها. HR علاوه بر عضویت، قفل SQL `HAVING COUNT(*) >= 5` و حد نصاب تنظیم‌شده دارد. پروندهٔ متخصص ساخت‌یافته و ناشناس است؛ تماس خوداظهاری فقط با رضایت قابل‌لغو همان پرونده نمایش داده می‌شود. تفکیک `direct_author` و `editorial_supervision` در قرارداد استناد/کارت حفظ می‌شود. اسناد و پروفایل خصوصی وارد Qdrant یا کش عمومی نمی‌شوند.

## میگریشن‌ها و جداول coach_l1

فایل‌های زیر همگی در `infra/postgres/migrations/` هستند. نام جدول در این جدول با پیشوند `coach_l1.` خوانده شود.

| شماره و فایل | جدول‌ها و اثر |
|---|---|
| `018_financial_snapshots.up.sql` | ایجاد `financial_snapshots`؛ مبالغ نرمال‌شده و نتیجهٔ قطعی، FK مالک و RLS |
| `019_assessments.up.sql` | ایجاد `assessment_versions` و `assessment_attempts`؛ نسخهٔ تغییرناپذیر و draft/submit |
| `020_action_tasks.up.sql` | ایجاد `action_tasks`؛ اقدام مالک‌محور |
| `021_admin_and_b2b_hr.up.sql` | ایجاد `organizations`، `organization_members` و `system_settings`؛ RBAC و گزارش تجمیعی |
| `022_domain_assessment.up.sql` | جدول جدید ندارد؛ انتشار آزمون پنج‌بُعدی ۱۵سؤالی در `assessment_versions` |
| `023_phase4_assessment_packs.sql` | توسعهٔ نسخه‌ها/attemptها برای pack؛ ایجاد `assessment_pack_audit` و بسته‌های معمار عمارت |
| `024_phase4_specialist_review.sql` | ایجاد `specialist_review_requests`، `specialist_review_notes` و `audit_logs`؛ نقش متخصص، رضایت و تصمیم |
| `025_phase4_memar_financial_engine.sql` | توسعهٔ `financial_snapshots` و تنظیمات؛ ایجاد `user_worksheets` |
| `026_phase4_document_ingestion.sql` | ایجاد `uploaded_documents` و `extraction_drafts`؛ FK ترکیبی سند/مالک و تأیید تراکنشی |

در مجموع ۱۵ جدول coach_l1 وجود دارد. دفتر هش `coach_release.migrations` خارج از این اسکیمای محصول است. runner در `src/phase4/release/migrations.py` هر ۹ فایل را در یک تراکنش با advisory lock اجرا و هش را کنترل می‌کند؛ بازاجرا روی نسخهٔ یکسان بدون اعمال مجدد است. راستی‌آزمایی runner هنوز baseline فعال `quick_15` با ۱۵ سؤال را بررسی می‌کند و وجود نسخه‌های رسمی pack را نیز می‌سنجد؛ این با آزمون مستقل ۲۴سؤالی تعارض ندارد. برای ۰۱۸ تا ۰۲۲ فایل down موجود است؛ ۰۲۳ تا ۰۲۶ فایل down مجزا ندارند. مسیر اصلی rollback، حفظ مقصد و بازیابی بکاپ مستقل است؛ حذف دستی جدول یا دفتر هش راه بازگشت نیست.

## فهرست API فاز ۴ به تفکیک نقش

فهرست از ثبت مسیرها در هشت فایل `apps/api/routers/*.py`، شامل ثبت پویا با `add_api_route` استخراج شده است. مسیرهای چت/تاریخچه/نشست موجود فاز ۳، API جدید فاز ۴ محسوب نشده‌اند. همهٔ مسیرها پذیرش امضاشده دارند؛ `user` در این جدول کاربر احرازشده است و نقش عضویت عادی دیتابیس `member` نام دارد. نقش‌های بالاتر می‌توانند قابلیت مالک‌محور حساب خود را هم داشته باشند.

| نقش | روش و مسیر | منبع/قید |
|---|---|---|
| user | `GET, POST /v1/profile` | `profile.py`؛ پروفایل مالک |
| user | `GET /v1/coach-access` | `admin.py`؛ قابلیت‌های حساب |
| user | `GET /v1/assessments/active`؛ `GET, PUT /v1/assessments/draft`؛ `POST /v1/assessments/submit` | `assessments.py` و `assessment_packs.py`؛ بدون query بستهٔ quick_15، با `?pack_code=...` بستهٔ انتخابی |
| user | `GET /v1/assessments/packs`؛ `GET /v1/assessments/packs/{pack_code}` | `assessment_packs.py`؛ کاتالوگ منتشرشده |
| user | `GET, POST /v1/actions`؛ `PATCH /v1/actions/{action_id}` | `actions.py` |
| user | `GET, PUT /v1/profile/memar-summary` | `memar.py` |
| user | `GET, POST /v1/worksheets`؛ `PUT /v1/worksheets/{worksheet_id}`؛ `POST /v1/worksheets/{worksheet_id}/to-actions` | `memar.py`؛ فیلتر اختیاری `worksheet_type` برای فهرست |
| user | `POST /v1/reviews/request`؛ `GET /v1/reviews/my`؛ `POST /v1/reviews/{review_id}/consent` | `reviews.py`؛ رضایت پروندهٔ خود |
| user | `POST /v1/documents/upload`؛ `GET /v1/documents`؛ `GET, DELETE /v1/documents/{ident}` | `documents.py`؛ upload چندبخشی |
| user | `PUT /v1/documents/drafts/{ident}`؛ `POST /v1/documents/drafts/{ident}/confirm`؛ `POST /v1/documents/drafts/{ident}/discard` | `documents.py`؛ شناسهٔ پیش‌نویس |
| specialist | `GET /v1/specialist/reviews`؛ `GET /v1/specialist/reviews/{review_id}`؛ `POST /v1/specialist/reviews/{review_id}/claim`؛ `POST /v1/specialist/reviews/{review_id}/decision` | `reviews.py`؛ کنترل نقش در توابع SQL، ادمین نیز مجاز |
| hr_viewer | `GET /v1/hr/report?org=...` | `admin.py`؛ سازمان مجاز و حد نصاب، مسیر مشترک با ادمین دارای دسترسی سازمان |
| admin | `GET /v1/admin/overview`؛ `GET /v1/admin/users`؛ `PATCH /v1/admin/users/{user_id}` | `admin.py`؛ cursor اختیاری کاربران |
| admin | `GET, PUT /v1/admin/settings` | `admin.py`؛ شامل تنظیمات مالی، ارجاع و Vision |
| admin | `GET, POST /v1/admin/assessment-packs`؛ `POST /v1/admin/assessment-packs/import` | `assessment_packs.py` |
| admin | `PUT /v1/admin/assessment-packs/{version_id}`؛ `POST /v1/admin/assessment-packs/{version_id}/validate`؛ `POST /v1/admin/assessment-packs/{version_id}/publish`؛ `POST /v1/admin/assessment-packs/{version_id}/archive`؛ `GET /v1/admin/assessment-packs/{version_id}/export` | `assessment_packs.py`؛ نسخه و ممیزی |

## ماتریس تطابق با «معمار عمارت» و اقلام باز

تطابق زیر با بستهٔ دامنهٔ موجود در مخزن است؛ جای بازبینی مستقل متن کتاب یا تأیید علمی را نمی‌گیرد.

| قابلیت | پیاده‌سازی و شاهد | وضعیت تحویل |
|---|---|---|
| پلکان پنج‌مرحله‌ای، شایستگی و اقدام | `domain/competency_ladder.json`، `test_domain_grounding.py` | پیاده‌سازی؛ آستانه‌های عملیاتی نیازمند بازبینی علمی |
| آزمون ۲۴سؤالی و رادار، بسته‌های نسخه‌دار | `domain/packs/memar.json`، `test_slice10_assessment_packs.py` | اجرا و ویرایشگر تست شده |
| ریسک و ترکیب سرمایه‌گذاری | `memar_risk_allocation` در همان JSON، فقط سؤال‌های ۹ و ۱۰ | draft؛ سؤال‌های ۱–۸ و امتیاز گزینه‌ها ناقص، انتشار ممنوع تا تکمیل و اعتبارسنجی |
| سه صندوق، ترازنامه، نیاز/خواسته و هزینه‌فرصت | `calculators/memar_engine.py`، `test_slice12_memar_financial_engine.py` | محاسبات قطعی و کاربرگ‌ها تست شده؛ توصیهٔ علمی نهایی باز |
| بررسی انسانی | `reviews/service.py` و `test_slice11_specialist_review.py` | صف ناشناس، رضایت و ممیزی تست شده؛ جای تأیید علمی دکتر رودی نیست |
| ورود اسناد | `ingestion/` و `test_slice13_document_ingestion.py` | اکسل/CSV، حذف متادیتا، fallback و Stage → Confirm تست شده؛ سرویس واقعی Vision باید جدا بررسی شود |
| بازیابی رمز | Keycloak موجود؛ Brief و تصمیم برش ۱ | SMTP واقعی و آزمون دریافت ایمیل باز |
| تحویل زیرساخت | `infra/phase4/`، runner، bootstrap و تست‌های release | Compose اعتبارسنجی شده؛ اجرای واقعی Docker و restore روی میزبان مقصد باز |
| تأیید محتوا و پایلوت | Brief و تصمیم برش ۶ | بازبینی علمی دکتر رودی و پایلوت آزمون باز |

## کارنامهٔ راستی‌آزمایی و ۱۲ گیت ضدباگ

طبق تصمیم ثبت‌شدهٔ برش ۱۳ و Brief: کل ۱۵۷ تست pytest فاز ۴ با PostgreSQL موقت ۱۷٫۱۱، شامل ۷ مورد اختصاصی اسناد (با پارامتری‌سازی)، ۱۶۹ تست وب، اعتبار Compose در دو حالت و بیلد تولیدی Next.js گذشته‌اند. ۱۶۹ تست وب مجموعهٔ موجود در اسکریپت `npm test` است؛ آن را ۱۶۹ سناریوی مرورگر یا Playwright نمی‌نامیم. تست‌های Node اختصاصی کارت‌ها نیز در کارنامهٔ برش‌های ۴ و ۷ ثبت‌اند. این اعداد خروجی اجرای تازهٔ این گزارش نیستند؛ لاگ خام اجرای CI تازه ضمیمه نشده است.

| گیت | شاهد در مخزن و وضعیت |
|---|---|
| ۱. Dual-Channel و fallback کارت | `test_slice7_web.mjs` و `test_slice7_eval_and_e2e.py`؛ تأیید محلی ثبت‌شده |
| ۲. ماتریس ۸ ورودی | `test_orchestrator_matrix.py`؛ تأیید محلی ثبت‌شده |
| ۳. حفظ چت/اسکرول، رفرش و چت دوم | مجموعهٔ وب موجود و برش‌های ۴/۷؛ تأیید محلی، بازآزمایی مرورگر مقصد لازم |
| ۴. موبایل RTL، 100dvh و bdi | `test_slice4_web.mjs` و وب موجود؛ پذیرش بصری مقصد لازم |
| ۵. خواندن زندهٔ پروفایل | `test_assessments_and_context.py` و eval برش ۷؛ تأیید محلی |
| ۶. autosave draft | همان تست assessments و چرخهٔ API؛ تأیید محلی |
| ۷. تغییرناپذیری نسخهٔ آزمون/فرمول | assessments و `test_slice10_assessment_packs.py`؛ تأیید محلی |
| ۸. ریال/تومان و نمایش حروف | `test_calculators_and_profile.py`؛ تأیید محلی |
| ۹. HR با k>=5 | `test_admin_and_hr.py` و smoke دو وضعیت؛ تأیید محلی، مقصد باز |
| ۱۰. قرنطینهٔ پیش‌نویس AI | pack validator و منع انتشار بستهٔ ناقص، Stage/Confirm اسناد؛ پوشش این مسیرها موجود، فرایند رسمی تأیید دکتر/خط لولهٔ عمومی enrichment تکمیل‌شده ادعا نمی‌شود |
| ۱۱. نویسنده در برابر سردبیر | قرارداد استناد موجود و آزمون‌های وب/کارت؛ حفظ تفکیک، ممیزی علمی محتوا باز |
| ۱۲. کش عمومی فقط پرسش عمومی و trace_id | ماتریس روتر، اتصال dispatcher و eval برش ۷؛ تأیید محلی |

۱۲ گیت، خط مبنای پذیرش‌اند؛ وجود فهرست به‌تنهایی به معنی ۱۲ تأیید مستقل تولید نیست. تحویل‌گیرنده باید نتایج زنده، محدودیت‌های UI، SMTP، تأیید علمی و گیت میزبان را طبق [راهنمای استقرار](DEPLOYMENT_RUNBOOK_AVX2.md) ببندد. تا آن زمان وضعیت دقیق «کد و تأیید محلی کامل؛ پذیرش عملیاتی و علمی باز» است.
