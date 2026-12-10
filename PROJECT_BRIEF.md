# PROJECT_BRIEF.md — مرجع زندهٔ فاز ۴ (ragfinance.ir)

## ۱. هویت محصول و خط مبنا
- **محصول:** مربی هوشمند و سامانهٔ سنجش سلامت مالی (B2B سازمانی + B2C) بر پایهٔ منابع ممیزی‌شده و متدولوژی دکتر کمیل رودی.
- **شاخهٔ مبنا:** `phase4/main` ساخته‌شده از تگ `prompt-v21` (نسخهٔ زندهٔ فاز ۳ روی `phase3/completion` دست‌نخورده می‌ماند).
- **موتور دانش (حفظ‌شده):** `Frozen V4` روی `infra/nb23-v4/worker.py` (۳٬۴۸۸ قطعه، Qdrant `Multilingual E5 Small` + `BM25` + `MiniLM ONNX INT8`)، مدل تولید `Gemini-2.5-Flash-lite` از طریق `infra/nb23-v4/arvan_gateway.py` و کش عمومی `grounded-cache-v29`.
- **سرور هدف:** آروان `4 vCPU / 11 GiB RAM` (فعلاً بدون `AVX2`؛ گلوگاه ONNX ~۱۸ ثانیه). بنابراین مسیر محاوره و محاسبه باید بدون درگیری Worker و زیر ۱ تا ۲ ثانیه پاسخ دهد.

## ۲. پشتهٔ فنی قفل‌شده (ADR)
- **بک‌اند:** FastAPI (`apps/api/routers/`)، `psycopg 3`، `httpx`، ارکستراتور سبک Tool-Calling (بدون `LangChain`) در `src/phase4/orchestrator/`.
- **دیتابیس:** PostgreSQL `17.11` با میگریشن‌های `001..017` (اسکیماهای `auth_l1` و `history_l1` با `FORCE RLS`). اسکیمای جدید فاز ۴: `coach_l1` از میگریشن `018` به بعد.
- **احراز هویت:** Keycloak `26.8.2` (PKCE) در `src/phase3/auth/` و `apps/web/src/auth/`. فراموشی رمز ایمیل از طریق SMTP داخلی Keycloak (تست محلی با `Mailpit`).
- **فرانت‌اند (`apps/web`):** `Next.js 16.4.5` + `React 19.3.1` + `Tailwind CSS (RTL)` + `shadcn/ui` + `@tanstack/react-query` + `Recharts` (الگوی ۳: چت‌محور با کارت‌های تعاملی + ۴ تب متصل).

## ۳. نقشهٔ ۶ برش عمودی فاز ۴ (Vertical Slices)
| برش | محدودهٔ اتمیک | وضعیت |
|---|---|---|
| **Slice 1** | روتر Tool-Calling (`src/phase4/orchestrator`) با ۸ حالت ورودی + اتصال `worker.py` به عنوان Tool + پرامپت نهایی + SMTP فراموشی رمز Keycloak | 🟡 آمادهٔ شروع |
| **Slice 2** | میگریشن `018` (`coach_l1.financial_snapshots` با RLS) + محاسبه‌گرهای قطعی و نرمال‌ساز ریال/تومان (`src/phase4/calculators`) + API `/v1/profile` | ⚪ در انتظار |
| **Slice 3** | میگریشن `019` (`assessment_versions` و `assessment_attempts` با ذخیرهٔ خودکار `draft`) + تزریق زندهٔ اسنپ‌شات وضعیت کاربر به چت | ⚪ در انتظار |
| **Slice 4** | میگریشن `020` (`action_tasks`) + ارتقای `apps/web` به الگوی ۳ (۴ تب متصل، کارت‌های Dual-Channel وسط چت، چک‌لیست تیک‌خور، `100dvh` موبایل) | ⚪ در انتظار |
| **Slice 5** | مسیر آموزش تطبیقی متصل به ۳٬۴۸۸ قطعه + تمرین ۱سؤالی + تفکیک اجباری `direct_author` از `editorial_supervision` | ⚪ در انتظار |
| **Slice 6** | میگریشن `021–022` + داشبورد ناشناس HR با قفل SQL (`k >= 5`) + صف غنی‌سازی ۲۰سؤالی دکتر رودی (`enrichment_drafts`) با Rollback | ⚪ در انتظار |

## ۴. ۱۲ گیت ضدباگ (Acceptance Baseline)
۱) Dual-Channel + Fallback امن کارت وسط استریم؛ ۲) ماتریس ۸ ورودی روتر؛ ۳) حفظ چت/اسکرول پس از رفرش و عدم قفل چت دوم؛ ۴) `100dvh` و `<bdi>` در موبایل RTL؛ ۵) خواندن زندهٔ پروفایل در هر پیام؛ ۶) ذخیرهٔ خودکار `draft` در آزمون؛ ۷) نسخه‌بندی تغییرناپذیر آزمون و فرمول؛ ۸) نرمال‌ساز ریال/تومان و نمایش به حروف؛ ۹) قفل `k >= 5` در HR؛ ۱۰) قرنطینهٔ پیش‌نویس‌های غنی‌سازی AI تا تأیید دکتر؛ ۱۱) تفکیک نویسنده و سردبیر؛ ۱۲) کش فقط برای پرسش عمومی + `trace_id` سراسری.

## ۵. وضعیت فعلی و گام بعدی
- **آخرین نقطهٔ تکمیل‌شده:** Day-0 Clean Room روی شاخهٔ `phase4/main` (خروج `artifacts/` محلی به بکاپ، آرشیو گزارش‌های فاز ۳، ثبت قانون اساسی و ADRهای پایه).
- **گام بعدی فعال:** تدوین و اجرای **Slice 1** (روتر Tool-Calling و ماتریس ۸ ورودی).
