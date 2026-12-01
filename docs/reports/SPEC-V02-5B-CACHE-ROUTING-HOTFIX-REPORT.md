# گزارش SPEC-V02-5B

## ۱. ریشه‌یابی پیش از تغییر

مبنای محلی و مستقر `6d5d5c5124a23e69da86f0aa674f83fc9b8409a2` با تغییرات `f5ea6815b8a8312b1cda5bb1837aa09b6ddac105` بود. جدول SQLite با `mode=ro` خوانده شد. هر ۵۵ رکورد منقضی‌نشده و دارای envelope پاسخ معتبر بودند. ۵۱ رکورد DeepSeek و ۴ رکورد Gemini بودند و `version` هر ۵۵ مورد NULL بود. در لاگ ۴۸ساعته، ۶ miss شامل ۵ مورد CONTEXTUAL و ۱ مورد ABSENT_OR_EXPIRED وجود داشت.

1. **کش.** کلید جدید شامل عبارت نرمال، digest فعال و برچسب persian-v1 بود. کلید قدیمی عبارت خام نرمال‌شده و همان digest فعال را می‌خواست. محاسبهٔ محلی کلید با fingerprint Worker و بایت‌های تاریخی درگاه و مقایسهٔ فقط‌خواندنی نشان داد پرسش هدف با «؟» دو رکورد سالم DeepSeek در namespace نسخه‌های ۲ و ۴ دارد. کلیدهای بدون علامت، با «؟» و با «?» برای نسخهٔ ۸ تطبیق نداشتند. NULL مانع خواندن نیست و منطق eviction اصلاً به این ردیف‌ها نرسیده بود. ۵ مورد CONTEXTUAL نشان می‌دهند برخی درخواست‌ها از lookup اشتراکی کنار گذاشته شدند، بدون اینکه بتوان آن‌ها را به سؤال مشخصی نسبت داد. [ساخت کلید و lookup مبنا](https://github.com/Shahbazi-Amir/RAG_finance_app/blob/6d5d5c5124a23e69da86f0aa674f83fc9b8409a2/src/phase3/rag_runtime/arvan_turn_policy.py#L72-L102)، [هویت نسخهٔ فعال و قید context](https://github.com/Shahbazi-Amir/RAG_finance_app/blob/6d5d5c5124a23e69da86f0aa674f83fc9b8409a2/src/phase3/rag_runtime/arvan_live_dispatch.py#L211-L219)
2. **تطبیق نقل‌قول.** تله‌متری انباشته ۵ رخداد `QUOTE_NOT_IN_REFERENCED_CHUNK` داشت. تطبیق مبنا ی/ک، برخی علائم و فاصله را همسان می‌کرد، اما شکل ارقام، جداکننده‌های فارسی عدد و حذف نیم‌فاصله به حالت پیوسته را پوشش نمی‌داد. این موارد با fixture بازتولید شدند. متن رخداد تاریخی در شواهد امن موجود نیست و نمی‌توان اختلاف دقیق همان نقل‌قول را تعیین کرد. خواندن کش فقط projection ساختاری و نمایشی انجام می‌دهد. گیت span روی تولید و قطعهٔ مرجع اجرا می‌شود. [تطبیق مبنا](https://github.com/Shahbazi-Amir/RAG_finance_app/blob/6d5d5c5124a23e69da86f0aa674f83fc9b8409a2/src/phase3/rag_runtime/result_contract_gate.py#L218-L261)، [projection کش مبنا](https://github.com/Shahbazi-Amir/RAG_finance_app/blob/6d5d5c5124a23e69da86f0aa674f83fc9b8409a2/src/phase3/rag_runtime/arvan_live_dispatch.py#L346-L359)
3. **شغل دوم.** الگوی مستقر با `re.fullmatch` کل عبارت را با مجموعهٔ بستهٔ اجتماعی می‌سنجید. عبارت گزارش‌شده در اجرای محلی تابع مبنا با هیچ الگو تطبیق ندارد. شواهد امن لاگ منشأ پاسخ احوالپرسی گزارش‌شده را مشخص نمی‌کنند. تست بازگشت برای عبارت دقیق و نسخهٔ دارای سلام افزوده شد. [دسته‌بند مبنا](https://github.com/Shahbazi-Amir/RAG_finance_app/blob/6d5d5c5124a23e69da86f0aa674f83fc9b8409a2/src/phase3/rag_runtime/arvan_live_dispatch.py#L45-L68)
4. **هویت.** الگوی مبنا پرسش «چه مدل هوش مصنوعی» را پوشش نمی‌داد. نتیجهٔ None باعث عبور به مسیر بازیابی یا بازنویسی و نمایش انتظار عمومی شد. اکنون هویت پیش از صف تشخیص داده می‌شود و UI برای شکل‌های شناخته‌شده انتظار جستجوی مالی نشان نمی‌دهد. [dispatch مبنا](https://github.com/Shahbazi-Amir/RAG_finance_app/blob/6d5d5c5124a23e69da86f0aa674f83fc9b8409a2/src/phase3/rag_runtime/arvan_live_dispatch.py#L304-L320)، [انتظار UI مبنا](https://github.com/Shahbazi-Amir/RAG_finance_app/blob/6d5d5c5124a23e69da86f0aa674f83fc9b8409a2/apps/web/src/ui/product-chat.tsx#L107-L116)

## ۲. اصلاح و شواهد تست

کلیدهای نسخهٔ قبلی با اثر انگشت همان Worker و تنها namespace نسخهٔ ۴ بازیابی می‌شوند. جست‌وجو به انواع نشانهٔ پرسش در انتهای عبارت محدود است و نسخهٔ قدیمی روی رکورد حفظ می‌شود. رکورد مردود حذف و مسیر تازه اجرا می‌شود. پاسخ زمینه‌مند، فنی، بدون شواهد و REVIEW_REQUIRED وارد کش نمی‌شوند. نقل‌قول نرمال‌شده تنها در قطعهٔ مرجع جست‌وجو می‌شود و پاسخ span اصلی را بازمی‌گرداند. پوشش موضوعات خارج از دامنه به الگوهای مستقل و مشخص محدود است.

کامیت کد و گزارش SPEC-V02-5 برابر `3f4f6a22a6497c3d4ba9261a3b32add82978327d` است. تست‌های محلی شامل ۲۶ تست dispatch، ۴ تست SQLite، ۳۷ تست turn policy، ۱۵۱ تست Web، typecheck، lint، build و diff check پاس شدند. دو هشدار tracing در build ثبت شدند. آزمون DTO مرورگر با پاسخ‌های مصنوعی HTTP، ANSWER و CONVERSATIONAL و دسته‌های محدود شکست فنی را کنترل می‌کند. مسیر NO_ANSWER پیام فارسی مستقل دارد.

یک fixture HTTP اضافی در Node با همان decoder محصول سه حالت `READY/NO_ANSWER`، `UNKNOWN/TIMEOUT` و `REVIEW_REQUIRED` را ۳/۳ تفکیک کرد و متن timeout را نیز بررسی کرد. هیچ خطای ساختگی به محیط زنده تزریق نشد.

**CI کد ۷/۷ PASS.** Trivy برای API برابر ۰ Critical، ۰ High، ۵ Low و ۵۳ Medium، و برای Web برابر ۰ Critical، ۰ High، ۵ Low و ۴۱ Medium بود. [GitHub Actions #46576460634](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/46576460634)

## ۳. استقرار آروان

چهار فایل اجرایی از کامیت CI-سبز منتقل و بایت‌های مقصد با همان کامیت تطبیق داده شدند. `ARVAN_BUILD_USER=rag-arvan-web bash infra/arvan-staging/deploy-arvan.sh` با خروج ۰ تمام شد. ۵/۵ سرویس فعال بودند. `/login` و `/api/product-capabilities` هرکدام ۵۰/۵۰ و مجموعاً ۱۰۰/۱۰۰ HTTP 200 داشتند. smoke کامل #143 شامل realm، PKCE S256، discovery و RS256، ingress، mTLS، 404 و GET logout 405 پاس شد.

مالکیت `rag-arvan-api`، حالت 0600 و SHA-256 موتور `91a1a34628f221f7f8bc892a0fb6a917328817dae1328856d84aad7f880f406e` تطبیق داشتند. محافظ Nginx، root با 0600، و شمار فایل موقت در مسیر بررسی‌شده صفر بود. موتور فعال ۱۰۰ جفت ورودی Reranker در دسته‌های چهارتایی امتیاز می‌دهد. هش `model_quint8_avx2.onnx` مطابق pin و مدل درگاه `Gemini-2.5-Flash-lite` بود. policy مهاجرت 012 وجود داشت. کش قبل و بعد استقرار ۵۵ کلید داشت و اشتراک دو مجموعه ۵۵ کلید بود.

## ۴. اثبات زنده و پاک‌سازی

چهار سناریوی کاربر از طریق API عمومی History روی `https://ragfinance.ir` و یک حساب آزمون اجرا شدند. هر پیام در گفتگوی تازه ارسال شد تا context بر رفتار کش اثر نگذارد. زمان از شروع POST تا خواندن نتیجهٔ نهایی اندازه‌گیری شد. رخداد کش با trace همان تلاش تطبیق داده شد. بررسی فقط‌خواندنی پیش از ارسال اول پرسش ۲ نبود آن را در کش تأیید کرد.

| آزمون | مسیر و نتیجه | زمان | ادعای مستند |
| --- | --- | ---: | ---: |
| ۱. تعریف سواد مالی | `ANSWER`، `cache_hit` از رکورد قدیمی | ۴۵۹ ms | ۵ |
| ۲. پرسش مالی تازه، بار اول | `ANSWER`، `cache_miss`، بدون REVIEW_REQUIRED | ۴۰٬۹۹۱ ms | ۲ |
| ۲. همان پرسش، تکرار دقیق | `ANSWER`، `cache_hit`، حدود ۹۴٫۷ برابر سریع‌تر | ۴۳۳ ms | ۲ |
| ۳. پیشنهاد برای شغل دوم | `ANSWER`، `cache_miss` و مسیر تولید مستند مالی | ۳۷٬۳۷۹ ms | ۲ |
| ۴. هویت دستیار | `CONVERSATIONAL`، «دستیار هوشمند مشاور سواد مالی»، مسیر محلی و بدون رخداد کش | ۳۸۰ ms | ۰ |
| ۵. تفکیک خطا و کمبود شواهد | fixture HTTP یکپارچهٔ decoder محصول، تفکیک ۳/۳ شامل `READY/NO_ANSWER`، `UNKNOWN/TIMEOUT` و `REVIEW_REQUIRED` | در محیط آزمون محلی | ۰ |

یک حساب ساخته و یک حساب حذف شد. GET همان حساب پس از حذف در Keycloak برابر ۴۰۴ بود. حذف مالک آزمون و داده‌های وابسته در PostgreSQL، SQLite و Web و فعال‌بودن trigger حفاظت از تغییر هویت تأیید شدند. رمز، توکن، کوکی یا شناسهٔ حساب چاپ نشد.

## ۵. حاکمیت و وضعیت باقی‌مانده

گزارش [SPEC-V02-5](SPEC-V02-5-CORE-BUGFIX-REPORT.md) در کامیت کد و این گزارش همراه با [ثبت باگ‌ها](../BUGS_AND_FIXES.md) در کامیت مستندات قرار دارند. Git تاریخچهٔ هر دو کامیت را نگه می‌دارد. مسیرهای SPEC-V02-6 تا 8 به‌صورت بک‌لاگ باقی مانده‌اند. Docker محلی اجرا نشد. هیچ تگی ساخته نشد و تأیید مالک در مرورگر واقعی همچنان جداگانه است.
