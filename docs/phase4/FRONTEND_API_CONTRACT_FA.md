# قرارداد اولیهٔ API مستقل فاز ۴

اپلیکیشن ASGI در `apps.api.standalone:app` و سند ماشین‌خوان در [openapi.json](openapi.json) قرار دارد. پوشش تایپ دقیق payloadهای موفق و ورودی‌ها هنوز نیازمند تکمیل است.

## اتصال

- دریافت access token از ارائه‌دهندهٔ OIDC و ارسال `Authorization: Bearer <JWT>` در هر درخواست.
- issuer، audience و JWKS باید با تنظیمات سرور مطابق باشند. نقش‌های realm یا claim مستقیم roles خوانده می‌شوند. مالک داخلی از نگاشت issuer و sub تعیین می‌شود و کنترل عضویت پایگاه داده نیز اعمال می‌شود.
- Origin کامل فرانت باید در تنظیمات CORS سرور ثبت شود. مسیر امضاشدهٔ BFF با `Authorization: BFF-Assertion <JWT>` همچنان در دسترس مسیر خصوصی موجود است.

| نقش | ماژول | مسیر |
|---|---|---|
| user/member | مربی و پرونده | /v1/coach/* ، /v1/profile/* |
| user/member | تراکنش و اسناد | /v1/ledger/* ، /v1/documents/* |
| user/member | سنجش و آموزش | /v1/assessments/* ، /v1/learning/* |
| user/member | اقدام و کاربرگ | /v1/actions ، /v1/worksheets/* |
| user/member | پلن و پشتیبانی | /v1/billing/* ، /v1/support/* |
| user/member | مشاوره | /v1/reviews/* |
| user/member | بانک سؤالات منتشرشده | /v1/qa-bank |
| advisor/specialist | کارتابل و صوت | /v1/specialist/* |
| admin | مدیریت | /v1/admin/* |
| hr_viewer | گزارش ناشناس | /v1/hr/report |

بانک سؤالات فقط خواندنِ محتوای منتشرشده است و برای هر کاربر احرازشده باز است؛ قفل `admin` صرفاً روی `/v1/admin/*` اعمال می‌شود.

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
npx openapi-typescript docs/phase4/openapi.json -o api-types.ts
```
