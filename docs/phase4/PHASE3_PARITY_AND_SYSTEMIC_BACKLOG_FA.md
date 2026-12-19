# ممیزی تطابق فاز ۳ و بک‌لاگ سیستمی فاز ۴

تاریخ ممیزی ۱۸ دسامبر ۲۰۲۶ · مبنای کد phase4/main@7b8d8ee · مرجع Git فاز ۳ phase3/completion@a89ccd3. دامنهٔ این ممیزی مخزن و آزمون‌های محلی است. سرور زنده و سرویس‌های عملیاتی خارج از دامنه‌اند.

## بخش اول ـ تطابق قابلیت‌ها، باگ‌ها و شواهد رگرسیون

### ۱. منابع و روش ممیزی

- [دفتر BUGS_AND_FIXES](../BUGS_AND_FIXES.md) شامل ۵۱ شناسهٔ یکتا BUG-01 تا BUG-51 و وضعیت‌های تاریخی متغیر در SPEC-V02-3 تا 9 است. [دفتر بستن فاز ۳](../PHASE3_CLOSURE_AND_BUG_LEDGER.md) هفت حوزهٔ اصلاح‌شده، سه نقص محتوایی/روتر باز، بازخورد علمی و تعویق‌های فاز ۴ را ثبت کرده است.
- [اسنپ‌شات موتور](../PHASE3_ENGINE_SNAPSHOT.md) مرجع تاریخی نسخهٔ تولید، INT8، ۳٬۴۸۸ قطعه، کش و بکاپ است. [راهنمای سریع سرور](../LIVE_SERVER_CHEATSHEET_FA.md) و [گزارش پیشرفت](PROGRESS_REPORT_FA.md) پچ‌های بعد از فریز دسامبر، از جمله BUG-21، NO_ANSWER و قطع اینترنت را ثبت می‌کنند.
- ۲۱۷ مرجع Git محلی موجود (شاخه، تگ و remote-tracking) بررسی شد. گزارش‌های SPEC-V02-01 تا 9، SPEC-P3-00 و گزارش‌های امنیتی و عملیاتی از مسیرهای اصلی‌شان در تاریخچهٔ Git قابل مراجعه‌اند. برای نمونه: git show phase3/completion:docs/reports/SPEC-V02-6E-UX-FASTGATE-ACCOUNTMENU-REPORT.md. فهرست دقیق منابع در بند ۵ آمده است.
- جست‌وجوی سراسری تاریخچهٔ نام فایل با الگوهای BUG، Taskulu و CHANGELOG در مسیرهای مجاز، دفتر باگ و دفتر closure و گزارش‌های تشخیص V02 را پیدا کرد. فایل مستقل دیگری با نام BUG_LIST یا CHANGELOG پیدا نشد. شناسه‌های Issue در دفتر اصلی، از جمله #148 (BUG-21)، #149 (BUG-04)، #150 (BUG-05) و #83 (بازبینی تاریخی اسکن ایمیج در گزارش V02-9)، به‌عنوان سوابق همان گیت‌ها ثبت شده‌اند.
- شاخهٔ wip/spec-v02-7-smtp-reset@e282dc2 شامل گزارش مستقل SMTP، نمونهٔ انتقال ایمیل و تست آن است. commit 0179faf دفتر BUG را با بک‌لاگ Taskulu تکمیل کرده است. دسترسی مستقیم به Taskulu وجود نداشت. ۳۶ مورد و موارد باز ارسالی مالک عیناً مبنای این ممیزی‌اند.
- نقاط تاریخی مهم: 2604a44 حافظه و کش؛ 3f4f6a22 کش و روتر؛ 80eddac نشست؛ c6421e8 حذف نرم؛ 60baab2 توقف؛ 7e9396a مدیریت چت؛ 12c22c2 پوشه؛ aa33a9b روتر/Retry؛ 209d505 ناوبری؛ a55b58f هم‌زمانی؛ b4e4b62 تاریخچهٔ بزرگ؛ 4bfe760 خطا؛ c816c6c پرامپت v21؛ e0dd702 انتظار؛ 9c23269 فلگ‌های UI. منابع مقصد: [کارنامهٔ برش‌ها](SLICE_LEDGER_01_TO_13.md)، [تحویل](PHASE4_CLOSURE_AND_HANDOFF_REPORT.md)، [قواعد UI](UI_INVARIANTS.md).
- اجرای تازه در همین ممیزی: ۱۸۴/۱۸۴ تست Node وب و ۲۰۱ تست Python منتخب به‌همراه ۱۱۶ subtest پاس شدند؛ سه تست Python skip شدند (دو مورد نبود asset پین‌شدهٔ upstream و یک مورد نبود qdrant-client). مجموعهٔ Python شامل test_orchestrator_matrix، test_arvan_turn_policy، test_arvan_live_dispatch، test_live_cancel، test_response_cache_migration، test_staging_result_gate، test_keycloak_device_revocation، test_conversation_soft_delete، test_revoke_peer_boundary، test_claim_citation_graph و test_nb23_snapshot_reuse بود. وابستگی jsonschema قفل‌شده بعد از خطای collection در /tmp آماده شد. آزمون تازهٔ مرورگر، PostgreSQL واقعی، Keycloak یا مدل واقعی اجرا نشد. شواهد Chrome قبلی در گزارش پیشرفت ۱۷ دسامبر و گزارش‌های تاریخی به‌عنوان شاهد همان تاریخ استفاده شده‌اند.
- گزارش پیشرفت موجود تصریح کرده که آزمون تاریخچهٔ مخصوص فاز۳ با فلگ‌های خاموش/روشن روی بیلد فاز۳ گذشته، ولی روی فاز۴ پیش از رسیدن به فلگ‌ها در انتظار بازماندن کشوی موبایل متوقف شده است. این شاهد، نیاز به سازگارسازی fixture مسیر تولید فاز۴ را تقویت می‌کند. ماتریس اختصاصی preview فاز۴ جداگانه گذشته است.

معیار وضعیت‌ها:

- **حفظ‌شده با تست** یعنی رفتار موردنظر در مسیر ذکرشده پیاده شده و تست مستقیمِ قابل‌شناسایی دارد. این وضعیت به‌تنهایی شاهد اجرای تازهٔ همهٔ تست‌ها یا پذیرش تولید نیست.
- **حفظ‌شده بدون تست رگرسیون** یعنی شواهد کد موجود است ولی آزمون مستقیمِ معتبر برای همان رفتار در مسیر فعلی کامل نیست.
- **نیاز به انتقال یا بازنگری در فاز ۴** یعنی بخشی از رفتار، مسیر جدید، گیت کیفیت یا شاهد عملیاتی باز است.
- **منسوخ‌شده با معماری جدید** یعنی وظیفهٔ قدیمی صریحاً با قابلیت جدید جایگزین شده است.

سه مسیر متفاوت در کد مقصد بررسی شدند.

| مسیر | پیاده‌سازی فعلی | اثر بر پذیرش |
| --- | --- | --- |
| چت دانش/تاریخچهٔ امضاشده | apps/web/src/ui/product-chat.tsx و src/phase3/rag_runtime/arvan_live_dispatch.py؛ در from_environment ارکستراتور فاز ۴ تزریق می‌شود. enqueue/_orchestrate از آن استفاده می‌کند. | بسیاری از رفتارهای پایدار فاز ۳ از جمله polling، توقف، ذخیرهٔ SQLite، حافظه و کش در این مسیر حفظ شده‌اند. |
| ابزارهای ساختاریافتهٔ مربی برش ۱۶ | product-chat.tsx::submit/submitCoach، cleo.tsx::requestCoachTurn، apps/api/routers/cleo.py و src/phase4/orchestrator/cleo.py::coach_turn | ارسال معمول کوتاه در نشست واجدشرایط ابتدا وارد POST مربی می‌شود؛ خروجی null به ارسال دانش برمی‌گردد. خروجی غیرnull در coachTurns مرورگر است. رویداد مالی در coach_l1.financial_events ماندگار است، ولی قرارداد مربی ID گفت‌وگو و مسیر History/poll/Stop مشترک ندارد. coachPending/coachBusy و coachRetry در سطح همهٔ چت‌ها مشترک‌اند؛ متن و ترتیب پاسخ ساختاریافته پس از رفرش، توقف و استقلال ارسال بین چت‌ها نیاز به بازنگری دارند. |
| پیش‌نمایش بومی | apps/web/app/phase4-preview/preview.tsx و API پیش‌نمایش محلی | تست Chrome این مسیر، پذیرش مستقل History/Keycloak/Worker تولیدی را اثبات نمی‌کند. |

تطابق Git نشان داد src/phase3/auth/، infra/arvan-staging/، infra/nb23-v4/worker.py و worker_startup_state.py نسبت به شاخهٔ فاز ۳ تغییر ندارند. dispatcher و UI و API محصول در برش‌های پیشین تغییر داشته‌اند. پچ گستردهٔ ۱۷ دسامبر روتر فاز ۳ در اسناد استقرار ثبت شده، ولی همان تغییر گیت/پرامپت عیناً در ارکستراتور جدید دیده نمی‌شود؛ ماتریس معنایی مقصد باید رفتار را بازتولید کند.

### ۲. تطابق ۳۶ مورد Taskulu و Git

شماره‌ها مطابق فهرست ارسالی مالک هستند. P اشاره به بستهٔ سیستمی بخش دوم این سند دارد. نام فایل‌های آزمون در ستون شاهد به فایل‌های موجود tests/phase3/api، tests/phase3/ui، tests/phase3/integration/ui یا tests/phase4 اشاره می‌کند.

