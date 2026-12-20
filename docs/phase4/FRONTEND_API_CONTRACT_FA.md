# قرارداد API مستقل فاز ۴ — G3

اپلیکیشن ASGI در `apps.api.standalone:app` و سند ماشین‌خوان در [openapi.json](openapi.json) قرار دارد. سند OpenAPI 3.1 شامل ۹۹ مسیر، ۱۱۶ عملیات، ۱۷ تگ و ۵۳ بدنهٔ درخواست مستند است. هر ۱۱۶ عملیات Schema پاسخ موفق دارد. پاسخ صوتی و درخواست‌های بارگذاری با media type و schema فایل مشخص شده‌اند. بخش‌های توسعه‌پذیر مانند تنظیمات امتیازدهی بسته‌ها، داده‌های کاربرگ و کارت‌های مربی ساختار JSON پویا دارند.

## نماها و اکشن‌های داخل چت (G3)

پاسخ ساختاریافتهٔ چت می‌تواند `ui_cards` با discriminator برابر `kind`، `chat_actions` با discriminator برابر `action_type` و `positioning_question` اختیاری داشته باشد. قالب پیام‌های قدیمی همچنان معتبر است. پاسخ‌های فرضی و خارج از حوزه به نماهای خصوصی G3 دسترسی ندارند.

| نما | `kind` |
|---|---|
| سلامت مالی و سه صندوق، پلکان توانمندی | `financial_health_summary`، `competency_ladder` |
| نقشهٔ راه، وضعیت چک‌این، اقدام‌های باز و تکمیل‌شده | `coaching_roadmap`، `checkin_progress`، `action_checklist` |
| گردش ماه و تراکنش‌ها، گام آزمون، درس و کاربرگ | `ledger_summary`، `assessment_card`، `learning_recommendation` |
| آمادگی پروندهٔ مشاوره، سهمیهٔ ماهانه | `consultation_package_preview`، `plan_quota_status` |

`POST /v1/coach/chat-actions/execute` همان شیء پیشنهادی شامل `action_id`، `action_type`، `payload`، `label_fa`، `requires_confirmation` و `idempotency_key` را می‌پذیرد. اگر پیشنهاد به تأیید نیاز دارد، پس از انتخاب کاربر `confirmed: true` را اضافه کنید. پاسخ `ok`، `action_type`، `summary_fa`، `result`، `refreshed_cards` و `next_chat_actions` دارد. کمبود پروندهٔ مشاوره با `ok: false` و `result.missing_fields` اعلام می‌شود. کلید یا payload تغییرکرده، نسخهٔ منقضی یا درخواست بی‌تأیید با ۴۰۹ و پیشنهاد متعلق به مالک دیگر با ۴۰۴ پاسخ می‌گیرد.

اکشن‌ها شامل `toggle_action_task`، `promote_roadmap_item`، `update_roadmap_item_status`، `record_checkin`، `answer_assessment_step`، `submit_consultation_request`، `complete_lesson_step` و `confirm_financial_proposal` هستند. برای تأیید مالی می‌توان «پیش‌نمایش ثبت» را همراه با شرح صریح مبلغ پرونده یا تراکنش و تاریخ میلادی فرستاد. Signed BFF، Bearer JWT و پیش‌نمایش از همان رسید مالک‌محور استفاده می‌کنند.

## نقشهٔ راه و چک‌این مربی (G2)

| عملیات | قرارداد |
|---|---|
| `GET /v1/coaching/roadmap` و `POST /v1/coaching/roadmap/refresh` | چهار سبد `emergency`، `medium_term`، `long_term` و `learning` را برمی‌گردانند. شناسه، وضعیت کاربر و پیوند اقدام در همگام‌سازی تکراری حفظ می‌شوند. |
| `PATCH /v1/coaching/roadmap/items/{item_id}` | بدنهٔ JSON با `status` برابر `active`، `completed` یا `dismissed`. |
| `POST /v1/coaching/roadmap/items/{item_id}/to-action` | اقدام موجود یا تازه را برمی‌گرداند. درخواست تکراری همان اقدام را می‌گیرد. |
| `GET /v1/coaching/checkin` | وضعیت زنده و دلتا نسبت به آخرین ثبت. دلتاهای بدون مبنا `null` هستند. پرسش موقعیت‌سنجی یک رشته یا `null` است. |
| `POST /v1/coaching/checkin` | ثبت رسمی با `201`. تکرار همین وضعیت در هفت روز رسید قبلی را بازمی‌گرداند و تغییر شواهد ثبت تازه می‌سازد. |

هر دو مسیر احراز هویت Signed BFF و Bearer JWT پشتیبانی می‌شوند. فقط PATCH بدنه می‌پذیرد. هفت روز بی‌تغییری، اقدام باز را راکد می‌کند. اتصال کارت‌ها به چت در G3 انجام می‌شود.

## اتصال

