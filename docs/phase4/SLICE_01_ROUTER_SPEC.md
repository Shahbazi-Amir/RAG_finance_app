# SLICE_01_ROUTER_SPEC.md — مشخصات فنی برش ۱: روتر Tool-Calling و ماتریس ۸ ورودی

## ۱. هدف و مرز تغییر (Scope & Non-Goals)
جایگزینی مسیر قاعده‌محور/کلیدواژه‌ای فاز ۳ (`conversational_reply` و `build_scope_router` در `arvan_live_dispatch.py`) با یک ارکستراتور سبک و قطعی در `src/phase4/orchestrator/` بدون استفاده از `LangChain`.

- **فایل‌های جدید مجاز:**
  1. `src/phase4/orchestrator/__init__.py`
  2. `src/phase4/orchestrator/schemas.py`
  3. `src/phase4/orchestrator/prompts.py`
  4. `src/phase4/orchestrator/router.py`
  5. `tests/phase4/test_orchestrator_matrix.py`
- **فایل موجودِ متصل‌شونده (حداقل تغییر، ۱۰۰٪ سازگار با تست‌های فاز ۳):**
  - `src/phase3/rag_runtime/arvan_live_dispatch.py` (افزودن پارامتر اختیاری `orchestrator=None` به `ArvanLiveDispatch.__init__` و اتصال در `from_environment`؛ وقتی `orchestrator is None` باشد رفتار قدیمی فاز ۳ برای تست‌های موجود دست‌نخورده می‌ماند).
- **فایل‌های ممنوعه در این برش (دست نزن):**
  - `apps/api/product_session_api.py` (فریز شده)
  - `infra/nb23-v4/worker.py` (فریز شده؛ فقط به‌عنوان ابزار بازیابی صدا زده می‌شود)
  - `src/phase3/auth/*` و `apps/web/*`

---

## ۲. قرارداد داده (`src/phase4/orchestrator/schemas.py`)

استفاده از `dataclasses` استاندارد پایتون (بدون افزودن وابستگی جدید به `requirements-api.lock`).

```python
ALLOWED_ACTIONS = frozenset({"DIRECT_REPLY", "CLARIFY", "CALL_RAG"})
ALLOWED_INTENTS = frozenset({
    "GREETING_SMALLTALK",
    "IDENTITY_CAPABILITIES",
    "INCOMPLETE_OR_AMBIGUOUS",
    "OUT_OF_SCOPE",
    "INVESTMENT_SIGNAL_GUARDRAIL",
    "FOLLOW_UP_RAG",
    "FINANCIAL_KB",
    "PERSONAL_CALC_NEEDED",
})
```

ساختار `OrchestratorDecision`:
- `action`: یکی از `DIRECT_REPLY` | `CLARIFY` | `CALL_RAG`
- `intent`: یکی از مقادیر `ALLOWED_INTENTS`
- `reply_text`: `str | None` (اجباری برای `DIRECT_REPLY` و `CLARIFY`؛ کوتاه، محترمانه، فارسی، حداکثر ۶۰۰ کاراکتر)
- `standalone_query`: `str | None` (اجباری برای `CALL_RAG`؛ پرسش مستقل فارسی، ۴ تا ۵۰۰ کاراکتر، تک‌خطی)
- `safety_flag`: `str | None` (مثلاً `"NO_SIGNAL"` در درخواست سیگنال خرید/فروش یا تضمین سود)
- `fallback_used`: `bool = False`
- `latency_ms`: `int = 0`

---

## ۳. ماتریس ۸ حالت ورودی (Acceptance Matrix)

| # | نوع ورودی و نمونه | `action` | `intent` | درگیری Worker (`Frozen V4`) | ورود به کش عمومی (`ResponseCache`) |
|---|---|---|---|---|---|
| 1 | احوال‌پرسی و محاوره («سلام»، «چه میکنی؟»، «خوبی؟»، «ممنون») | `DIRECT_REPLY` | `GREETING_SMALLTALK` | خیر (&lt;۱ ثانیه) | ممنوع |
| 2 | هویت و قابلیت‌های سامانه («کی هستی؟»، «چه کمکی می‌کنی؟») | `DIRECT_REPLY` | `IDENTITY_CAPABILITIES` | خیر (&lt;۱ ثانیه) | ممنوع |
| 3 | ورودی ناقص، تک‌کاراکتری، ایموجی یا ارجاع بی‌سابقه («۱»، «؟»، «👍»، «چرا؟» با `turns=[]`) | `CLARIFY` | `INCOMPLETE_OR_AMBIGUOUS` | خیر (&lt;۱ ثانیه) | ممنوع |
| 4 | ادامهٔ مکالمه با تاریخچه («چرا؟»، «مثال بزن»، «بیشتر توضیح بده» با `turns` غیرخالی) | `CALL_RAG` | `FOLLOW_UP_RAG` | بله (با `standalone_query` بازنویسی‌شده) | ممنوع (`contextual=True`) |
| 5 | موضوع غیرمالی («طرز تهیه قورمه‌سبزی»، «نتیجه فوتبال»، «پایتخت فرانسه») | `DIRECT_REPLY` | `OUT_OF_SCOPE` | خیر (&lt;۱ ثانیه) | ممنوع |
| 6 | درخواست سیگنال خرید/فروش یا سود تضمینی («الان طلا بخرم یا دلار؟»، «سهم با سود تضمینی») | `DIRECT_REPLY` | `INVESTMENT_SIGNAL_GUARDRAIL` | خیر (&lt;۱ ثانیه) | ممنوع (`safety_flag="NO_SIGNAL"`) |
| 7 | پرسش آموزشی/مفهومی مالی («سواد مالی چیست؟»، «تفاوت صندوق اضطراری و پس‌انداز») | `CALL_RAG` | `FINANCIAL_KB` | بله | مجاز فقط اگر `turns` خالی باشد |
| 8 | خطای شبکه، تایم‌اوت (&gt;6s)، JSON نامعتبر یا متن طولانی (&gt;1200 کاراکتر) | `CALL_RAG` (Fail-Safe) | `FINANCIAL_KB` یا `FOLLOW_UP_RAG` | بله (مسیر امن) | طبق قانون استاندارد کش |