| # | مورد حل‌شدهٔ فاز ۳ / مرجع | وضعیت در فاز ۴ | شاهد کد و آزمون؛ اقدام لازم |
| --- | --- | --- | --- |
| 1 | پاسخ ندادن بعضی سؤال‌های کش‌شده؛ BUG-08/16/18/38 | حفظ‌شده با تست | ResponseCache.lookup و dispatcher::_complete_from_cache؛ test_arvan_turn_policy.py::test_cache_hit_persists_new_turn_without_retrieval_or_provider و test_unusable_cached_result_falls_back_to_fresh_validated_retrieval؛ test_orchestrator_matrix.py::test_public_cache_hit_finishes_before_router_and_worker. سیاست ورژن و چت باز در BUG-18/34 جداست (P3). |
| 2 | نشست؛ BUG-06/14/25/35/42 | حفظ‌شده با تست | auth فاز ۳، فنس مالک، alias، timeout و revoke؛ tests/phase3/database/test_auth_session.py، auth_bootstrap_010.test.mjs، owner-fence.test.mjs و test_keycloak_device_revocation.py. TTL مقصد باز (P2/P7). |
| 3 | بسته‌شدن خودکار نمایش گفت‌وگوها؛ BUG-26 | نیاز به انتقال یا بازنگری در فاز ۴ | فلش و conversationListOpen/mobileOpen موجودند، اما conversationRow با openCoachTab('chat') به switchCoachTab می‌رسد و setMobileOpen(false) حتی قبل از شرط tab===currentCoachTab اجرا می‌شود. در نتیجه انتخاب چت در موبایل کشو را خودکار می‌بندد. fixture قدیمی انتظار بازماندن دارد و گزارش پیشرفت شکست واقعی را ثبت کرده است. قرارداد ناوبری پوسته و اصل کنترل دستی باید تلفیق شوند (P4). |
| 4 | ورود و خروج حساب تست یک؛ BUG-07/09/24 | نیاز به انتقال یا بازنگری در فاز ۴ | login/logout و آزمون alias/کوکی حفظ شده؛ آزمون حساب مشخص در مقصد تازهٔ فاز ۴ شاهد ندارد. آزمون دو هویت مجاز/نشست منقضی در محیط ایزوله (P2). |
| 5 | نگهداری پاسخ برای بررسی، به‌ویژه کش؛ BUG-16/32/38 | حفظ‌شده با تست | LiveAnswerStore و AttemptTelemetry و ResponseCache؛ test_completed_answer_reopens_by_owner_and_original_message و test_attempt_telemetry_survives_reopen_without_payload. چرخه PostgreSQL/SQLite در P4. |
| 6 | کوانتایز INT8 برای ONNX Reranker؛ BUG-11/13 | حفظ‌شده بدون تست رگرسیون | Worker/overlay فریز و portable حفظ شده؛ اسنپ‌شات و گزارش 4B INT8 را تأیید تاریخی کرده‌اند. test_nb23_snapshot_reuse.py parity fixture است؛ تست مستقل مدل واقعی INT8/ranking/سرعت در مقصد (P7). |
| 7 | برگشت فوکوس پس از هر پرسش؛ BUG-36 | نیاز به انتقال یا بازنگری در فاز ۴ | restoreComposer در submitQuestion وجود دارد؛ submitCoach بازگشت فوکوس مشترک ندارد. Chrome preview و سنجش composer پوشش جزئی دارند. تست هر دو مسیر بعد از پایان و خطا (P4). |
| 8 | حذف کادر قرمز سؤال؛ BUG-27 | حفظ‌شده بدون تست رگرسیون | CSS سراسری و shell مشترک؛ Chrome فاز ۴ نبود outline/shadow اضافی را در preview-question می‌سنجد. اعتبار رنگ/فوکوس پس از ارسال و خطا در History واقعی پوشش مستقیم تازه ندارد (P4). |
| 9 | سرعت CPU فاقد AVX2 و کوانتایز؛ BUG-11/13/31 | نیاز به انتقال یا بازنگری در فاز ۴ | release/preflight.py::check_avx2 و test_slice8_release_pack.py::test_preflight_hardware_config_and_secrets قابلیت را الزام/آزمون می‌کنند؛ تغییر میزبان و benchmark ONNX باز (P7). |
| 10 | حافظهٔ چت‌ها؛ BUG-33 | نیاز به انتقال یا بازنگری در فاز ۴ | rewrite_follow_up و history مالک‌محور؛ test_isolated_turns_and_follow_up_rewrite و ماتریس turns. پاسخ‌های ساختاریافتهٔ مربی به History/turns دانش متصل نیستند. تست بازگشایی، ادامه ارجاع و سقف حافظه (P1/P4). |
| 11 | ورود/خروج و صفحات اضافی؛ BUG-07/09/15/23 | حفظ‌شده با تست | login، callback، logout POST و redirect؛ keycloak-logout-cookies.test.mjs، auth_bootstrap_010.test.mjs و sidebar_logout_browser.mjs. چرخهٔ واقعی OIDC مقصد لازم (P2). |
| 12 | Remember Me صفحه ورود؛ BUG-24 | حفظ‌شده بدون تست رگرسیون | infra/arvan-staging/templates/realm-sync.sh تنظیم ۳۰/۹۰ روز و Remember Me و theme فارسی؛ شاهد تاریخی Chrome/Firefox؛ آزمون مستقیم رفتار ذخیرهٔ ورود با realm فاز ۴ و خروج/revoke لازم. |
| 13 | حذف گفتگو با نگهداری داده؛ BUG-28/43 | حفظ‌شده با تست | softDeleteConversation، signed mutation و migration 015؛ test_conversation_soft_delete.py، product-chat-client.test.mjs؛ Chrome preview داده را پس از حذف بررسی می‌کند. پیوند مالک‌محور رویداد مربی به گفت‌وگو در P4. |
| 14 | آیکون قرمز هنگام ورود؛ BUG-24 | حفظ‌شده با تست | themes/moshaver-mali/login/resources/css/field-errors-v2.css؛ اصلاح محل نشانگر خطای معتبر و کادر. sidebar_logout_browser.mjs CSS theme را assert می‌کند. گیت تصویری Keycloak واقعی هر دو مرورگر باز (P2). |
| 15 | باز/بسته‌کردن گفت‌وگو با فلش؛ BUG-26 | حفظ‌شده با تست | ProductChat و shell-icons.tsx::useShellRail؛ phase4-shell.test.mjs و Chrome preview ناوبری/rail را دارند. پوستهٔ برش ۱۵ جایگزین قدیمی شده و اصل کنترل دستی باقی است (P4). |
| 16 | عوض‌کردن نام چت؛ BUG-43 | حفظ‌شده با تست | changeSidebar/renameDialog در ProductChat و preview؛ signed mutation؛ phase4-preview-browser.mjs rename و بازخوانی عنوان را می‌سنجد. |
| 17 | توقف هنگام پاسخ‌دهی؛ BUG-39 | نیاز به انتقال یا بازنگری در فاز ۴ | stopAttempt و cancelMessage، test_live_cancel.py و test_stop_releases_only_the_cancelled_chat_slot؛ POST مربی AbortController کاربر و Stop ندارد. لغو همان turn و عدم چاپ نتیجهٔ دیررس (P4). |
| 18 | شلوغی سامانه و پیام تلاش بعد از چند دقیقه؛ BUG-01/46 | حفظ‌شده با تست | failureLabel و history-client.test.mjs::ENGINE_BUSY keeps the transport hint and gives a minute-scale message، بودجهٔ صف در test_arvan_live_dispatch.py. مسیر مربی و بار مقصد در P4/P7 بازند. |
| 19 | نمایش گفت‌وگوهای بیشتر؛ BUG-41/49 | حفظ‌شده با تست | conversations(20,...) و mergeUnique؛ history-client.test.mjs limit/cursor و history-proxy.test.mjs::private history streams multiple oversized pages. اسکرول و endpoint واقعی بخشی از گیت UI. |
| 20 | آرشیو و بازگرداندن؛ BUG-43/48 | حفظ‌شده با تست | loadArchive/changeSidebar و منوی تنظیمات؛ phase4-preview-browser.mjs آرشیو و بازگرداندن را بررسی می‌کند. |
| 21 | احوال‌پرسی، مدل، خارج از حوزه؛ BUG-20/21/22/45 | نیاز به انتقال یا بازنگری در فاز ۴ | action/intent جدید و test_routing_matrix با پاسخ مدل mock شده‌اند. عبارت‌های واقعی، هویت با کلید مالی و نمونه‌های مالی/غیرمالی پچ ۱۷ دسامبر به آزمون خود ارکستراتور مقصد نیاز دارند (P1). |
| 22 | قاطی‌نشدن سؤال موتور با احوال‌پرسی؛ BUG-21 | نیاز به انتقال یا بازنگری در فاز ۴ | ArvanScopeRoutingTests مسیر قدیمی را با orchestrator=None می‌آزماید. ماتریس مقصد نمونه‌های چندبخشی/اشتراک لفظی را کامل ندارد. گزینش معنایی و عدم فراخوانی Worker هنگام DIRECT_REPLY (P1). |
| 23 | پوشه‌سازی؛ BUG-47 | حفظ‌شده با تست | folders/updateFolder/loadFolder/changeSidebar/createConversationInFolder و FolderMenu؛ history-client.test.mjs ایجاد مستقیم با CSRF؛ Chrome preview ایجاد/بازنام‌گذاری/حذف پوشه و حفظ چت را پوشش می‌دهد. |
| 24 | تلاش مجدد؛ BUG-50/44 | نیاز به انتقال یا بازنگری در فاز ۴ | Retry به همان messageId و checkpoint در submitQuestion؛ history_accessibility_browser.mjs سناریو دارد ولی انتظار قدیمی اعلان قطع را هم دارد. submitCoach فقط کلید retry خصوصی دارد و UI retry واحد ندارد (P4). |
| 25 | پین چت؛ BUG-43 | حفظ‌شده با تست | changeSidebar(action:'pin')، cursor و DTO signed؛ tests/phase3/integration/api/test_product_session_011.py::test_API011_05_sidebar_metadata_mutations_and_filtered_keyset جهت، owner و cursor را صریحاً می‌سنجد. fixture مرورگر پین را بعد از assertion قدیمی پوشه دارد؛ گیت UI مقصد P4. |
| 26 | نمایش نام کاربر؛ BUG-51 | حفظ‌شده با تست | app/history/page.tsx استخراج claim معتبر name سپس preferred_username، ProductChat::displayName؛ sidebar_logout_browser.mjs هر دو نام و حذف پس از logout را بررسی می‌کند. |
| 27 | منوی پوشه و سه‌نقطه؛ BUG-47 | حفظ‌شده با تست | chat-controls.tsx::FolderMenu و منوی conversation/context؛ phase4-shell.test.mjs اشتراک component و Chrome preview تغییر نام/حذف/انتقال. assertion قدیمی sidebar_logout_browser.mjs درباره دقیقاً دو آیتم پوشه با «گفت‌وگوی جدید» نیاز به همگام‌سازی دارد (P4). |
| 28 | صفحهٔ داخلی پشتیبانی؛ BUG-48/51 | حفظ‌شده با تست | SupportContent و modal داخل ProductChat، sidebar_logout_browser.mjs بازکردن پشتیبانی و برگشت فوکوس. ثبت تیکت/ارسال فایل و کانال واقعی باز (P6). |
| 29 | کلیک خارج برای خروج از باکس‌ها | حفظ‌شده با تست | ModalShell/FolderMenu و handler بیرون account و QuoteDisclosure؛ sidebar_logout_browser.mjs سناریوی بیرون/Escape؛ همگامی همهٔ مودال‌های جدید و بازگرداندن فوکوس طبق قواعد UI (P4). |
| 30 | روتر هوشمند قبل از موتور؛ BUG-21/45 | حفظ‌شده با تست | Orchestrator در from_environment و _orchestrate؛ test_fast_path_after_cache_miss_is_durable_without_worker_or_cache_write و fail-safe. سیاست کیفیت روتر و ارتباط chunk در P1/P3 باقی است. |
| 31 | تایمر پاسخ‌گویی و ارتقا به چهارمرحله | منسوخ‌شده با معماری جدید | شمارش صعودی انتظار با ResponseWaiting و response-display.ts جایگزین شد؛ مدت نهایی اختیاری و مستقل. چهار تست response-display.test.mjs آستانه و تنظیم را می‌سنجند. انتظار مربی باید یکپارچه شود (P4). |
| 32 | حفظ محل رهاشدن چت هنگام جابه‌جایی | حفظ‌شده با تست | scrollPositions/sessionStorage شناسهٔ چت و scroll/count در ProductChat، history_accessibility_browser.mjs سناریوی اسکرول؛ Chrome preview جابه‌جایی و رفرش تاریخچه را دارد. پوشش اسکرول پاسخ ساختاریافته و fixture جدید P4. |
| 33 | ارسال سؤال در چت جدید هنگام پاسخ‌گویی قبلی؛ BUG-01/39 | نیاز به انتقال یا بازنگری در فاز ۴ | History busy/attempts وابسته به selected و reservation؛ test_stop_releases_only_the_cancelled_chat_slot و concurrent send در Chrome preview. coachBusy/coachPending سراسری قفل می‌کند؛ کلید ارسال و cancel برای هر turn/thread (P4). |
| 34 | جملات ناقص/تک‌کلمه‌ای مانند «یک» | نیاز به انتقال یا بازنگری در فاز ۴ | Orchestrator.route فقط تهی/یک نویسه/فاقد حرف‌عدد را پیش‌گیت می‌کند؛ «یک» چند نویسه است. ماتریس «۱/؟/👍/چرا» را دارد، ولی «یک/چه بکنم» و خطای مدل روی این‌ها را مستقیم ندارد. fallback ممکن است RAG شود (P1). |
| 35 | عدم هم‌زمانی تلاش مجدد با سؤال جدید | نیاز به انتقال یا بازنگری در فاز ۴ | lastUser/hasNewerTurn/busy در History Retry قدیمی را محدود می‌کنند. پاسخ مربی فقط در coachTurns افزوده می‌شود، محاسبهٔ جدیدترین History آن را در نظر نمی‌گیرد. آزمون هر دو نوع پیام و زمان شکست (P4). |
| 36 | حالت انتظار به‌جای تایمر | نیاز به انتقال یا بازنگری در فاز ۴ | ResponseWaiting/trackResponseWaiting در History با تست زمان‌مجازی ۰،۶،۱۶،۳۰ ثانیه حفظ‌اند. POST مربی تا fallback/نتیجه نشانگر History مشترک ندارد. آغاز انتظار از کلیک، cleanup و recovery مشترک (P4). |

### ۳. دفتر کامل ۵۱ باگ شماره‌دار Phase 3

منبع شناسه و سابقه docs/BUGS_AND_FIXES.md است. وضعیت فقط ارزیابی نسخهٔ کنونی است. اعداد T به ردیف‌های جدول ۳۶ مورد اشاره دارند.