- دریافت access token از ارائه‌دهندهٔ OIDC و ارسال `Authorization: Bearer <JWT>` در هر درخواست.
- issuer، audience و JWKS باید با تنظیمات سرور مطابق باشند. نقش‌های realm یا claim مستقیم roles خوانده می‌شوند. مالک داخلی از نگاشت issuer و sub تعیین می‌شود و کنترل عضویت پایگاه داده نیز اعمال می‌شود.
- Origin کامل فرانت باید در تنظیمات CORS سرور ثبت شود. مسیر امضاشدهٔ BFF با `Authorization: BFF-Assertion <JWT>` همچنان در دسترس مسیر خصوصی موجود است.

| نقش | ماژول | مسیر |
|---|---|---|
| user/member | مربی و پرونده | /v1/coach/* ، /v1/coaching/* ، /v1/profile/* |
| user/member | تراکنش و اسناد | /v1/ledger/* ، /v1/documents/* |
| user/member | سنجش و آموزش | /v1/assessments/* ، /v1/learning/* |
| user/member | اقدام و کاربرگ | /v1/actions ، /v1/worksheets/* |
| user/member | پلن و پشتیبانی | /v1/billing/* ، /v1/support/* |
| user/member | مشاوره | /v1/reviews/* |
| user/member | بانک سؤالات منتشرشده | /v1/qa-bank |
| advisor/specialist | کارتابل، صوت و خواندن پیش‌نویس غنی‌سازی | /v1/specialist/* |
| admin | مدیریت | /v1/admin/* |
| hr_viewer | گزارش ناشناس | /v1/hr/report |

بانک سؤالات فقط خواندنِ محتوای منتشرشده است و برای هر کاربر احرازشده باز است؛ قفل `admin` صرفاً روی `/v1/admin/*` اعمال می‌شود.

## تعداد عملیات هر تگ

| تگ | تعداد |
|---|---:|
| admin | ۳۱ |
| learning | ۹ |
| ledger | ۹ |
| assessments | ۸ |
| documents | ۷ |
| specialist | ۷ |
| coach | ۶ |
| reviews | ۶ |
| billing | ۵ |
| profile | ۷ |
| support | ۴ |
| worksheets | ۴ |
| actions | ۳ |
| coach-access | ۱ |
| hr | ۱ |
| qa-bank | ۱ |
| مجموع | ۱۰۹ |

## حافظهٔ کیفی مالک (G1)

- `GET /v1/profile/memory` وضعیت حافظه، revision، اهداف و منشأ هر فیلد را بازمی‌گرداند.
- `PUT /v1/profile/memory` فقط فیلدهای ارسالی را ادغام می‌کند. اهداف با عنوان یکسان به‌روزرسانی می‌شوند و هدف جدید به فهرست افزوده می‌شود.
- `DELETE /v1/profile/memory/{field}` یک فیلد را پاک می‌کند. برای حذف هدف مستقل، از `goal-<id>` استفاده کنید.
- ترجیحات موجود `profile_enabled` و `documents_enabled` مستقل‌اند. پیش‌فرض G1 برای پرونده و حافظه فعال و برای سند خاموش است. انتخاب قبلی مالک حفظ می‌شود. `memory_updates` در پاسخ نوبت چت نام فیلدهای ذخیره‌شده را اعلام می‌کند.

## خطاها

پاسخ خطا با media type برابر `application/problem+json` و فیلدهای type، title، status، detail، code، trace_id و در صورت وجود retry_after برمی‌گردد. `detail` پیام معنادار همان خطا را نگه می‌دارد و در خطای اعتبارسنجی، فهرست `fields` نیز پر می‌شود. قطع دسترسی به JWKS/IdP با `503` و کد `TEMPORARY_UNAVAILABLE` پاسخ می‌گیرد، نه `401`.

| HTTP | code |
|---|---|
| 401 | UNAUTHORIZED |
| 403 | FORBIDDEN |
| 404 | NOT_FOUND |
| 409 | CONFLICT |
| 422 | VALIDATION_ERROR |
| 429 | QUOTA_EXCEEDED |
| 502 | UNUSABLE_RESPONSE |
| 503 | TEMPORARY_UNAVAILABLE |
| 504 | TIMEOUT |

## پرداخت و فایل

۱. به `POST /v1/billing/payments` یک request_key از نوع UUID و plan_code ارسال کنید و کاربر را به checkout_url دریافتی هدایت کنید.
۲. پس از بازگشت، با توکن معتبر و شناسه سفارش، authority و Status را به `POST /v1/billing/payments/{order_id}/callback` بفرستید. وضعیت نهایی را از سرور بخوانید.
۳. سند را با multipart/form-data شامل file و target_type اختیاری به `POST /v1/documents/upload` بفرستید و پس از پیش‌نمایش، پیش‌نویس را تأیید کنید.
۴. متخصص صوت را به `POST /v1/specialist/reviews/{review_id}/audio/{kind}` به صورت بایت خام با Content-Type متناظر mp3، m4a، ogg یا wav می‌فرستد و سپس audio-publish را فراخوانی می‌کند.

## تولید تایپ

```sh
python scripts/phase4/export_openapi.py
npx openapi-typescript docs/phase4/openapi.json -o src/api/schema.d.ts
```