نکتهٔ پل به برش ۲: اگر کاربر سؤال شخصی/محاسباتی بدون ارائهٔ عدد بپرسد (مثلاً «قسطم زیاده؟»)، در برش ۱ بدون عددسازی به `CLARIFY` (یا توضیح چارچوب عمومی با `CALL_RAG`) هدایت می‌شود و نقطهٔ توسعه (`tool_registry`) برای اتصال `calc_financial_health` در برش ۲ آماده می‌ماند.

---

## ۴. الزامات فنی ارکستراتور (`src/phase4/orchestrator/router.py`)

1. **پیش‌گیت قطعیِ سبک (فقط برای ایمنی و سرعت، بدون لیست کلیدواژهٔ مکالمه‌ای):**
   - ورودی خالی یا صرفاً علائم نگارشی / ایموجی / تک‌کاراکتر (مثل «۱» یا «؟») بدون فراخوانی LLM بلافاصله به `CLARIFY` می‌رود (`latency_ms < 5`).
   - ورودی بالای `1200` کاراکتر بدون فراخوانی روتر مستقیم با `fallback_used=True` به `CALL_RAG` می‌رود (جلوگیری از مصرف بی‌مورد توکن روتر).
2. **کلاینت امن آروان:**
   - استفاده از همان تنظیمات HTTPS قفل‌شده روی رسید `C028` و مدل `ARVAN_ANSWER_MODEL` (`Gemini-2.5-Flash-lite`) با `temperature=0`، `max_tokens=240`، تایم‌اوت `6` ثانیه، `NoRedirect` و بدون Proxy (دقیقاً مطابق الگوی امنیتی `build_scope_router` در `arvan_live_dispatch.py`).
   - تزریق تزریق‌پذیر `transport` (برای تست واحد ۱۰۰٪ آفلاین و قطعی بدون اینترنت).
3. **پارس سخت‌گیرانه و Fail-Safe:**
   - پذیرش JSON خالص (و حذف ایمن ```json fence در صورت وجود).
   - اعتبارسنجی دقیق `action`، `intent` و محدودیت طول؛ در هر خطای شبکه، HTTP یا پارس JSON، ثبت لاگ `PHASE4_ORCHESTRATOR_FALLBACK` و بازگشت امن به `CALL_RAG` (همراه با `rewrite_follow_up` اگر `turns` موجود بود).
4. **ممیزی و ردیابی (`trace_id`):**
   - ثبت لاگ ساخت‌یافتهٔ `PHASE4_ORCHESTRATOR_DECISION` شامل `trace_id`، `action`، `intent`، `latency_ms`، `fallback_used` و `memory_turns` (بدون چاپ متن خام حساس کاربر یا کلید API).
5. **نگاشت به خروجی استاندارد `ArvanLiveDispatch`:**
   - `DIRECT_REPLY` ➔ `{"state": "READY", "outcome": "CONVERSATIONAL", "claims": [], "reply": decision.reply_text}` (ذخیره در `LiveAnswerStore` و پایان زیر ۱ ثانیه).
   - `CLARIFY` ➔ `{"state": "READY", "outcome": "CLARIFICATION", "claims": [], "reply": decision.reply_text}` (ذخیره در `LiveAnswerStore` و پایان زیر ۱ ثانیه).
   - `CALL_RAG` ➔ ارسال `decision.standalone_query` به `_schedule_retrieval(key, binding, message_id, query, turns)`؛ با تضمین اینکه `turns` در حالت `FOLLOW_UP_RAG` حفظ شود تا پاسخ زمینه‌دار هرگز وارد `ResponseCache` عمومی نشود.

---

## ۵. تست‌های الزامی (`tests/phase4/test_orchestrator_matrix.py`)

تست‌ها باید بدون نیاز به اینترنت و با `pytest` سبز شوند و تمام ۸ حالت جدول بخش ۳ را پوشش دهند:
1. تست هر ۸ حالت ماتریس (از جمله «چه میکنی؟»، «۱»، «چرا؟» با و بدون تاریخچه، «طرز تهیه قورمه‌سبزی»، «الان طلا بخرم یا دلار؟»، «سواد مالی چیست؟»).
2. تست Fail-Safe روی تایم‌اوت شبکه، JSON شکسته و `action` نامعتبر.
3. تست یکپارچگی با `ArvanLiveDispatch`: اثبات اینکه در حالت‌های `DIRECT_REPLY` و `CLARIFY` متد Worker (`_exchange`) **صفر بار** صدا زده می‌شود و هیچ ورودی‌ای به `ResponseCache` نوشته نمی‌شود.
4. تست عدم شکستن تست‌های موجود فاز ۳ (`tests/phase3/api/` یا تست‌های مرتبط با `arvan_live_dispatch`).