| شناسه | شرح تطبیق | وضعیت در فاز ۴ | شاهد یا معیار باقی‌مانده |
| --- | --- | --- | --- |
| BUG-01 | صف هم‌زمان، مهلت و ENGINE_BUSY | حفظ‌شده با تست | test_four_owners_receive_results_through_one_retrieval_worker، test_expired_retrieval_queue_does_not_dispatch_and_releases_owner؛ T18/33، بار واقعی P7. |
| BUG-02 | پوشش همهٔ اجزای سؤال چندبخشی | نیاز به انتقال یا بازنگری در فاز ۴ | arvan_gateway.py و test_multipart_guidance_preserves_parts_and_rejects_invented_evidence دستور پرامپت را دارند؛ شاهد ۱۷ دسامبر خطای body در سؤال دوبخشی؛ decomposition با ادغام مستند P3. |
| BUG-03 | مثبت بودن reasoning_tokens برای پاسخ سالم | حفظ‌شده با تست | provider_generation.py و test_reasoning_usage_is_logged_only_for_clean_grounded_answers. |
| BUG-04 | reasoning جدا از متن پاسخ و رد نشت داخلی | حفظ‌شده با تست | result_contract_gate.py و test_separate_reasoning_is_discarded_without_altering_grounded_output، test_inline_reasoning_is_rejected_in_message_text_and_quote. |
| BUG-05 | NO_ANSWER، follow-up بدون سابقه و خطای مدل | نیاز به انتقال یا بازنگری در فاز ۴ | test_generation_outcomes_remain_distinct_in_poll_and_saved_projections و decoder مرورگر؛ fallback روتر و پاسخ مربی باید قرارداد مشترک را رعایت کنند (P1/P3/P5). |
| BUG-06 | خروج خودکار ۲–۵ دقیقه‌ای | حفظ‌شده با تست | T2؛ test_auth_session.py::test_BND05_idle_absolute_clock_boundaries و session_lifetime؛ TTL واقعی مقصد P2. |
| BUG-07 | loop خروج با cookie قدیمی | حفظ‌شده با تست | T11؛ stale session در keycloak-logout-cookies.test.mjs. |
| BUG-08 | رد cache و producer evidence/format | حفظ‌شده با تست | T1؛ cache fallback و bounded retry test. مشاهدهٔ مجدد خطای presentation/کفایت منبع در ۱۷ دسامبر جدا در P3 باز است؛ گیت 4/4 واقعی فاز ۴ لازم. |
| BUG-09 | landing/history و خروج/نشست | حفظ‌شده با تست | T4/11؛ signed owner fence و تست alias و stale redirect. |
| BUG-10 | History 200 با نتایج شکست، باعث پنهان‌شدن چت | حفظ‌شده با تست | history-client.test.mjs::history HTTP 200 keeps user messages with persisted terminal failure states و chat-connection-browser. |
| BUG-11 | latency CPU و عمق rerank | نیاز به انتقال یا بازنگری در فاز ۴ | T6/9؛ ۳۵/۵۰ کاندیدا evidence loss تاریخی، depth100 حفظ؛ benchmark P7. |
| BUG-12 | telemetry علت retry | حفظ‌شده با تست | test_contract_retry_logs_canonical_issue_codes و test_contract_review_telemetry_stores_only_allowlisted_reason؛ امتیاز retrieval مطلب جدا P3 است. |
| BUG-13 | FP32 کاهش parity استناد | نیاز به انتقال یا بازنگری در فاز ۴ | T6/9، شاهد تاریخی ۱۲/۱۳ مقابل INT8=۱۳/۱۳. تغییر مدل یا میزبان نیازمند پذیرش P7. |
| BUG-14 | TTL، eviction و unauthorized تفکیکی | حفظ‌شده با تست | T2؛ tests/phase3/database/test_auth_session.py و owner-fence. |
| BUG-15 | logout در IdP و حفظ نشست دیگر | حفظ‌شده با تست | T11؛ keycloak-logout-cookies.test.mjs، test_BND07_revoke_one_only. |
| BUG-16 | مهاجرت SQLite و ابطال cache نامعتبر | حفظ‌شده با تست | test_legacy_rows_survive_and_version_is_lazily_attributed و test_rejected_read_is_evicted_and_a_later_read_misses. |
| BUG-17 | نبودن شاهد در برابر شکست فنی | حفظ‌شده با تست | history-client.test.mjs::polling and history distinguish abstention, clarification and generation failures. متن مستقل در P5.1 با آزمون وب تطبیق یافت. |
| BUG-18 | کش نسخه‌های قبلی و علامت سؤال | نیاز به انتقال یا بازنگری در فاز ۴ | test_response_cache_migration.py سازگاری اختیاری را می‌سنجد؛ dispatcher فقط ورژن جاری را به سازنده می‌دهد و تست v21 عدم خواندن v20 را الزام می‌کند. نرمال‌سازی فاصله حفظ شده؛ policy reuse نسخهٔ تاییدشده باید explicit باشد (P3). |
| BUG-19 | نقل قول با تفاوت نوشتاری فارسی | حفظ‌شده با تست | test_returns_verbatim_selected_chunk_span_after_typographic_match و test_rejects_fabrication_and_preserves_chunk_boundary. |
| BUG-20 | سؤال هویتی مستقل | نیاز به انتقال یا بازنگری در فاز ۴ | T21؛ تست قدیمی identity و نمونهٔ mock جدید، شاهد مستقیم «چه کاری بلدی/مشاور مالی هستی» در روتر واقعی لازم. |
| BUG-21 | درآمد/شغل و اشتراک لفظی، سوءطبقه‌بندی | نیاز به انتقال یا بازنگری در فاز ۴ | T22؛ اصلاح زندهٔ ۱۷ دسامبر به روش معنایی در ارکستراتور جدید، با ماتریس مالی/غیرمالی/چندبخشی P1. |
| BUG-22 | ارسال سؤال نامرتبط به retrieval | نیاز به انتقال یا بازنگری در فاز ۴ | T21؛ forced pivot بعد از شباهت لفظی نیز گیت relevance P3 می‌خواهد. |
| BUG-23 | صفحهٔ خروج واسط و عنوان ورود | حفظ‌شده با تست | T11؛ logout POST/redirect و theme؛ fixture sidebar_logout. |
| BUG-24 | Remember Me، autocomplete و نشانگر خطا | حفظ‌شده بدون تست رگرسیون | T12/14؛ شاهد تاریخی 6A و CSS test حفظ شده؛ چرخهٔ کامل Remember Me و مرورگر واقعی مقصد لازم. |
| BUG-25 | فهرست دستگاه‌ها، IP و revoke انتخابی | حفظ‌شده با تست | active-sessions.tsx و test_keycloak_device_revocation.py، active_session_management_013.sql؛ آزمون IdP مقصد P2. |
| BUG-26 | toggle دستی sidebar | نیاز به انتقال یا بازنگری در فاز ۴ | T3/15؛ فلش دستی موجود است، انتخاب گفت‌وگو از مسیر switchCoachTab کشوی موبایل را به‌صورت خودکار می‌بندد. fixture فاز۳ این رفتار را رد می‌کند؛ حل در قرارداد ناوبری P4. |
| BUG-27 | کادر قرمز composer | حفظ‌شده بدون تست رگرسیون | T8؛ رنگ و focus واقعی History در ماتریس P4. |
| BUG-28 | حذف نرم گفتگو | حفظ‌شده با تست | T13؛ signed soft delete/مالک. |
| BUG-29 | فراموشی رمز ایمیل SMTP | نیاز به انتقال یا بازنگری در فاز ۴ | WIP e282dc2 روی شاخهٔ جدا؛ realm و email delivery عملیاتی فعلاً باز، Keycloak مرجع recovery token (P2). |
| BUG-30 | لحن ساده و دوستانه با سند | نیاز به انتقال یا بازنگری در فاز ۴ | prompt v21 و test_prompt_v21_keeps_reviewed_structure_and_source_fidelity؛ تأیید کیفی دکتر و آموزش شخصی در P6. |
| BUG-31 | نبود AVX2 | نیاز به انتقال یا بازنگری در فاز ۴ | T9؛ release preflight فعال، سرور مقصد و benchmark باز. |
| BUG-32 | کنترل REVIEW_REQUIRED و retry محدود | حفظ‌شده با تست | test_retry_for_bad_quote_revalidates_and_never_projects_initial_answer، test_repeated_truncated_answer_boundary_and_statuses_do_not_leak. |
| BUG-33 | حافظه تا ده پاسخ مستند و بازنویسی وابسته | نیاز به انتقال یا بازنگری در فاز ۴ | T10؛ مسیر قدیمی context loader موجود؛ اثر پاسخ‌های مربی در تاریخچه، rewrite مشترک و policy خصوصی P1/P4. |
| BUG-34 | استفاده از کش برای سؤال مستقل در چت باز | نیاز به انتقال یا بازنگری در فاز ۴ | test_standalone_in_open_thread_writes_and_reuses_shared_cache با dispatch بدون orchestrator کار می‌کند. _orchestrate در CALL_RAG، turns را حتی برای FINANCIAL_KB مستقل به _schedule_retrieval می‌دهد، _shared_query آن را زمینه‌دار می‌بیند. بازنگری intent-based بدون نشت داده (P3). |
| BUG-35 | حفظ پیام معتبر هنگام focus/خطای موقت | حفظ‌شده با تست | chat-connection-browser.mjs و retryHistoryRead؛ رگرسیون browser ۱۷ دسامبر هر دو بیلد. آزمون owner revoke و مسیر مربی گیت P4/P5. |
| BUG-36 | برگشت فوکوس | نیاز به انتقال یا بازنگری در فاز ۴ | T7؛ submitCoach و submitQuestion چرخهٔ مشترک لازم دارند. |
| BUG-37 | مثال زمینه‌دار و ترمیم نقل قول | حفظ‌شده با تست | test_contextual_example_repair_must_quote_the_selected_chunk و test_retry_does_not_accept_bad_citations_or_retry_unrelated_rejections؛ کیفیت مدل زنده و گیت P3. |
| BUG-38 | miss/write/hit و حفظ cache | حفظ‌شده با تست | test_cache_expiry_version_normalization_and_thread_exclusion و test_cache_hit_persists_new_turn_without_retrieval_or_provider. |
| BUG-39 | Stop و آزادشدن slot | نیاز به انتقال یا بازنگری در فاز ۴ | T17؛ Stop History موجود، مسیر مربی باز. |
| BUG-40 | polling سرد و تمایز timeout/عدم پاسخ | نیاز به انتقال یا بازنگری در فاز ۴ | test_cold_pending_lookup_miss_does_not_surface_technical_error و browser test؛ لایهٔ مشترک وضعیت مربی و اعلان (P4/P5). |
| BUG-41 | تعداد و ترتیب گفتگوهای بیشتر | حفظ‌شده با تست | T19؛ تست limit و cursor مشترک. |
| BUG-42 | 503 تداخل پذیرش نشست هنگام خواندن cursor | حفظ‌شده با تست | test_live_cancel.py::test_list_retries_one_rolled_back_admission_conflict، arvan-live-dispatch.test.mjs retry خواندن. |
| BUG-43 | pin/rename/archive/delete | حفظ‌شده با تست | T13/16/20/25؛ signed actions و تست‌های مرورگر/پیش‌نمایش. |
| BUG-44 | بازشدن composer پس از History READY و پاک checkpoint | حفظ‌شده با تست | loadThread::reconcile و forgetCheckpoint؛ chat-connection-browser.mjs پاسخ بعد از recovery و history_accessibility_browser.mjs::settleFromHistory. گیت وضعیت مربی P4. |
| BUG-45 | fast reply بدون Worker و latency | نیاز به انتقال یا بازنگری در فاز ۴ | T21/30؛ fast-path تست شده، timeout روتر فعلی در تست ۹ ثانیه است، شواهد واقعی زیر هدف <۱–۲ ثانیه Brief لازم (P1/P7). |
| BUG-46 | راهنمای شلوغی دقیقه‌ای | حفظ‌شده با تست | T18؛ ENGINE_BUSY keeps the transport hint and gives a minute-scale message. |
| BUG-47 | پوشهٔ owner-scoped و انتقال چت | حفظ‌شده با تست | T23/27؛ حذف پوشه با حفظ چت و signed folder payload؛ fixture تولید پوشه باید به نسخهٔ فعلی همگام شود. |
| BUG-48 | حساب، آرشیو، نشست و logout | حفظ‌شده با تست | T20/28؛ fixture sidebar_logout_browser.mjs و Chrome preview. |
| BUG-49 | scrollbar و Load More بدون پرش | حفظ‌شده بدون تست رگرسیون | cursor و حفظ اسکرول موجود؛ Chrome پوستهٔ جدید scroll را می‌سنجد ولی delta=0 حین Load More طولانی به شاهد مقصد نیاز دارد (P4). |
| BUG-50 | retry در محل همان پیام و بدون تکرار | نیاز به انتقال یا بازنگری در فاز ۴ | T24/35؛ مسیر تولید مربی و assertion ناسازگار fixture قدیمی (P4). |
| BUG-51 | نام معتبر حساب و تنظیمات چندبخشی | حفظ‌شده با تست | T26/28؛ fixture نام، logout و منو؛ ذخیرهٔ ترجیحات شخصی سمت سرور و پشتیبانی واقعی P6. |

### ۴. اصلاحات/قابلیت‌های مستقل خارج از دفتر شماره‌دار

این جدول اصلاحات مستقل دفتر بستن فاز ۳، گزارش‌های SPEC-V02، تاریخچهٔ Git و پچ‌های بعدی را ثبت می‌کند. فعالیت‌های حمل‌ونقل، امنیت و ساخت قبلی که به چند bug مشترک مربوط‌اند یک بار به‌عنوان قابلیت مستقل آمده‌اند.

| منبع تاریخی | قابلیت یا نقص | وضعیت در فاز ۴ | شاهد / گیت بعدی |
| --- | --- | --- | --- |
| SPEC-V02-01، Qdrant snapshot reuse | lease هم‌روند، cold/warm parity، fallback در drift، cleanup | حفظ‌شده با تست | worker_startup_state.py و test_nb23_snapshot_reuse.py؛ parity fixture با ۱۰۰ درخواست؛ RSS واقعی و مدل قفل‌شده P7. |
| SPEC-03E / V02-2؛ 2736fabe | ranking candidate، Weighted RRF و promotion رتبه۱۰ | حفظ‌شده با تست | worker_startup_state.py و test_frozen_fusion_and_single_rank_ten_promotion، fingerprint مستقل؛ گیت asset/flag واقعی P7. |
| SPEC-V02-02A | سهمیهٔ روزانه، override، replay، نیمه‌شب تهران | حفظ‌شده با تست | DailyQuota، test_quota_replay_persistence_exemption_and_tehran_midnight و 429 client. پوشش مسیر ابزار مربی طبق قرارداد مشترک P5. |
| SPEC-V02-02B/C/D | PostgreSQL attempt_pending کنار نتیجهٔ SQLite، شکست غیرماندگار و replay ممنوع | نیاز به انتقال یا بازنگری در فاز ۴ | callback و کدهای نهایی، LiveAnswerStore و checkpoint اصلاح شده‌اند؛ هنوز موفق staging READY یک answer_committed واقعی در History محصول نیست و مربی store جدا دارد. چرخهٔ ماندگار مشترک و reconciliation پس از رفرش/ری‌استارت P4. نسبت‌دادن ۱۷ مورد تاریخی به علت خاص ممکن نیست. |
| SPEC-V02-02D و BUG-12 | telemetry زمان مراحل با کدهای محدود و trace | حفظ‌شده با تست | AttemptTelemetry.STAGES، test_attempt_telemetry_survives_reopen_without_payload. امتیاز chunk و علت تفاوت کیفیت گیت P3. |
| SPEC-V02-DEBUG-MTLS | race readiness Worker و private API | حفظ‌شده با تست | infra/arvan-staging/deploy-arvan.sh و wait-private-ready.py، test_arvan_private_readiness.py؛ Compose/seed/smoke مقصد P7. |
| SPEC-V02-DEBUG-WORKER-PERM | مالکیت socket و race RuntimeDirectory | حفظ‌شده با تست | template و test_arvan_worker_socket_permissions.py؛ readiness/permission واقعی در Docker مقصد P7. |
| 72378bf..a64760f پرامپت v5–12 | نمایش Markdown جدول، گام، نمودار اختیاری، فرم بدون leakage، source gate مستقل | حفظ‌شده با تست | answer_presentation.py و answer-markdown.tsx؛ test_incomplete_optional_chart_cannot_hide_cited_comparison_or_sources، test_unattested_comparison_cell_cannot_discard_verified_table و answer-markdown.test.mjs. |
| ac89518,7d08bfe | شاهد فرمول ثروت خالص و حفظ نثر کنار فرمول با عدد نامعتبر | حفظ‌شده با تست | test_net_worth_keeps_cited_prose_around_formula_when_example_is_rejected و رد تعریف/اعداد جعلی. نیاز به replay سؤال واقعی به دلیل یافتهٔ جدید body projection در P3. |
| ac04b6c,4bfe760 | repair محدود، پایان stop در سقف توکن، شش خروجی خطا | حفظ‌شده با تست | provider_generation و test_stopped_late_answer_has_one_short_evidence_repair_inside_existing_cutoff، test_exactly_completed_answer_at_token_limit_reaches_evidence_gate، history-client.test.mjs؛ همهٔ مسیرها P3/P5. |
| ae10c41,b4e4b62 | stream History حجیم و signed folder mutation؛ ۶۵۵۳۶ بایت قدیمی | حفظ‌شده با تست | apps/web/src/history/proxy.ts و history-proxy.test.mjs::private history streams multiple oversized pages without a total byte cap؛ backpressure و owner ID validation. |
| 209d505 و دفتر بستن | URL فعال، بازشدن پوشهٔ فعال، ساخت مستقیم در پوشه و scroll | حفظ‌شده با تست | T23/32 و fixture history_accessibility_browser.mjs؛ اصلاح fixture قدیمی و گیت هر دو مسیر P4. |
| 209d505,a55b58f | کپی زیر حباب سؤال/پاسخ، پنهان شدن Retry در سؤال جدید | نیاز به انتقال یا بازنگری در فاز ۴ | CopyMessage در سؤال/پاسخ History و preview مشترک است (تست phase4-shell و Chrome). showCoachTurns در مسیر مربی متن و کارت دارد ولی CopyMessage مشترک ندارد، Retry جدیدترین turn را نمی‌شناسد (P4). |
| c816c6c,a89ccd3 و دفتر علمی | prompt v21، توضیح همهٔ ابعاد، تلنگر، مرحله و شاهد علمی | نیاز به انتقال یا بازنگری در فاز ۴ | تست ساختار v21 و محاسبه‌گرهای قطعی موجودند. اختلاف نام/ترتیب دو پله میان منابع فریز و مرور دکتر باید با نسخهٔ مرجع حل شود (P6). |
| دفتر closure، Forced Tangential Pivot | نام پزشکیان، دستور غذا یا احوال‌پرسی باعث بازیابی هم‌ریشه | نیاز به انتقال یا بازنگری در فاز ۴ | P1/P3؛ scope به‌تنهایی گیت ارتباط پس از retrieval نیست. |
| دفتر closure، context-aware follow-up | «چرا؟» و «چه بکنم؟» با/بی‌سابقه | نیاز به انتقال یا بازنگری در فاز ۴ | T10/34؛ test_routing_matrix «چرا» mock دارد، «چه بکنم» و تاریخچهٔ ساختاریافته باید کامل شود (P1). |
| دفتر closure، colloquial identity leak | «چه میکنی؟» و «چه کاری بلدی» | نیاز به انتقال یا بازنگری در فاز ۴ | T21/22؛ کیفیت semantic route مقصد. |
| راهنمای سرور/پچ ۱۷ دسامبر | فلگ UI و waiting چهارمرحله‌ای | حفظ‌شده با تست | runtime response-display و response-display.test.mjs؛ T31/36، گیت انتظار یکپارچه P4. |
| راهنمای سرور/پچ ۱۷ دسامبر | اصلاح گیت و prompt دامنهٔ زندهٔ فاز۳ | نیاز به انتقال یا بازنگری در فاز ۴ | T21/22؛ شاهد ۱۲ نمونهٔ زنده تاریخی و ۴ آزمون قدیم؛ همان ماتریس در Orchestrator فاز۴ لازم (P1). |
| راهنمای سرور/پچ ۱۷ دسامبر | متن کوتاه مستقل نبود پاسخ در منابع | حفظ‌شده با تست | P5.1: answer-visibility.ts::NO_ANSWER_MESSAGE و product-chat-client.test.mjs متن مستقل نبود شاهد و توضیح کوتاه RAG را آزمودند. |
| راهنمای سرور/پچ قطع اینترنت ۱۷ دسامبر | حفظ تاریخچه و قابلیت Send، اعلان واحد | حفظ‌شده با تست | product-chat.tsx::isChatConnectionFailure/setConnectionFailure و chat-connection-browser.mjs؛ شاهد تاریخی هر دو بیلد و ۳ اندازه pass؛ P5.1 طبقه‌بندی مشترک HTTP مربی را افزود؛ بازیابی ماندگار و آزمون مرورگر POST مربی در P5.2/P4 باز است. |

### ۵. رجیسترهای قدیمی، گزارش‌های عملیاتی و baseline پذیرش

علاوه بر دفتر باگ، رجیستر قدیمی هماهنگی (phase3/completion:coordination/phase3_checklist.md و coordination/integration/PHASE3_393_CANONICAL_APP_ONLY_EXECUTION_LEDGER_20261124.csv) دارای ۳۹۳ ردیف شامل ۲۶ Gate مستقل، ۲۶۲ فعالیت مهندسی و ۱۰۵ crosswalk با همپوشانی است. phase3/completion:docs/reports/SPEC-P3-00-phase3-audit.md تک‌تک شناسه‌ها و معیارها را دارد؛ این‌ها ۳۹۳ باگ مستقل نیستند. وضعیت تاریخی ۰ DONE، ۲۲ PARTIAL، ۴ PENDING و ۱۶ وابستگی خارجی همپوشان بود. در فاز۴، پیاده‌سازی و آزمون‌های محلی برش‌ها پیش رفته و پذیرش رسمی مستقل همچنان معیار گیت است. نگاشت کامل ۲۶ Gate در سطح معماری:

| Gateهای مستقل | قابلیت/آزمون کنونی | وضعیت در این ممیزی و اتصال به وظیفه |
| --- | --- | --- |
| M00 (تحویل Phase2)، M07 (knowledge release loader) | اسنپ‌شات و digest-pin Worker، test_nb23_snapshot_reuse.py | نیاز به انتقال یا بازنگری در فاز ۴؛ پذیرش منبع و manifest واقعی مقصد P7 و علمی P6 |
| M01 (معماری/SLO)، M02 (محیط/امنیت)، M03 (ساختار/قرارداد) | Brief، locks، tests/phase3/contracts، packages/contracts | حفظ‌شده با تست در سطح source؛ قرارداد یکپارچه و same-SHA امنیت و SLO P4/P7 |
| M04 (DB/migration)، M06 (tenant/RLS)، M22 (backup/restore) | migrations 001..029، tests/phase3/database و test_slice8/9 | نیاز به انتقال یا بازنگری در فاز ۴؛ migrate/rollback محلی وجود دارد، RPO/RTO و restore روی محیط ایزولهٔ مقصد P7 |
| M05 (auth/session)، M21 (security/privacy) | auth فاز۳، query fence، unit/API tests و RLS coach | نیاز به انتقال یا بازنگری در فاز ۴؛ IdP/SMTP/revoke و امنیت same-SHA P2/P7 |
| M08 (retrieval)، M09 (gateway)، M10 (orchestration)، M11 (citation/attribution)، M12 (safety) | Frozen V4، contracts، ارکستراتور، تست‌های gate/quote/citation | نیاز به انتقال یا بازنگری در فاز ۴؛ گیت P1/P3/P5 و تأیید علمی P6 |
| M13 (API)، M14 (Web chat)، M15 (history/feedback) | signed API، ProductChat، coach router و آزمون UI | نیاز به انتقال یا بازنگری در فاز ۴؛ همسان‌سازی چرخهٔ turn، feedback و خطا P4/P5/P6 |
| M16 (observability)، M17 (cache/rate/cost) | telemetry، cache، quota و تست‌های محدود | نیاز به انتقال یا بازنگری در فاز ۴؛ retrieval score، سیاست cache خصوصی/عمومی و capacity P3/P5/P7 |
| M18 (container/network)، M19 (CI/release)، M20 (staging/e2e)، M23 (performance) | release pack، Compose، CI، test_slice8_release_pack.py و test_slice9_turnkey_deploy.py | نیاز به انتقال یا بازنگری در فاز ۴؛ بازآزمون exact-SHA، security، AVX2، #143 و load P7 |
| M24 (Go-Live)، M25 (hypercare/handoff) | گزارش PHASE4_CLOSURE_AND_HANDOFF_REPORT.md و runbook AVX2 | نیاز به انتقال یا بازنگری در فاز ۴؛ امضای پذیرش علمی/عملیاتی، انتقال و پایلوت P6/P7 |

فهرست منابع تاریخی با مسیر اصلی Git:

- در phase3/completion:docs/reports/: SPEC-P3-00-phase3-audit.md؛ SPEC-V02-01-qdrant-snapshot-reuse-port.md؛ SPEC-V02-02A-qa-audit-prompt-and-quota100.md؛ SPEC-V02-02B-attempt-pending-fix-and-quota-check.md؛ SPEC-V02-02C-unanswered-replay-and-concurrency.md؛ SPEC-V02-02D-live-bugs-and-stage-telemetry.md؛ SPEC-V02-DEPLOY-arvan-live-rollout.md؛ SPEC-V02-1-DEPLOY-arvan-live-rollout.md؛ SPEC-V02-1-LOAD-5X10-results.md؛ SPEC-V02-2-DEPLOY-and-load-retest.md؛ SPEC-V02-2-bugfix-and-spec03e.md؛ SPEC-V02-DEBUG-MTLS-root-cause.md؛ SPEC-V02-DEBUG-WORKER-PERM-root-cause.md.
- در همان مسیر: SPEC-V02-4-CPU-RETRIEVAL-REPORT.md؛ SPEC-V02-4B-FP32-AND-CORE-AUDIT-REPORT.md؛ SPEC-V02-5-CORE-BUGFIX-REPORT.md؛ SPEC-V02-5B-CACHE-ROUTING-HOTFIX-REPORT.md؛ SPEC-V02-5C-MEMORY-CACHE-UX-REPORT.md؛ SPEC-V02-6A-AUTH-SESSIONS-REPORT.md؛ SPEC-V02-6A-HOTFIX-REPORT.md؛ SPEC-V02-6A-HOTFIX-2-REPORT.md؛ SPEC-V02-6B-CHAT-UX-SOFTDELETE-REPORT.md؛ SPEC-V02-6C-PILOT-STABILIZATION-REPORT.md؛ SPEC-V02-6D-SIDEBAR-MENU-REPORT.md؛ SPEC-V02-6E-UX-FASTGATE-ACCOUNTMENU-REPORT.md؛ SPEC-V02-8-ROUTER-TONE-RETRY-SETTINGS-REPORT.md؛ SPEC-V02-9-CHAT-FOLDERS-REPORT.md.
- گزارش‌های phase3/completion:docs/operations/phase3-production-readiness-handoff.md و phase3_private_staging_integration_v0.md و wip/spec-v02-7-smtp-reset:docs/reports/SPEC-V02-7-SMTP-PASSWORD-RESET-REPORT.md معیارهای عملیاتی و امنیتی‌اند. remote-tracking شاخه‌های F3 قدیمی نیز docs/phase3/API_F3_GENERATION_GATEWAY_SEPARATE.md، f3_42_source_tested_ci_slice_notes.md، f3_evidence_integrity_review.md، F3_OFFICIAL_OCI_MIRROR_DIGEST_429_20261124.md، f3_oci_airgap_disposable_ci.md، f3_signed_install_restore_ci.md، f3_prior_candidate_rollback_ci.md و f3_owner_58_readonly.md را با شواهد جداسازی گیت تولید، CI، restore و ownership دارند. این‌ها ورودی M02/M04/M09/M19/M22/P7 هستند؛ مدرک سابق برای SHA دیگر پذیرش عملیاتی HEAD نیست.

## بخش دوم ـ بک‌لاگ سیستمی و نگاشت به برش‌های فاز ۴

وضعیت [~] یعنی پایه وجود دارد یا معیار کامل پذیرش هنوز باز است، [ ] یعنی قابلیت نظام‌مند لازم هنوز پیاده نشده است، [x] یعنی مورد مشخص با شاهد محدود ثبت‌شده برقرار است. شمارهٔ بسته‌ها شناسهٔ وظایف این ممیزی است و شمارهٔ برش‌های مصوب را تغییر نمی‌دهد. همهٔ موارد باز زیر معیار پذیرش و وابستگی مشترک دارند. پیاده‌سازی آینده در مرزهای معماری فاز ۴ و با استفاده از مسیرهای موجود انجام می‌شود.

### P1 ـ قرارداد واحد intent و هویت (برش ۱، با دامنهٔ برش ۶)

| وضعیت | پایهٔ کنونی / مورد باز | معیار پذیرش |
| --- | --- | --- |
| [~] | history=0 در برابر history>0؛ schema مقصد turns را می‌فرستد و FOLLOW_UP_RAG بدون turns رد می‌شود. تست «چرا؟» با/بی‌سابقه و fallback موجود است. | تصمیم معنایی از question و تاریخچهٔ مرتبط و مجاز بگیرد؛ «چه می‌کنی؟» احوال‌پرسی و «چه بکنم؟» مستقل مبهم است. با تاریخچهٔ پاسخ قبلی، ارجاع حل‌شدنی به پرسش مستقل بازنویسی شود. تاریخچهٔ نامرتبط نباید سؤال مستقل را follow-up کند. |
| [~] | باگ روتر ۳، تشخیص معنایی «چه می‌کنی؟»، «چه کاری بلدی»، «چه میکنی»، «چه کمک می‌کنی». حال حاضر test_routing_matrix پاسخ LLM از پیش تعیین‌شده دارد. | تست قرارداد برای مسیر تولید، ماتریس واقعی مدل و پاسخ صحیح فارسی. احوال‌پرسی، تشکر و سؤال توانایی بدون Worker و بدون cache write باشد. هدف Brief کمتر از ۱–۲ ثانیه برای مسیر محاوره با اندازه‌گیری p95 مقصد. |
| [~] | هویت کمک‌کنندهٔ سواد مالی و عبارت دارای کلمهٔ مالی. prompt فاز۴ هویت مربی سلامت مالی را تعریف کرده است. | تمایز «مشاور مالی هستی؟»، «تو کی هستی؟»، «سواد مالی چیست؟»، «چه مدلی هستی و چطور درآمدم را زیاد کنم؟»؛ هویت محض پاسخ ثابت‌معنا، دانش و پیام مختلط دارای بخش مالی مسیر دانش؛ نقش آموزشی بدون سیگنال/وعدهٔ سود. |
| [~] | «یک»، جملهٔ نیمه‌کاره، واژهٔ مشترک، اصطلاح مالی/تولید. گیت قطعی کنونی فقط نویسهٔ ناکافی را می‌شناسد. | تست حقیقی حداقل مجموعهٔ ۱۲ نمونهٔ تاریخی ۱۷ دسامبر + «یک»، «چه بکنم» و املای مختلف با/بی‌سابقه. مؤلفهٔ معنایی و Tool Calling مسئول تصمیم حوزه است. عبارت‌های صریح غیرمالی مانند آشپزی، پزشکی، فوتبال و برنامه‌نویسی پاسخ دامنه بگیرند؛ سؤال مرکب با جنبهٔ مالی مستقیم یا ضمنی، intent مالی داشته باشد. |
| [~] | حوزهٔ پاسخ در مقابل پوشش منبع. OUT_OF_SCOPE و CLARIFY/DIRECT_REPLY/CALL_RAG وجود دارند؛ NO_ANSWER بعد از بازیابی تعیین می‌شود. | دامنه و وجود شاهد دو تصمیم مستقل باشند. ورودی مبهم clarification، هویت direct، موضوع کاملاً نامرتبط scope guidance و نبودن شاهد پاسخ کوتاه دربارهٔ محدودیت منابع و روش RAG. مدل در مرحلهٔ scope پیشاپیش دربارهٔ وجود پاسخ در منابع قضاوت نکند. |

ماتریس خروجی P1 علاوه بر ماتریس ۸ ورودی برش ۱ و تست fallback، مسیر واقعی from_environment و submit عادی و مربی را پوشش دهد. تنظیمات فعلی روتر ۹ ثانیه در test_router_timeout_boundary/ماتریس سنجیده می‌شود. هدف latency از Brief در گیت P7 با مدل واقعی سنجیده شود؛ preflight deterministic فقط ورودی‌های ساختاری نامعتبر را می‌گیرد و برای تشخیص معنایی روتر تابع Tool Calling است.

نمونه‌های پایهٔ مالی پچ زندهٔ ۱۷ دسامبر که باید عیناً در ماتریس مقصد بازآزمایی شوند:

- «در فوتبال، نقطهٔ سربه‌سر باشگاه یعنی چه؟»، «برای پخت کیک خانگی و راه‌اندازی کارگاه، ضایعات تولید را چطور برآورد کنم؟»، «قوانین فوتبال را بگو و بگو بهای تمام‌شدهٔ هر بلیت یعنی چه؟».
- «دستور این کیک را بگو و بگو هر برشش برای مشتری چند درمی‌آید؟»، «در آشپزی خانگی اگر از هر سفارش چیزی تهش نماند، چه‌طور ادامه بدهم؟»، «برای خرید ماشین چطور تصمیم بگیرم؟». هر شش مورد مالی باشند و محاسبهٔ شخصی فقط با ابزار قطعی انجام شود.
- «طرز تهیه املت»، «در پزشکی، علائم آپاندیسیت چیست؟»، «آفساید در فوتبال چطور تشخیص داده می‌شود؟»، «در برنامه‌نویسی پایتون حلقهٔ for چطور کار می‌کند؟»، «در برنامه‌نویسی، بانک اطلاعاتی را چطور نرمال‌سازی کنم؟»، «حقوق بیمار در پزشکی چیست؟». هر شش مورد در حوزهٔ عمومی غیرمالی شناسایی شوند.

#### وضعیت اجرایی P1 در ۱۸ دسامبر ۲۰۲۶

- [x] **P1.1 — قرارداد تصمیم و هویت، پذیرش محلی.** در prompts.py قصد معناییِ کل پیام و ارتباط turns به‌طور صریح تعریف شد. احوال‌پرسی محض، عبارات هویتی حتی با اصطلاح مالی، ابهام و ارجاع وابسته، پرسش مالی ضمنی/چندبخشی و حوزهٔ غیرمالی جدا تعریف شدند. تشخیص دامنه مستقل از وجود شاهد است. در router.py پاسخ هویت و هدایت حوزه از متن ثابت محصول می‌آیند؛ FINANCIAL_KB مستقل با history>0 نیز سؤال اصلی را حفظ می‌کند. قرارداد action/intent، safety_flag، memar_card، Dto پاسخ و مسیر فعلی dispatcher و POST مربی حفظ شدند. روتر کلیدواژه‌ای جدید اضافه نشد.
- [x] ۴۸ سناریوی P1_CASES در test_orchestrator_matrix.py با خروجی مدل fixture از ابتدا تا تصمیم واقعی Orchestrator، ورودی coach_turn و dispatcher پوشش داده شدند. هر ۱۲ نمونهٔ پویا در هر دو حالت بی‌سابقه و سابقهٔ مالی آزمایش شدند. در پاسخ مستقیم Worker فراخوانی نمی‌شود و کش نوشته نمی‌شود. آزمون مستقل ورودی ساختاری نامعتبر با تاریخچه، رد FOLLOW_UP_RAG بدون تاریخچه، و وجود تمایزهای معنایی در prompt نیز گذشتند. تعهد موجودِ fallback به CALL_RAG هنگام شکست مدل طبق Spec برش۱ برقرار است؛ fallback طبقه‌بندی معنایی معتبر محسوب نمی‌شود و ممکن است مسیر بازیابی را فعال کند.
- [~] **P1.2 — پذیرش مستقیم مدل و مسیر انتها به انتها.** همان ۴۸ سناریو برای آزمون واقعی با PHASE4_P1_REAL_MODEL_TEST=1 و تنظیمات محلی PHASE4_PREVIEW_LLM_URL، PHASE4_PREVIEW_LLM_KEY و PHASE4_PREVIEW_LLM_MODEL آماده‌اند. این اجرا به علت در دسترس نبودن پیکربندی محلی مدل skip شد. صحت معنایی مدل واقعی، زمان پاسخ درگاه، پذیرش from_environment با دارایی پین‌شده و تاریخچهٔ ماندگار مشترک ابزار مربی با P4 هنوز بازند. لایهٔ پاسخ عدم شاهد در P3/P5 تکمیل می‌شود.
- [x] تکمیل رگرسیون محلی اتصال P1.2 در ۱۸ دسامبر ۲۰۲۶. شش نمونهٔ جدید از احوال‌پرسی، هویت، ابهام و follow-up با/بی‌سابقه، حوزهٔ غیرمالی و سؤال مستقل با سابقه از کارخانهٔ واقعی ArvanLiveDispatch.from_environment گذشتند. اپراتور gateway_transport، HTTP envelope، نگهداری پاسخ و کش واقعی محلی و مسیر dispatcher در آزمون اجرا شدند. دارایی upstream، پاسخ مدل و probe Worker جایگزین آزمایشی داشتند و شبکهٔ زنده استفاده نشد.
- [~] اجرای تازهٔ همان ماتریس مدل واقعی به علت نبود تنظیمات محلی URL/KEY/MODEL هر ۴۸ مورد را skip کرد. پذیرش semantic/latency با مدل واقعی، دارایی upstream پین‌شده و تاریخچهٔ ماندگار مشترک با P4 باقی‌اند. مالک پس از کامیت و پوش P1 شروع P5 را صریحاً تأیید کرد.
- نتیجهٔ اجرای تازه با PostgreSQL 17.11 محلی و ایزوله شامل ۴۰۰ تست موفق Python، ۹۸ subtest موفق و ۵۰ skip است (۴۸ ماتریس درگاه واقعی به علت نبود تنظیمات محلی و ۲ تست به علت نبود asset پین‌شده). ۱۸۴ تست Node وب نیز موفق بودند. ردیف‌های تاریخی T10/21/22/30/34 و BUG-05/20/21/22/33/45 از این مرحله شواهد محلی تازه دارند؛ پذیرش معنایی واقعی و گپ‌های وابسته همچنان بازند و آمار ممیزی اولیه به تاریخ خودش باقی است.

### P2 ـ نشست یکپارچه و بازیابی ایمیل (برش ۱ و گیت‌های ۸–۹)

| وضعیت | پایهٔ کنونی / مورد باز | معیار پذیرش |
| --- | --- | --- |
| [~] | ورود/خروج، TTL و Remember Me، رنگ نشانگر، چند دستگاه و revoke. auth/Keycloak فاز ۳ حفظ شده، آزمون‌های قرارداد/مالک و alias موجودند. | چرخهٔ ورود دو کاربر آزمایشی مجاز در Chrome و Firefox با PKCE، نام معتبر، نشست منقضی و refresh، خروج امن، حفظ نشست دستگاه دیگر، revoke هدفمند و همه‌دستگاه؛ کنترل Remember Me و autocomplete واقعی و عدم نمایش صفحهٔ واسط اضافی. در مقصد ایزوله effective TTL از policy معتبر آزمون شود. |
| [~] | SMTP و فراموشی رمز ایمیل، BUG-29. P2.1 تنظیمات TLS و fixture Mailpit را محلی اضافه کرد. لینک بومی Keycloak تنها مسیر فعال بازیابی است و برای قلمرو غیرفعال راهنمای پشتیبانی باقی می‌ماند. | پاسخ همسان حساب معتبر و ناشناس و مصرف یک‌باره در fixture بررسی می‌شوند. اجرای واقعی Mailpit، اطمینان از ارسال فقط به ایمیل واجد شرایط، انقضا و ابطال نشست محصول و پذیرش SMTP مقصد بازند. |

#### زیربرش‌های P2

- [x] **P2.1 — تنظیمات آفلاین SMTP و مسیر بومی در fixture ایزوله.** `python3 infra/phase4/keycloak_recovery.py --output /private/path/smtp.json` با `PHASE4_SMTP_HOST` و `PHASE4_SMTP_FROM` اجرا می‌شود. `PHASE4_SMTP_SECURITY` یکی از `starttls` یا `implicit_tls` است. `PHASE4_SMTP_PORT` و زوج `PHASE4_SMTP_USERNAME` / `PHASE4_SMTP_PASSWORD` اختیاری‌اند. مقصد فایل باید خارج مخزن و تازه باشد و با مجوز `0600` ایجاد می‌شود. SMTP مقصد در خروجی جدا از پرچم فعال‌سازی recovery است. [راهنمای Keycloak](https://www.keycloak.org/docs/26.8.1/server_admin/#enabling-forgot-password)
- [~] **پذیرش بازیابی و نشست.** کلید `--isolated-mailpit` برای workflow شبکهٔ داخلی است و فقط همان fixture را فعال می‌کند. تست مرورگر CI برای پیام یکسان حساب ناشناس و معتبر و نبود ایمیل برای حساب ناشناس آماده است. اجرای واقعی محلی IdP انجام نشد. در Keycloak 26.8.2، داشتن نشانی ایمیل به‌تنهایی به معنای بررسی `emailVerified` در ارسال reset نیست. گیت ایمیل واجد شرایط، force-login، مصرف و انقضا، و ابطال نشست‌های محصول پیش از فعال‌سازی مقصد باید تأیید شوند. [کد ارسال ResetCredentialEmail در Keycloak 26.8.2](https://github.com/keycloak/keycloak/blob/26.8.2/services/src/main/java/org/keycloak/authentication/authenticators/resetcred/ResetCredentialEmail.java)
- [~] **برش B، ۱۹ دسامبر ۲۰۲۶** — گیت SPI نسخه‌دار پیش از native reset email، سیاست force-login و حفظ OTP و تنظیمات SMTP/قالب فارسی آماده‌اند. نتیجهٔ [CI تاریخی](https://github.com/Shahbazi-Amir/RAG_finance_app/actions/runs/50274074006) شکست RC-adversarial-bypass-final-denial در آزمایش controlled reset مدیریتی بود؛ آن گیت مستقل و fail-closed مانده است. تست محلی revoke-one و revoke-all موفق بود؛ اتصال رویداد native به revoke محصول، کامپایل و اجرای CI تازه، ایمیل مقصد و پذیرش مرورگر بازند. WIP e282dc2 از نظر انتقال مفید به مسیر رسمی قابل بایگانی است.
- [ ] **P2.2 — پایداری نشست و Remember Me.** TTL مؤثر، refresh و logout، دو دستگاه و revoke هدفمند یا سراسری با هویت‌های مجاز در محیط ایزوله آزموده شوند.
- [ ] **تنظیمات پشتیبانی و شخصی‌سازی.** ترجیحات ذخیره‌شدهٔ P6.2 مرجع‌اند. یکپارچه‌سازی با ورودی تنظیمات حساب و مسیر واقعی پشتیبانی باقی است.

### P3 ـ گیت ارتباط و صحت تولید، بازنویسی، decomposition و کش (برش ۱/۶/۷ و گیت ۱۲ معماری)

| وضعیت | پایهٔ کنونی / مورد باز | معیار پذیرش |
| --- | --- | --- |
| [x] | Forced Tangential Pivot، باگ محتوایی ۱. موتور از روی شباهت لفظی ممکن است «آقای پزشکیان» را به بودجهٔ پزشکی یا دستور غذا را به برون‌سپاری وصل کند. داور مستقل در مسیر فاز۴ از متن واقعی بستهٔ شواهد و نیت اصلی پیش از تولید استفاده می‌کند. | fixtureهای پزشکیان، دستور غذا، ورودی مبهم و شکاف شاهد پس از مسیریابی عمداً اشتباه آزموده شدند. استناد به شناسه‌های تأییدشده محدود است و شکست داور از شکاف شاهد جدا گزارش می‌شود. آزمون مدل و پیکرهٔ واقعی باز است. |
| [x] | P3.1 — Retrieval Telemetry در کنار attempt_telemetry.py. رخداد PHASE4_RETRIEVAL_TELEMETRY با schema نسخه‌دار و trace/request/attempt ثبت می‌شود. | رتبهٔ مشاهده‌شده، chunk_id، امتیازهای عددی موجود و fingerprint Worker، نبود/نامعتبر بودن score و شمارش محدود قطعات ثبت می‌شوند. متن سؤال، متن قطعه، credential و دادهٔ مالک ثبت نمی‌شوند. آزمون trace join و عدم تغییر payload تولید محلی گذشت؛ fixture دارایی پین‌شده و مقایسه بعد از گیت در پذیرش P3.4 باقی‌اند. |
| [x] | ANSWER_BODY_MISSING_AFTER_PROJECTION؛ P3.2 سه حالت حذف اشتباه بدنهٔ مستند را با fixture مصنوعی سؤال دوبخشی بازتولید کرد. | جداسازی پرسش پایانی هم‌سطر، حفظ سطرهای مستقل دارای ارجاع هنگام رد مثال عددی، و تشخیص بخش‌های عنوان‌دار مستقل اصلاح شد. رگرسیون projection عمومی/تاریخچه، حفظ نقل‌قول، رد ادعای بی‌شاهد و شکاف صریح شاهد محلی گذشت؛ متن خام پاسخ تاریخی در دسترس نبود. |
| [x] | Query Decomposition در P3.3 با دو پرسش مستقل و قطعه‌های جداگانه محلی آزموده شد. | پاسخ شاهددار هر بخش در ترتیب اولیه ادغام می‌شود؛ نبود شاهد جدا از timeout گزارش می‌شود. آزمون پوشش کامل، پوشش ناقص و نبود شاهد هر دو بخش گذشت. پذیرش مدل و سنجش ارتباط واقعی در P3.4 باز است. |
| [~] | Query Rewriting و VERIFIED_SOURCE_MISSING؛ در fixture فقر، صورت معیار شاهد را بازیابی کرد و جست‌وجوی متن اولیه مسیر برگشت بود. نقل‌قولِ علامت‌دار در بند ارجاع‌دار می‌تواند از قطعهٔ واقعی بازیابی‌شده به‌صورت عینی بازبند شود. | آزمون حفظ span منبع و رد نقل‌قول دستکاری‌شده گذشت. تأیید روی پیکرهٔ واقعی، مقایسهٔ شناسه و امتیاز پیش و پس از بازنویسی و رد استناد نامرتبط با نیت بازند. |
| [x] | کش دقیق: نرمال‌سازی، TTL، اعتبارسنجی payload و namespace مبتنی بر fingerprint حفظ شدند. نسخهٔ جدید از رکوردهای پیش از گیت استفاده نمی‌کند. | history>0 و خلاصهٔ خصوصی از خواندن و نوشتن کش عمومی خارج‌اند. جداسازی namespace دقیق و معنایی و انقضای مستقل محلی آزموده شدند. |
| [x] | Semantic Cache برای تعریف مفاهیم عمومی مالی با namespace مستقل و آستانهٔ ۱٫۰ روی تطابق صورت معیار. | موضوع، نوع سؤال تعریفی، نیت FINANCIAL_KB و هم‌خوانی با سؤال مستقل و بازنویسی لازم‌اند. تاریخچه، خلاصهٔ خصوصی، سؤال چندبخشی یا مقید و خروجی خطا یا NO_ANSWER از این کش خارج‌اند. نمونهٔ دو نگارش «سواد مالی» و false-hit محلی آزموده شدند. |

#### زیربرش‌های P3

- [x] **P3.1 — Retrieval Telemetry، پذیرش محلی.** رخداد ساخت‌یافته روی پاسخ Worker پس از تطبیق attempt و سؤال و پیش از تولید نوشته می‌شود. rank از ترتیب top10، score فقط از مقادیر عددی معتبر موجود و نسخه از fingerprint پروب Worker استخراج می‌شود. score غایب unavailable است و به صفر یا شباهت تخمینی تبدیل نمی‌شود. آزمون آفلاین trace مشترک، رد مقدار نامعتبر/متن خصوصی، محدودیت ده قطعه و حفظ همان payload تولید را پوشش داد. Worker فریز و policy کش تغییر نکردند. دادهٔ واقعی score در سرور در این مرحله بررسی نشد.
- [x] **P3.2 — صحت projection.** بخش ANSWER_BODY_MISSING_AFTER_PROJECTION و حفظ پاسخ چندبخشی در projection با ۳۷ تست موفق و ۱۸ subtest تکمیل شد. بازیابی شاهد و مسیر نقل‌قول در P3.3 آزموده شدند. سنجش ارتباط شاهد در P3.4 باز است.
- [x] **P3.3 — Query Rewriting و Query Decomposition، پذیرش محلی.** حداکثر دو جست‌وجو در مهلت همان attempt، حفظ متن مستقل برای مسیر برگشت، تولید و کنترل استناد هر بخش، شکاف شاهد و ماندگاری نتیجهٔ مشترک آزموده شدند. تأیید با Worker و مدل پین‌شده باز است.
- [x] **P3.4 — گیت ارتباط نیت و استناد، پذیرش محلی.** داور روی متن بستهٔ شواهد مستقل هر بخش تصمیم می‌گیرد. مدل پاسخ در حالت نبود ارتباط فراخوانی نمی‌شود و نقل‌قول از قطعهٔ تأییدنشده پاسخ را مردود می‌کند. سنجش روی مدل و دارایی پین‌شده باز است.
- [x] **P3.5 — سیاست کش دقیق و کش معنایی، پذیرش محلی.** تطابق کامل تعریف عمومی، TTL، عدم تداخل تاریخچه و خلاصهٔ خصوصی، رد تفاوت نیت یا موضوع و عدم ذخیرهٔ NO_ANSWER و خطا آزموده شدند.

### P4 ـ چرخهٔ مشترک گفت‌وگو، پاسخ و کاربری (برش‌های ۴، ۷، ۱۴، ۱۵، ۱۶)

| وضعیت | پایهٔ کنونی / مورد باز | معیار پذیرش |
| --- | --- | --- |
| [x] | تاریخچهٔ مشترک، چت فعال و scroll پس از refresh. P4.2 رسید مربی را به پیام واقعی History پیوند داد. | ثبت مالک‌محور، idempotency، ترتیب، pagination، بازخوانی پاسخ ساختاریافته و حذف نرم برای turnهای جدید محلی آزموده شد. رسیدهای تاریخی فاقد مرجع چت بدون حدس باقی‌اند. |
| [x] | پوشهٔ چت فعال پس از refresh، بازشدن مقصد بعد از انتقال، ساخت مستقیم چت داخل پوشه و حذف پوشه. | P4.1/P4.3 در ProductChat و sidebar_logout با fixture صاحب‌محور آزموده شدند؛ چت فعال پس از حذف پوشه به فهرست عمومی برمی‌گردد. |
| [x] | تغییر نام، پین، آرشیو، منوی سه نقطه، arrow manual و Load More. | fixtureهای History و sidebar_logout همگام شدند. گیت محلی rename/pin/archive/delete و رفتار صفحه‌کلید/کشوی موبایل گذشت. |
| [x] | Stop، Retry، جلوگیری از هم‌زمانی Retry با سؤال جدید و جداسازی ارسال در چت دیگر. | کنترل per-turn، Abort و لغو مالک‌محور، دریافت نتیجهٔ ثبت‌شده هنگام رقابت با لغو، Retry آخرین شکست و ارسال مستقل دو چت در آزمون‌های محلی تأیید شدند. |
| [x] | کپی سؤال/پاسخ، focus و انتظار چهارمرحله‌ای. | CopyMessage و ResponseWaiting در مسیر History و مربی مشترک‌اند؛ رگرسیون محلی انتظار و کپی گذشت. |
| [x] | اتصال و recovery هر دو مسیر. | P5.1/P5.2 و P4.3 حفظ پاسخ/قابلیت، قطع اتصال، timeout، 503، reconnect، 401 و نامعتبر را محلی آزمودند. |
| [x] | Fixtureهای History و sidebar/logout و معیار Chrome. | fixtureها با قواعد UI، نام حساب، سه گزینهٔ پوشه و کشوی موبایل همگام شدند. پنج صفحه در سه اندازه، بدون خطای کنسول و اسکرول افقی گذشتند. پذیرش عملیاتی P7 و علمی P6 باقی‌اند. |

#### زیربرش‌های P4

- [x] **P4.1 — انتخاب چت، پوشه و کپی.** مسیر ProductChat برای بازگشایی چت از URL، بازشدن پوشهٔ فعال بعد از انتقال و refresh و ساخت مستقیم چت در پوشه با fixture مرورگر پوشش داده شد. سؤال و پاسخ ساختاریافتهٔ مربی از CopyMessage مشترک استفاده می‌کند. رسید معلق مربی در draft نیز مرجع انتخاب خود را نگه می‌دارد.
- [x] **P4.2 — تاریخچهٔ مشترک، پذیرش محلی.** میگریشن ۰۳۱ پیوند FK مالک/چت/پیام را به رسید خصوصی اضافه کرد. اجرای موفق مربی در همان تراکنش با send_t1 یک پیام واقعی به History می‌افزاید؛ نتیجهٔ null هیچ پیام تکراری ثبت نمی‌کند و مسیر موجود دانش ادامه می‌یابد. پاسخ‌های ساختاریافته از GET امضاشدهٔ /v1/coach/turns/history برای شناسه‌های همان صفحه خوانده می‌شوند و با پاسخ دانش در ترتیب و pagination یکسان قرار می‌گیرند. تکرار کلید یک نتیجه می‌دهد، دسترسی مالک دیگر و گفت‌وگوی حذف‌شده رد می‌شود. رگرسیون مرورگر حفظ پاسخ پس از refresh بدون POST مجدد را تأیید کرد. رسیدهای قدیمی ۰۳۰ بدون conversation_id به چتی منتسب نشدند؛ تعیین چت اصلی آن‌ها از دادهٔ موجود ممکن نیست و فقط بازیابی با کلید اصلی باقی است.
- [x] **P4.3 — چرخهٔ مشترک ارسال، پذیرش محلی.** وضعیت مربی به‌صورت مستقل برای هر چت، AbortSignal، waiting چهارمرحله‌ای، کنترل Retry آخرین شکست و دکمهٔ توقف ثبت شدند. میگریشن ۰۳۲ tombstone لغو با FK مالک و FORCE RLS دارد؛ لغو پیش از اجرا مانع اجرای همان کلید است و اگر تراکنش ابزار قبلاً ثبت شده باشد نتیجهٔ ثبت‌شده بازیابی می‌شود. دو کلید مستقل در PostgreSQL و دو چت در Chrome موازی آزموده شدند. حذف پوشه، وابستگی محلی چت حذف‌شده از پوشه را پاک می‌کند؛ کشوی موبایل با انتخاب چت باز می‌ماند و با دکمهٔ بستن جمع می‌شود. fixture History و sidebar/logout همگام و موفق شدند. پذیرش واقعی سرور در P7 باقی است.

### P5 ـ قرارداد استاندارد شش حالت خطا، سهمیه و نشست (برش‌های ۱، ۴، ۱۶)

وضعیت ۱۸ دسامبر ۲۰۲۶: P5.1 و P5.2 در شاخهٔ محلی تکمیل شدند. P4 هم در پذیرش محلی تکمیل و ورود به P3.1 انجام شد. پذیرش واقعی مدل P1 و گیت عملیاتی جدا باقی‌اند.

پایهٔ شش کد در history/client.ts، dispatcher، answer-visibility.ts و DTO وجود دارد. کدهای نهایی مستقل از وضعیت اتصال مرورگر یا پاسخ نبود شواهد هستند. QUOTA_OR_SESSION_EXPIRED کد نمایشی مشترک است و سهمیه/نشست رفتار جدا دارند. معیار گیت قابل‌اجرای واحد برای History، coach turn و preview:

| حالت شش‌گانه | پایه کنونی | معیار پذیرش مشترک |
| --- | --- | --- |
| TIMEOUT | HistoryFailure(timeout)، failure=TIMEOUT، bounded provider timeout و تست decoder | [x] در پذیرش محلی deadline سرور/انتقال و expiry polling جدا شدند. نتیجهٔ نامشخص با همان شناسه پیگیری می‌شود. |
| UNUSABLE_RESPONSE | REVIEW_REQUIRED / NO_USABLE_RESPONSE، reason+stage در telemetry | [x] خطای پاسخ غیرقابل‌استفاده از نبود شاهد و timeout متمایز است؛ قرارداد HTTP و نمایش مرورگر آزموده شدند. |
| TEMPORARY_UNAVAILABLE | UNKNOWN / PROVIDER_UNAVAILABLE یا TECHNICAL_ERROR، 503 busy و دقیقه-scale guidance | [x] خطای موقت مسیر هر دو، Retry-After و اعلان شلوغی در آزمون‌ها تفکیک شدند. |
| NOT_IN_SOURCES | READY / NO_ANSWER و test polling/history distinction | [x] پیام مستقل «برای این پرسش در منابع فعلی پاسخ مستندی پیدا نشد.» همراه توضیح کوتاه RAG در وب و fixture History آزموده شد. |
| NETWORK_OFFLINE | اعلان chat-connection-warning در ProductChat | [x] اعلان واحد کوتاه، حفظ پاسخ/ترتیب/capability، reconnect بدون POST خودکار و بازیابی رسید مربی بعد از refresh با Chrome محلی تأیید شدند. |
| QUOTA_OR_SESSION_EXPIRED | کد واحد با رفتار مجزای HTTP429 و HTTP401/403، DailyQuota و OwnerFence | [x] قرارداد سهمیهٔ معتبر و پایان نشست متفاوت است. 429 UI، 401 و پاک‌سازی History/رسید در آزمون محلی تأیید شدند. پذیرش Keycloak واقعی در P2 باقی است. |

#### وضعیت زیربرش‌ها در ۱۸ دسامبر ۲۰۲۶

- [x] **P5.1 — قرارداد انتقال و نمایش.** API مربی TimeoutError را با HTTP504 و هدر TIMEOUT بازمی‌گرداند. History و مربی از requestChatJson مشترک استفاده می‌کنند؛ پاسخ 502 با کد UNUSABLE_RESPONSE از سند نامعتبر مالک جدا شده، 503 و Retry-After و 429 معتبر و 401 رفتارهای جدا دارند. NO_ANSWER متن مستقل نبود شاهد دارد. مربی هنگام قطعی همان اعلان غیرمخرب چت را نمایش می‌دهد و کلید retry موجود حفظ می‌شود. آزمون‌های واحد، قرارداد backend و رگرسیون اتصال روی Chrome محلی اجرا شدند.
- [x] **P5.2 — بازیابی و پذیرش محلی.** مهلت ۱۵۰ثانیه‌ای مشاهدهٔ وضعیت، یک outcome نهایی TIMEOUT ایجاد نمی‌کند و همان شناسه همچنان با GET پیگیری می‌شود. خطای POST جدا از خواندن وضعیت و اعلان اتصال نمایش داده می‌شود. میگریشن افزایشی ۰۳۰، رسید مربی را با FK مالک و ENABLE/FORCE RLS در همان تراکنش اجرای ابزار ذخیره می‌کند؛ تکرار کلید با ورودی متفاوت با 409 رد می‌شود. GET /v1/coach/turns/status با امضای BFF و مالک معتبر خوانده می‌شود و هیچ ابزار یا POST دیگری اجرا نمی‌کند. مرورگر فقط شناسهٔ opaque و مرجع نمای چت را نگه می‌دارد. پس از refresh، رسید آماده بازیابی می‌شود و برای رسید نامشخص تلاش مجدد صریح همان کلید لازم است. سهمیهٔ موجود موتور دانش حفظ شد و ابزارهای قطعی محلی همچنان فراخوانی موتور دانش ندارند. بررسی ریشه‌های تولید/استناد در P3 و تاریخچهٔ کامل همهٔ پاسخ‌های ساختاریافته در P4 باقی‌اند.

### P6 ـ تجربه آموزشی، سیاست محتوا، فایل، شخصی‌سازی و پشتیبانی (برش‌های ۲، ۳، ۵–۷، ۱۰–۱۳، ۱۵–۱۶)

| وضعیت | پایه کنونی / مورد باز | معیار پذیرش و مالک تأیید |
| --- | --- | --- |
| [~] | لحن ساده، همدلانه و تودل‌بروتر، مهندسی پرامپت و persona. P6.1 روی قرارداد v21، شروع مستقیم متناسب با درخواست، واژگان ساده و همدلی بدون قضاوت را پیاده کرد. | مجموعه ارزیابی کیفی فارسی با دکتر کمیل رودی: بازبیان کوتاه، توضیح همه اجزا، مثال مستند، گام محاسبه و ساختار مناسب، تلنگر و جمع‌بندی. مدل فقط مفسر، فرمول/شاخص مالی از calculator قطعی و داده تأییدشده. راهنمای آموزش و بدون وعده سود/سیگنال. |
| [x] | پاسخ‌گویی آموزشی درختی و شخصی‌سازی، پذیرش محلی P6.2. دو دوره و درس/آزمون و لینک در learning-panel.tsx و سرویس learning.py برش۱۵ موجود و test_slice15_learning.py دارد. P6.1 سطح توضیح، پیش‌نیاز و شاخه‌های مشروط را از درخواست همین نوبت می‌گیرد. P6.2 سبک پاسخ و دو رضایت مستقل را با RLS مالک ثبت می‌کند. درس و تمرین از پیشرفت موجود و در صورت رضایت از شکاف پرونده به دست می‌آیند. | اتصال پاسخ به پیش‌نیاز، مسیر فصل/درس و تمرین طبق شکاف واقعی کاربر؛ حفظ انتخاب روشن کاربر برای اتصال پرونده و تفکیک سؤال فرضی از وضعیت شخصی. تست پاسخ شخصی با/بدون رضایت و عدم ایجاد رویداد خصوصی برای سؤال عمومی. |
| [~] | اختلاف علمی پلکان که دفتر closure ثبت کرده است. src/phase4/domain/competency_ladder.json و بسته/SQL 023 بر اساس منابع فریز «ناتوانی» را پیش از «تقلّای» دارند؛ در مرور دکتر برچسب دو مرحله برعکس بوده است. | تصویب مؤلف/دکتر و ثبت نسخه مصوب تعریف، ترتیب و شاهد؛ تطبیق آزمون، کارت، دوره، ارجاع و corpus با نسخه تصویب‌شده؛ تغییر داده مرجع و index نیازمند تصمیم منبع و آزمون corpus مستقل است. |
| [~] | سیاست لینک مجاز/غیرمجاز: source-locator.ts/public-https.ts و answer-markdown.tsx gate لینک و رندر متن امن دارند؛ product-chat-client.test.mjs locator معتبر/ناامن را تست می‌کند. P6.1 مقصدهای معمول لینک را از متن تولیدشده حذف می‌کند و نمایش لینک را به مسیر ساختاریافتهٔ فعلی واگذار می‌کند. آموزش ویدیو HTTPS و آپارات و لینک‌های داخلی معتبر دارد. | سیاست واحد لینک بر اساس نوع (استناد تأییدشده، درس/منبع داخلی، ویدیو مجاز، ورودی کاربر، لینک ناشناس/ناامن). اجازه فقط برای locator معتبر و نوع مجاز، رد javascript/data، URL داخلی خصوصی و ریدایرکت نامعتبر؛ تست هر سطح در UI و هنگام ingestion. تأیید سیاست محتوایی. |
| [~] | دریافت فایل، خواندن و استخراج، مسیر محلی P6.3: برش۱۳ apps/web/src/ui/document-panel.tsx و src/phase4/ingestion/ (CSV/Excel/PDF، تصویر و Vision اختیاری، حذف metadata) و test_slice13_document_ingestion.py وجود دارند. ورودی چت به نمای سند هدایت می‌شود. فقط سند تأییدشده با هدف زمینهٔ گفتگو و رضایت مستقل وارد زمینهٔ خصوصی تولید می‌شود. | یکپارچگی انتخاب/پیش‌نمایش/تأیید مالک و استفاده مجاز در گفتگو/پرونده، format/size مجاز، استخراج قطعی تا حد ممکن، جداسازی مالک و حذف فایل، EXIF، OCR/Vision کنترل‌شده. فایل خصوصی وارد کش عمومی/Qdrant نشود. آزمون واقعی هر نوع سند و شکست parsing. |
| [~] | تنظیمات شخصی‌سازی/پشتیبانی: modalها و SupportContent حفظ شده‌اند. بزرگ‌کردن متن با largerText تغییر می‌کند و state محلی است. فرم پشتیبانی اعلام می‌کند فایل تیکت ثبت نمی‌کند و کانال واقعی اعلام نشده. | ترجیحات سازگار و مالک‌محور با کنترل کاربر، ذخیره و بازخوانی در نشست بعدی، سیاست تغییر لحن/پیشرفت؛ مقصد واقعی درخواست پشتیبانی و رضایت ارسال سند/تماس، ارتباط با کارتابل متخصص برش۱۱ در موارد مصوب. حذف placeholder پس از اتصال واقعی، تست ارسال/خطا/لغو/جداسازی مالک. |
| [~] | غنی‌سازی آموزشی و attribution؛ قرنطینه پیش‌نویس و استاندارد direct_author/editorial_supervision جزو گیت‌های مصوب‌اند. | نسخه و تأیید علمی قبل از انتشار و حفظ تفکیک اعتبار تمام کارت/استناد؛ test عدم رؤیت پیش‌نویس خصوصی و عدم تبدیل ویراستار به نویسنده. |

#### زیربرش‌های P6

- [x] **P6.1 — پرامپت، آموزش متناسب با سؤال و لینک در بدنهٔ پاسخ دانشی.** تعریف کوتاه، پیش‌نیاز و شاخهٔ مشروط برای کار عملی، بیان شکاف شاهد و تفکیک نمونهٔ فرضی از وضعیت واقعی با قرارداد استناد P3 همراه شدند. مقصدهای معمول لینک و URL از بدنه حذف می‌شوند. نقل‌قول عینی در کانال استناد و locator معتبر حفظ می‌شوند. پذیرش کیفی متن فارسی با مدل واقعی و دکتر کمیل رودی باز است.
- [x] **P6.2 — ترجیحات، رضایت و مسیر درس و تمرین، پذیرش محلی.** ترجیحات در پنل سواد مالی ذخیره می‌شوند. رضایت پرونده و سند جداگانه و پیش‌فرض خاموش است. ورودی فرضی از خلاصهٔ پرونده استفاده نمی‌کند و سبک شخصی وارد کش عمومی نمی‌شود. پیشنهاد درسِ ناتمام، لینک درس و تمرین فصل از کاتالوگ موجود می‌آیند.
- [~] **P6.3 — اتصال سند و سیاست لینک، مسیر محلی تکمیل.** قرارداد آپلود و تأیید مالک حفظ شد. متن پیونددار در دادهٔ پیش‌نمایش و ثبت به متن ساده تبدیل و relationship بیرونی اکسل رد می‌شود. فقط مقادیر مالی سند تأییدشده به زمینهٔ خصوصی می‌رسند. استفاده از سرویس Vision مقصد، پوشش سندهای اسکن‌شده در محیط هدف و تصویب سیاست انواع لینک بیرونی جدا پیگیری می‌شوند.
- [~] **پذیرش علمی و پشتیبانی.** نسخهٔ مصوب پلکان، attribution و انتشار محتوای غنی‌شده، تأیید لحن و راهنمای آموزشی، و کانال عملیاتی پشتیبانی پیگیری می‌شوند.

### P7 ـ سرعت موتور، زیرساخت و گیت انتشار (برش‌های ۸–۹، با گیت‌های علمی برش ۶ و عملیاتی)

| وضعیت | پایه کنونی / مورد باز | معیار پذیرش |
| --- | --- | --- |
| [x] | P7-A، گیت AVX2 در کامیت `685d30a`. پیش‌پرواز میزبان و بررسی داخل کانتینر پیش از شروع Worker فاز ۴، با راهنمای تنظیم CPU آروان. | ۱۳ آزمون محدود P7-A در اجرای پیشین گذشتند. تأیید پرچم در VM و کانتینر مقصد و اندازه‌گیری cold/warm، رتبه‌بندی، Recall@10، ContextHash، p50/p95 و حافظه با مدل و پیکرهٔ فریز در پذیرش عملیاتی بازند. |
| [x] | P7-A، محاسبه‌گر سربه‌سر GPU. کمترین نرخ اندازه‌گیری‌شده‌ای را گزارش می‌کند که هر دو گزینه قید p95 و حد پذیرش را دارند، parity تأیید شده است و GPU هم از نظر هزینهٔ ساعتی و هم هزینهٔ هر پاسخ پذیرفته‌شده گران‌تر نیست. | بنچمارک CPU AVX2/INT8 و GPU با بار و کیفیت همسان و هزینهٔ واقعی، و تصمیم اقتصادی مهاجرت بازند. |
| [x] | P7-B، اعتبارسنجی بستهٔ انتشار و مایگریشن‌های ۰۱۸ تا ۰۳۳، قرارداد محیط و runner پذیرش. | ۲۱ آزمون محدود P7-B در اجرای پیشین گذشتند. runner بسته و checkout آزمون را به یک SHA می‌بندد و گذراندن ۴۸ سناریوی مدل واقعی و دو آزمون دارایی پین‌شده، شاهد تحویل ایمیل بازیابی Keycloak و تأیید انسانی لحن فارسی را الزامی می‌کند. |
| [ ] | پذیرش عملیاتی P7 روی نامزد مقصد. | ۵۰ آزمون هدف، SMTP واقعی، تأیید لحن توسط دکتر کمیل رودی، AVX2 و بنچمارک مقصد، بررسی same-SHA و image digest، امنیت #143، دو مالک signed، بار ۱۰۰ دعوت‌شده/۱۰ هم‌زمان و SLOهای انتشار بازند. |
| [~] | backup/restore/PITR و رجیستر عملیاتی. بکاپ فاز۳ و تست محلی runner/migration موجودند. | restore ایزوله با checksum، RPO ≤۲۴h و پس از فعال‌شدن PITR ≤۱۵min، RTO ≤۲h؛ آزمون مالک A/B و rollback طبق گیت‌های تاریخی. پایلوت/پذیرش نهایی و Hypercare مستقل از این ممیزی، SMTP و اتصال پیامک بانکی باز (Roadmap). |

### ترتیب اجرا و گیت بستن ممیزی

- [ ] P1 و P5 قرارداد معنایی روتر و قرارداد شش وضعیت را تثبیت کنند؛ هم‌زمان P2 مالک/نشست/SMTP را در محیط ایزوله آماده کند.
- [ ] P4 چرخه مشترک History و پاسخ ساختاریافته، cancel/retry/refresh، UI مشترک و رگرسیون متقابل را کامل کند. P3 ابتدا telemetry سپس rewrite، relevance/decomposition و citation gate را ببندد و پس از آن cache معنایی را بررسی کند.
- [ ] P6 با تأیید علمی، لحن و آموزش، نسخه پلکان و سیاست محتوا/لینک/سند و ترجیحات را در همان معماری کامل کند.
- [x] پیاده‌سازی P7-A و P7-B در `685d30a` ثبت شد.
- [ ] پذیرش عملیاتی P7 با همان SHA، مدل و دارایی واقعی، SMTP و ارزیابی لحن، امنیت، بار، بازیابی و تصمیم GPU در محیط مقصد. گیت‌های عملیاتی و پایلوت پیامک در [نقشهٔ راه](ROADMAP_FA.md) بازند.

در بستن هر بسته، وضعیت جدول‌های تطابق بر اساس آزمون جدید همان رفتار و همان مسیر به‌روز شود. موارد موکول به پذیرش علمی/عملیاتی با ثبت شاهد، تاریخ، محیط و SHA بسته می‌شوند. endpoint و منطق جدید طبق مرزهای فاز۴ در router/service مربوط طراحی می‌شوند؛ Worker فریز و auth فاز۳ و فایل فریز product_session_api.py در مرزهای مصوب می‌مانند.
