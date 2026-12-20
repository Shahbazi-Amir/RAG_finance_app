# راهنمای انتقال فاز ۴ به سرور AVX2

این مسیر برای انتقال از نسخهٔ فریز‌شدهٔ فاز ۳ به یک مقصد مستقل است. اتصال عمومی مقصد را پس از گذشت پیش‌پرواز، میگریشن و تست سلامت فعال کنید. دستورها از ریشهٔ مخزن و با همان محیط پایتون API اجرا می‌شوند.

## ۱. تثبیت نسخه‌ها و مقصد

- [ ] SHA و تگ نسخهٔ واقعاً در حال اجرا، نسخهٔ PostgreSQL، آخرین میگریشن فاز ۳ و نگاشت سرویس‌های وب، API، Worker، Keycloak و درگاه آروان را ثبت کنید. تگ مبنای پروژه `prompt-v21` است. برای بازگشت از SHA و آرتیفکت عملیاتی ثبت‌شده استفاده کنید.
- [ ] برای استقرار کامل، تگ بازبینی‌شدهٔ نامزد نهایی G5 یا SHA ثبت‌شدهٔ معادل آن را روی مقصد checkout کنید. نمونهٔ بررسی قبل از checkout:

  ```bash
  git rev-parse --verify "refs/tags/$REVIEWED_TAG^{commit}"
  git switch --detach "$REVIEWED_TAG"
  ```

  تگ‌های واقعی انتشار: `p4-slice1-router`، `p4-slice2-profile`، `p4-slice3-assessment`، `p4-slice4-ui-actions`، `p4-slice5-admin-hr`، `p4-slice6-domain-grounding`، `p4-slice7-eval-e2e`، `p4-slice8-release-pack`، `p4-slice9-turnkey-deploy`، `p4-slice10-assessment-packs`، `p4-slice11-specialist-review`، `p4-slice12-memar-financial-engine`، `p4-slice13-document-ingestion`. مرجع کامل SHA و شواهد هر برش در [کارنامهٔ برش‌ها](SLICE_LEDGER_01_TO_13.md) آمده است.

- [ ] پشتیبانی `AVX2` را در محیط اجرای واقعی Worker بررسی کنید. قابلیت قابل‌مشاهده داخل ماشین مجازی یا کانتینر ملاک است. ظرفیت دیسک، حافظه، ساعت همگام، دسترسی به منابع قفل‌شده و مالکیت credential mountها را هم بررسی کنید.
- [ ] محیط مقصد را با PostgreSQL 17 و مصنوعات قفل‌شدهٔ فاز ۳ آماده کنید. Worker، مجموعهٔ Qdrant، تنظیمات درگاه و نشست‌های Keycloak را از بسته‌های بازبینی‌شدهٔ عملیاتی منتقل کنید. از تغییر نسخهٔ موتور و داده هنگام مقایسهٔ قبل و بعد خودداری کنید.

## ۲. تهیهٔ نقطهٔ بازگشت

- [ ] از دیتابیس مبدأ با ابزار موجود PostgreSQL بکاپ بگیرید. یک بازیابی آزمایشی روی دیتابیس تازه انجام دهید و حضور اسکیمای `auth_l1`، `history_l1` و مجموعهٔ میگریشن‌های `001..017` را تأیید کنید. نقش‌ها و مالکیت‌ها پیش از restore باید با مقصد سازگار باشند.
- [ ] وضعیت محلی پاسخ‌های خصوصی، دادهٔ Keycloak، مواد اعتماد mTLS و آرتیفکت‌های نسخهٔ قبل را طبق فرایند پشتیبان‌گیری حفاظت‌شدهٔ سرویس ثبت کنید. گذرواژه، کلید و شناسهٔ نشست را در خروجی دستورات یا سند استقرار قرار ندهید.
- [ ] برای انتقال نهایی، نوشتن روی مبدأ را متوقف کنید، بکاپ نهایی بگیرید و روی مقصد تازه بازیابی کنید. مسیر ترافیک را در حالت نگه‌داری نگه دارید تا نویسنده‌های مستقل روی دو دیتابیس فعال نشوند.

## ۳. پیش‌پرواز و میگریشن

- [ ] ورودی‌های اتصال `PHASE4_MIGRATION_DSN`، `DB_APP_DSN` و `AUTH_REVOKER_DSN` را از مخزن اسرار به محیط کنترل‌شده تزریق کنید. اولی به نقش مالک میگریشن‌ها وصل می‌شود. نقش‌های اجرایی به‌ترتیب `history_app` و `auth_revoker` هستند.
- [ ] `ARVAN_GATEWAY_URL` و `ARVAN_GATEWAY_API_KEY` را از همان منبع سرویس تأمین کنید. اگر `CREDENTIALS_DIRECTORY` تنظیم است، پیش‌پرواز فایل `arvan-gateway` همان mount را بررسی می‌کند. `PHASE4_OIDC_ISSUER` و `PHASE4_OIDC_CLIENT_ID` به issuer و client واقعی Keycloak اشاره می‌کنند. برای بررسی تنظیمات امضاشده، `API_PRODUCT_PROOF_ISSUER`، `API_PRODUCT_PROOF_AUDIENCE`، `API_PRODUCT_PROOF_KID` و `API_PRODUCT_PROOF_PUBLIC_KEY_PATH` را مطابق مشخصات پروفایل مورد اعتماد تنظیم کنید. این ورودی‌ها برای راستی‌آزمایی‌اند. startup تولید همچنان باید پروفایل `PrivateStagingProfile` را از مسیر عملیاتی موجود نصب کند.
- [ ] تنظیم SMTP بومی Keycloak با `infra/phase4/keycloak_recovery.py --output /private/smtp.json` از محیط سرویس محافظت‌شده یا با `--credential-file /private/smtp-credential.json` از JSON مالک‌محور 0600 خارج مخزن تولید می‌شود. کلیدهای ورودی محیطی `PHASE4_SMTP_HOST`، `PHASE4_SMTP_FROM`، `PHASE4_SMTP_SECURITY` (starttls یا implicit_tls)، `PHASE4_SMTP_PORT` و زوج اختیاری نام کاربری/رمز SMTP هستند. فرمت فایل JSON شامل host، port، mode، sender، username، password است. خروجی تازه و 0600 است؛ آن را چاپ یا commit نکنید.
- [ ] برای بازیابی بومی، تصویر مشتق‌شده از Keycloak 26.8.2 را با Dockerfile در `infra/phase4/keycloak-recovery-provider/` بسازید و digest و آزمون کامپایل را ثبت کنید. دستور `--recovery-policy --output /private/recovery-policy.json` طرح فلو را با recovery غیرفعال می‌سازد. Authenticator فقط صلاحیت ایمیل را بررسی می‌کند؛ ایمیل، action token و تغییر رمز از مسیر بومی Keycloak اجرا می‌شوند. فلو و force-login را از Admin REST بازخوانی کنید. فعال‌سازی مقصد فقط پس از اثبات اجرای Mailpit/SMTP واقعی و اتصال ابطال نشست محصول مجاز است. حالت `--isolated-mailpit` تنها برای شبکهٔ CI است.
- [ ] پیش‌پرواز و سپس runner را اجرا کنید. در پیش‌پرواز، `ok` باید `true` باشد. اتصال واقعی و نقش مالک در runner بررسی می‌شود.

  ```bash
  python -m src.phase4.release.preflight
  python -m scripts.phase4.run_migrations
  ```

- [ ] runner با یک قفل تراکنشی، `018..041` را اعمال می‌کند و SHA-256 فایل‌ها را در `coach_release.migrations` ثبت می‌کند. وجود جدول‌های coach_l1 و سیاست‌های مورد انتظار runner، `ENABLE/FORCE RLS`، نقش `history_app` و نسخهٔ فعال ۱۵سؤالی قبل از commit بررسی می‌شود. اجرای مجدد روی نسخهٔ یکسان باید `applied: []` بدهد. خطای هش یا RLS را با حذف دفتر ثبت یا اجرای دستی فایل‌ها دور نزنید. خطای پیش از commit همهٔ تغییرات همان اجرا را برمی‌گرداند.

## ۴. تست سلامت و انتقال ترافیک

- [ ] API را با پروفایل خصوصی، اتصال‌های مورد تأیید DB، peer واقعی mTLS و حالت اجرایی `LIVE_DISPATCH` از startup موجود روشن کنید. وب را با همان نسخه بالا بیاورید. آماده‌بودن Worker، دسترسی واقعی درگاه آروان و اعتبار Keycloak را جداگانه بررسی کنید. پیش‌پرواز وجود و شکل تنظیمات را می‌سنجد و smoke کارت از مسیر محاسبهٔ قطعی عبور می‌کند.
- [ ] برای smoke خودکار سه حساب اختصاصی آزمون و نشست معتبر تهیه کنید: `member`، `admin` و `hr`. حساب HR به دو سازمان آزمایشی دسترسی داشته باشد. یکی باید زیر حد نصاب و دیگری در حد نصاب یا بالاتر باشد. نوشتن profile، draft و نتیجه، ایجاد اقدام و ارسال پیام روی حساب آزمون بخشی از smoke است. برای آزمون دوبارهٔ ثبت نهایی از عضو جدید استفاده کنید. اجرای مجدد با عضو قبلی نتیجهٔ از پیش ثبت‌شده را وارسی می‌کند.
- [ ] `PHASE4_SMOKE_URL` را روی origin HTTPS خصوصی API تنظیم کنید. `PHASE4_SMOKE_CA_FILE`، `PHASE4_SMOKE_CLIENT_CERT_FILE` و `PHASE4_SMOKE_CLIENT_KEY_FILE` برای mTLS هستند. `PHASE4_SMOKE_SIGNING_KEY_FILE`، `PHASE4_SMOKE_ISSUER`، `PHASE4_SMOKE_AUDIENCE` و `PHASE4_SMOKE_KID` باید همان هویت BFF مورد اعتماد باشند. `PHASE4_SMOKE_IDENTITIES_FILE` به فایل حفاظت‌شدهٔ هویت آزمون اشاره می‌کند. شیء هر نقش شامل `owner_id`، `session_ref`، `epoch` و `generation` است و در صورت نیاز محیط، `account_keys` مجاز نیز دارد. slug دو سازمان را در `PHASE4_SMOKE_SUPPRESSED_ORG` و `PHASE4_SMOKE_REPORT_ORG` بگذارید.

  ```bash
  python -m scripts.phase4.smoke_test
  ```

- [ ] خروجی `ok: true`، سه کارت چت و تأیید هر دو وضعیت HR را ثبت کنید. یک پرسش دانشی واقعی از مسیر وب هم بررسی کنید تا Worker، درگاه تولید و استنادها در مسیر کامل آزموده شوند. پس از تأیید، مسیر ورودی را به مقصد تغییر دهید و ورود، نرخ خطا و زمان پاسخ را پایش کنید.

چک‌های G5 با نقش `member`، حافظهٔ `GET /v1/profile/memory`، چهار سبد `GET /v1/coaching/roadmap`، وضعیت `GET /v1/coaching/checkin`، یک صفحه از `GET /v1/qa-bank` و سقف‌های `GET /v1/billing/plans` را بررسی می‌کنند. مسیر `POST /v1/coach/chat-actions/execute` با پیشنهاد ساختگی `record_checkin` اجرا می‌شود و باید `404 CHAT_ACTION_NOT_FOUND` بدهد. این گارد بدون ثبت چک‌این بررسی می‌شود؛ اجرای مجاز و replay در آزمون E2E پوشش دارند. بانک منتشرشده می‌تواند برای مقصد تازه خالی باشد.

## ۵. بازگشت فوری

1. در صورت شکست پیش‌پرواز، میگریشن یا smoke، مقصد را از مسیر عمومی خارج نگه دارید. اگر مسیر عوض شده، ابتدا نوشتن روی مقصد را متوقف کنید.
2. سرویس و proxy را با SHA، آرتیفکت و تنظیمات ثبت‌شدهٔ نسخهٔ قبل به مقصد قبلی برگردانید. قبل از بازکردن نوشتن، همهٔ سرویس‌ها را روی یک مرجع داده متمرکز کنید. اگر مقصد جدید پس از انتقال ترافیک دادهٔ واقعی گرفته، آن را حفظ کنید و پیش از بازکردن نوشتن روی مبدأ، وضعیت تطبیق یا بازیابی داده را تعیین کنید.
3. بازگشت سرویس را با smoke سازگار با نسخهٔ قبلی تأیید کنید. برای بازگشت عملیاتی، نگه‌داشتن دادهٔ فاز ۴ روی مقصد مستقل یا بازیابی بکاپ قبلی مسیر اصلی است. فایل‌های `.down.sql` جدول و داده را ممکن است حذف کنند. آن‌ها را فقط روی نسخهٔ پشتیبان یا مقصد ایزوله و با ترتیب معکوس بررسی کنید. اجرای دستی `.down.sql` دفتر ثبت runner را تغییر نمی‌دهد.

## ۶. راهنمای استقرار سریع زیر ۳۰ دقیقه (سرور یک‌روزه و تولید)

۳۰ دقیقه هدفِ عملیاتی برای سروری با ایمیج و دادهٔ آماده است. دانلود از رجیستری، بیلد اولیه و اندازهٔ بکاپ می‌توانند زمان را افزایش دهند. برنامه شامل یک سرور Ubuntu یا Debian با Python 3، دسترسی مدیر و Docker محلی است. پیش‌نمایش به ۳ GiB رم و ۱۲ GiB فضای آزاد نیاز دارد. تولید با Worker به AVX2، ۸ GiB رم و ۳۰ GiB فضای آزاد نیاز دارد.

### انتقال نسخه و اجرای فرمان

1. پس از انتشار تگ بازبینی‌شدهٔ نامزد G5، روی ماشین مبدأ بسته را از همان تگ بسازید. اسکریپت فقط فایل‌های لازمِ نسخهٔ ثبت‌شده را می‌آورد و مقادیر محلی را وارد بسته نمی‌کند.

   ```bash
   scripts/phase4/build_transfer_bundle.sh --ref "$REVIEWED_TAG" --output phase4-release.tar.gz
   scp phase4-release.tar.gz ops@SERVER:/path/to/transfer/
   ```

2. در مقصد در پوشهٔ تازه بسته را باز کنید و صحت همهٔ فایل‌ها را بسنجید. سپس از قالب، فایل تنظیمات خارجی بسازید.

   ```bash
   tar -xzf /path/to/transfer/phase4-release.tar.gz
   sha256sum -c SHA256SUMS
   cp infra/phase4/.env.phase4.example /path/to/phase4.env
   scripts/phase4/bootstrap_server.sh --env-file /path/to/phase4.env --dry-run
   ```

3. مقدارهای حالت را طبق بندهای زیر کامل کنید. از `--skip-docker-install` روی میزبان دارای Docker استفاده کنید. در اجرای واقعی، اسکریپت Docker و Compose v2 را روی Ubuntu/Debian در صورت نیاز آماده می‌کند، با `up --build --wait` منتظر سلامت سرویس‌ها می‌ماند، سپس میگریشن و smoke را اجرا می‌کند. مسیر عمومی با وضعیت ۵۰۳ بسته می‌ماند تا smoke موفق شود.

   ```bash
   sudo scripts/phase4/bootstrap_server.sh --env-file /path/to/phase4.env
   # در مقصد تازه‌ای که باید بکاپ را بازیابی کند
   sudo scripts/phase4/bootstrap_server.sh --env-file /path/to/phase4.env --backup-dir /path/to/frozen-backup
   ```

### سرور یک‌روزه روی IP

- `DEPLOY_MODE=ip_test` و `P4_DB_NAME=phase4_ephemeral` را نگه دارید. `SERVER_HOST` را IP واقعی IPv4، `IP_TEST_ALLOW_CIDR` را IP یا شبکهٔ محدود اپراتور و `P4_PROJECT` و `P4_STATE_DIR` را مختص این تست تنظیم کنید. پورت ۸۰ را در فایروال هم به همان شبکه محدود کنید.
- آدرس چاپ‌شدهٔ `http://IP` را باز کنید و یکی از هویت‌های ساختگی را برگزینید. پیش‌نمایش از روترها، دیتابیس و پنل‌های مالی مشترک و کارت‌های قطعی استفاده می‌کند. نشست و ورود واقعی Keycloak و Worker فریز‌شده در این تجربهٔ مرورگر فعال نیستند. هیچ حساب واقعی یا بکاپ تولیدی را در محیط HTTP آزمایشی وارد نکنید.
- اسکریپت `scripts/phase4/seed_ephemeral_test_data.py` هفت هویت اولیه (`admin`، `hr` و `member-1..5`) و یک مالک جداگانهٔ `phase4-preview-specialist` با نقش `specialist` در سازمان `preview-specialist` می‌سازد؛ همچنین پنج پروندهٔ مالی و آزمون ثبت‌شده و دو گروه HR برای آزمایش هر دو سوی حد نصاب می‌سازد. روی اجرای مجدد، رکوردهای قبلی حفظ می‌شوند. پس از پایان، فرمان زیر فقط پروژهٔ علامت‌خوردهٔ `ip_test` و داده‌های محلی‌اش را پاک می‌کند.

  ```bash
  sudo scripts/phase4/teardown_server.sh --env-file /path/to/phase4.env --confirm-destroy
  ```

### تولید روی دامنه

- `DEPLOY_MODE=production`، دامنهٔ واقعی، نام دیتابیس کاربردی و مسیر وضعیت مستقل را تنظیم کنید. DNS و گواهی عمومی معتبر باید برای دامنه آماده باشند. مسیر BFF روی HTTPS باقی می‌ماند و `/v1/` عمومی به فهرست مجاز BFF هدایت می‌شود. درگاه خصوصی mTLS و داده‌سرویس‌ها پورت عمومی ندارند.
- در `P4_RUNTIME_DIR` آرتیفکت‌های بازبینی‌شدهٔ فاز ۳ را قرار دهید. پوشه‌های `api/`، `oidc/` و `web/` پروفایل‌های خصوصی و فایل‌های مورد ارجاع آن‌ها را نگه می‌دارند و داخل کانتینر به‌ترتیب در `/run/p4-api`، `/run/p4-oidc` و `/run/p4-web` دیده می‌شوند. API و OIDC به‌ترتیب روی loopback پورت‌های ۱۸۴۴۳ و ۱۸۴۴۴ گوش می‌دهند. UID API و OIDC برابر ۱۱۰۰۱ و UID وب ۱۱۰۰۳ است. نمونهٔ اتصال سرویس‌ها در [راهنمای موجود فاز ۳](../../infra/arvan-staging/ROLLOUT.md) آمده است.
- `public-tls/{fullchain.pem,privkey.pem}`، `postgres-tls/{server.crt,server.key,ca.crt}` با SAN داخلی `postgres`، گذرواژه‌های `database/{postgres-password,keycloak-password}`، فایل `migration/migration.dsn` و `smoke/environment.json` را از مخزن اسرار آماده کنید. فایل JSON اخیر نگاشت ورودی‌های smoke در بند ۴ را دارد و باید به origin خصوصی `https://127.0.0.1:18443` و مسیرهای قابل‌خواندن در `/run/p4-smoke` اشاره کند. کلید و گواهی mTLS آزمون readiness را در `api/` و `oidc/` با نام‌های `health-ca.crt`، `health-client.crt` و `health-client.key` قرار دهید.
- `worker/` شامل `repo/`، `artifacts/`، `hf/`، `.venv-onnx-probe/` و `.python/` است. ایمیج قفل‌شدهٔ `P4_WORKER_IMAGE` باید از آرتیفکت تأییدشده بارگذاری شود. مسیر `api/engine.py` باید نسخهٔ قفل‌شده و `api/arvan-gateway` credential همان درگاه باشد. ایمیج کنترل‌شدهٔ Worker یا پروفایل اعتماد از فایل‌های نمونه تولید نمی‌شود.
- مقصد تازهٔ تولید به بکاپِ دارای خط‌مبنای کامل ۰۱۷ نیاز دارد. قالب دایرکتوری معتبر شامل `bundle.json` با `{"mode":"production"}`، `roles.sql` بازبینی‌شدهٔ نقش‌ها، `product.dump` و `keycloak.dump` از نوع custom، `qdrant.tar` از ریشهٔ والیوم، `sqlite.tar` از SQLite سازگار، `images/*.tar` در صورت نیاز و `SHA256SUMS` برای تمام فایل‌هاست. فایل نقش‌ها باید برای خوشهٔ تازه تهیه شود و نقش‌های اولیهٔ خود PostgreSQL را دوباره ایجاد نکند. بکاپ مجاز برای حالت یک‌روزه فقط دادهٔ ساختگی و `"mode":"ip_test"` دارد.
- پس از چاپ آدرس تولید، ورود واقعی و یک درخواست دانشی با استناد را جداگانه بررسی کنید. اگر مقصد آماده نشد، [گام‌های بازگشت](#۵-بازگشت-فوری) را اجرا کنید. در بازیابی نیمه‌تمام، نشانگر بازیابی برای بازرسی نگه داشته می‌شود.

## خوانش زندهٔ غنی‌سازی و کش هیبریدی (G4)

روی مقصد آزمایشی، مدیر PostgreSQL می‌تواند نقش اختصاصی خوانش را پس از میگریشن‌های موجود ایجاد کند. این آماده‌سازی عملیاتی به مسیر میگریشن اضافه نشده است. اعتبارنامهٔ مستقل را در `PHASE4_ENRICHMENT_READ_DSN` از مسیر خصوصی تنظیمات API تزریق کنید. از DSN مالک میگریشن یا نقش ادمین برای خوانش زنده استفاده نکنید.

```sql
CREATE ROLE phase4_enrichment_reader LOGIN NOSUPERUSER NOBYPASSRLS;
GRANT USAGE ON SCHEMA coach_l1 TO phase4_enrichment_reader;
GRANT SELECT (id, kind, question, content, source_title, credit_role, status, revision,
              published_at, sync_status, synced_revision)
    ON coach_l1.enrichment_drafts TO phase4_enrichment_reader;
CREATE POLICY enrichment_live_read ON coach_l1.enrichment_drafts
    FOR SELECT TO phase4_enrichment_reader USING (status = 'published');
```

ابتدا smoke بانک منتشرشده را برای دسترسی عضو اجرا کنید. سپس در پذیرش مقصد، شاخهٔ بازیابی زنده را با یک انتشار همگام‌شده و rollback همان انتشار وارسی کنید. جست‌وجو در کالکشن مستقل تنها واژگان عمومی مالی را می‌فرستد. پاسخ به متن PostgreSQL با وضعیت `published`، `synced` و revision همسان متکی است. نبود تنظیم یا اختلال در خوانش، بازیابی Frozen V4 را حفظ می‌کند. لاگ `PHASE4_KNOWLEDGE` نشان می‌دهد کش استفاده شده، Worker کنار گذاشته شده، شخصی‌سازی اعمال شده و چه نسخه‌ای از غنی‌سازی مبنا بوده است. متن پرسش یا خلاصهٔ خصوصی در این رخداد ثبت نمی‌شود. آزمون انتشار، rollback و ازکارافتادن ایندکس را پیش از پذیرش مقصد اجرا کنید.

## ۷. ذخیرهٔ خصوصی اسناد و Vision اختیاری (برش ۱۳)

- `PHASE4_UPLOADS_DIR` به‌صورت پیش‌فرض `/var/lib/ragfinance/uploads` است؛ Compose والیوم نام‌دار `uploads` را دقیقاً روی همین مسیر API سوار می‌کند. مسیر باید برای UID/GID برابر `11001:11001` قابل نوشتن باشد. تغییر متغیر به‌تنهایی mount را جابه‌جا نمی‌کند؛ مسیر انتخابی باید در فضای پایدارِ mountشده باشد. فایل‌های خصوصی را همراه دیتابیس پشتیبان‌گیری و در بازیابی آزمایشی تطبیق دهید؛ بستهٔ بکاپ قدیمی به‌تنهایی تضمین پشتیبان اسناد نیست.
- تنظیمات اختیاری: `PHASE4_VISION_ENABLED=false`، `PHASE4_VISION_API_URL` (HTTPS)، `PHASE4_VISION_MODEL` و `PHASE4_VISION_API_KEY` یا `PHASE4_VISION_API_KEY_FILE`. Compose مسیر فایل کلید را `/run/p4-vision/api-key` از `${P4_STATE_DIR}/vision` می‌خواند. کلید را خارج از مخزن و لاگ نگه دارید. فعال‌سازی علاوه بر محیط، به تنظیم ادمین `vision_extraction_enabled` نیاز دارد.
- تنظیمات اختیاری غنی‌سازی در محیط runtime API شامل `PHASE4_ENRICHMENT_LLM_URL`، `PHASE4_ENRICHMENT_LLM_KEY` و `PHASE4_ENRICHMENT_LLM_MODEL` است. `PHASE4_ENRICHMENT_LLM_TIMEOUT` پیش‌فرض ۱۵ ثانیه دارد. URL باید مسیر کامل OpenAI-compatible باشد. در حالت تنظیم‌نشده، تولید پیش‌نویس به حالت آفلاین برمی‌گردد و خطای مدل به‌صورت کد امن نمایش داده می‌شود.
- ایندکس غنی‌سازی با `PHASE4_ENRICHMENT_QDRANT_URL`، `PHASE4_ENRICHMENT_COLLECTION` (نام با پیشوند اجباری `phase4_enrichment_`)، `PHASE4_ENRICHMENT_QDRANT_KEY` اختیاری و `PHASE4_ENRICHMENT_QDRANT_TIMEOUT` (پیش‌فرض ۱۰ ثانیه) تنظیم می‌شود. کالکشن خصوصی مستقل با بردار sparse واژگانی ساخته/بررسی می‌شود. دادهٔ واردشده باید محتوای عمومی تأییدشدهٔ علمی باشد. شناسه‌های مالک و متن خام چت منتقل نمی‌شوند.
- بعد از commit انتشار یا rollback، ادمین وضعیت را با `GET /v1/admin/enrichment/index-sync` می‌بیند و با `POST /v1/admin/enrichment/drafts/{id}/sync` اجرا می‌کند. اپراتور مجاز نیز با DSN خصوصی و مالک ادمین، `python scripts/phase4/sync_enrichment_index.py --owner ADMIN_OWNER_ID` را اجرا می‌کند. برای همگام‌سازی موردی/تکرار، `--item UUID` را اضافه کند. وضعیت `sync_failed` قابل تکرار است. بانک سؤالات با rollback فوراً حذف می‌شود و حذف فیزیکی Qdrant با sync تأیید می‌شود. کالکشن مستقل خصوصی می‌ماند. دیسپچر G4 قبل از استفاده از هر قطعه وضعیت انتشار و همگام‌سازی را در PostgreSQL بررسی می‌کند. کالکشن Frozen V4 مستقل است و پذیرش Qdrant مقصد باز است.
- برای صوت مشاوره، `PHASE4_CONSULTATION_AUDIO_DIR` را به دایرکتوری مطلق و خصوصی خارج مخزن با مجوز `0700` و دسترسی سرویس API متصل کنید. آماده‌سازی فضای پایدار در مقصد ضروری است.
- پرداخت از `PHASE4_PAYMENT_PROVIDER=zarinpal` و `PHASE4_PAYMENT_MODE=offline_sandbox|zarinpal_sandbox|zarinpal_production` استفاده می‌کند. در نبود مرچنت‌کد و حالت صریح، پیش‌فرض آفلاین است. برای دو حالت زرین‌پال، `PHASE4_PAYMENT_MERCHANT_CODE`، `PHASE4_PAYMENT_CALLBACK_URL` معتبر HTTPS و `PHASE4_PAYMENT_TIMEOUT` (پیش‌فرض ۱۰ ثانیه) را از محیط runtime تأمین کنید. بدون حالت صریح، وجود مرچنت‌کد حالت تولید را انتخاب می‌کند؛ در محیط آزمون حالت را صریحاً تعیین کنید.
- مبلغ سفارش به تومان صحیح است و درخواست زرین‌پال با `currency=IRT` و همان مبلغ در تأیید ارسال می‌شود. مقصد callback باید پس از بازگشت کاربر، شناسهٔ سفارش، Authority و Status را در مسیر امضاشدهٔ `POST /v1/billing/payments/{order_id}/callback` به شکل `authority` و `Status` تحویل دهد. اتصال واقعی صفحهٔ بازگشت، مرچنت آزمایشی و پذیرش مقصد هنوز موردنیاز است. سفارش درگاه قدیمی با برچسب legacy_gateway حفظ می‌شود و نیازمند تطبیق عملیاتی پیش از تأیید است.
- میگریشن ۰۳۸ منشأ برآورد توکن و ارائه‌دهندهٔ سفارش را در جداول دارای RLS ثبت می‌کند. کنتور پس از دریافت پاسخ موفق مدل، حتی در خروجی نامعتبر، به‌روز می‌شود؛ هزینهٔ واقعی یک تماس می‌تواند از باقیماندهٔ سهمیه بیشتر شود و تماس بعدی مسدود می‌شود.
- اکسل/CSV قطعی پردازش می‌شوند؛ PDF ابتدا استخراج متن محلی را امتحان می‌کند. تصویر یا PDF فاقد متن قابل‌استخراج، با Vision خاموش یا اعتبارنامهٔ ناقص، `manual_fallback` با دادهٔ خالی و هشدار می‌گیرد. خطای Vision نیز به همین مسیر امن می‌رود. کاربر مقادیر را دستی اصلاح می‌کند یا ارجاع متخصص می‌دهد؛ هیچ عدد مفقودی حدس زده نمی‌شود. نتیجهٔ Vision نیز تأییدنشده است و باید با اصل سند تطبیق داده شود.
- Stage فقط سند و پیش‌نویس می‌سازد؛ ثبت مالی تا Confirm مالک انجام نمی‌شود. تصاویر پیش از ذخیره از متادیتا پاک می‌شوند. دادهٔ خصوصی اسناد نباید به Qdrant یا کش عمومی منتقل شود.

## ۸. چک‌لیست زندهٔ تکمیلی برش‌های ۱۰ تا ۱۳

این موارد تکمیل smoke سه‌نقشی هستند و ادعای پوشش خودکار در `smoke_test.py` ندارند.

- [ ] با کاربر آزمون، `memar_wheel_24` را باز کنید؛ ۲۴ سؤال، ذخیرهٔ draft، ثبت نهایی و رادار را بررسی کنید. مسیر بدون `pack_code` همچنان `quick_15` است.
- [ ] با ادمین، ایجاد/ورود JSON، ویرایش، اعتبارسنجی، انتشار، export و archive بسته را آزمایش کنید؛ تغییر نسخهٔ منتشرشده نباید تاریخچه را بازنویسی کند. بستهٔ ناقص ریسک منتشر نشود.
- [ ] با `specialist`، ارجاع کاربر، فهرست ناشناس با `case_code`، claim و ثبت تصمیم را بسنجید؛ نمایش تماس فقط با رضایت همان پرونده و لغو آن آزموده شود. کاربر عادی نباید به صف متخصص دسترسی داشته باشد.
- [ ] موتور سه صندوق، ترازنامه/ثروت خالص، نیاز و خواسته و تبدیل کاربرگ به اقدام را با اعداد معلوم و محاسبهٔ دستی مقایسه کنید.
- [ ] اکسل ساختگی را Stage کنید؛ پیش‌نمایش و واحد پول را اصلاح کنید و نبود تغییر پروفایل پیش از Confirm را ببینید. پس از Confirm فقط یک ثبت ایجاد شود؛ تأیید مجدد و دسترسی مالک دوم را بررسی کنید. تصویر با Vision خاموش باید مسیر دستی بدهد.

## ۹. دو مسیر اجرای کم‌هزینه

### الف) macOS پیش از تهیهٔ سرور

با محیط‌های Python و Node موجود و PostgreSQL موقتِ مستقل شروع کنید؛ نصب کتابخانه یا اجرای bootstrap لینوکسی روی macOS لازم نیست. از دادهٔ ساختگی و مسیر موقت آپلود استفاده کنید. دستورهای زیر از ریشهٔ مخزن‌اند؛ تست‌های دیتابیس به اتصال/فیکسچرهای تعریف‌شده در فایل‌های تست نیاز دارند و نبود آن‌ها نباید موفقیت کامل تلقی شود.

```bash
python -m pytest tests/phase4
node --experimental-strip-types --test tests/phase4/test_slice4_web.mjs tests/phase4/test_slice7_web.mjs
npm --prefix apps/web test
npm --prefix apps/web run build
```

در صورت وجود Docker Desktop، Compose را با env آزمایشی خارجی render و اعتبارسنجی کنید؛ bootstrap فقط Ubuntu/Debian را هدف می‌گیرد. برای مشاهدهٔ UI، مسیر `ip_test` با هویت ساختگی مناسب است؛ ورود واقعی و Worker با آن اثبات نمی‌شود. محدودیت AVX2 محیط macOS/ماشین مجازی را با سلامت محاسبه‌گرهای بدون Worker اشتباه نگیرید.

### ب) اجرای موازی روی آروان فعلی

یک checkout و `P4_PROJECT`، `P4_STATE_DIR`، دیتابیس و origin مستقل برای فاز ۴ بسازید؛ از دادهٔ ساختگی آغاز کنید. Compose فعلی پورت‌های عمومی ۸۰/۴۴۳ و loopback ۱۸۴۴۳/۱۸۴۴۴ و شبکهٔ ثابت دارد؛ پیش از اجرا برخورد با سرویس فاز ۳ را بررسی کنید. هم‌زیستی روی همان میزبان نیازمند نگاشت پورت آزاد و بازبینی شبکه در پیکربندی استقرار مستقل است؛ اجرای بی‌تغییر Compose تضمین هم‌زیستی نیست. proxy، volume، Keycloak و دیتابیس زندهٔ فاز ۳ را جایگزین نکنید.

ابتدا `ip_test` محدود به IP اپراتور و بدون Worker را برای آزمون مالی/UI اجرا کنید. سرور فعلی طبق Brief فاقد AVX2 است؛ مسیر کامل تولید Worker همچنان گیت AVX2 را دارد و نباید با خاموش‌کردن پیش‌پرواز دور زده شود. RAM/دیسک آزاد را پیش از پشتهٔ دوم بسنجید. پس از تأیید محلی، smoke و بازیابی بکاپ مستقل را روی میزبان Docker اجرا کنید؛ انتقال ترافیک تولید مرحله‌ای جدا با نقطهٔ بازگشت بخش ۵ است.

## پیکربندی آزمایشی API مستقل برش E

ورودی ASGI مستقل `apps.api.standalone:app` است. برای فعال‌سازی Bearer، مقادیر `PHASE4_OIDC_ISSUER`، `PHASE4_OIDC_AUDIENCE` و `PHASE4_OIDC_JWKS_URL` را در محیط اجرا تنظیم کنید. اتصال نگاشت هویت با `AUTH_MAPPER_DSN` و نقش auth_mapper و اتصال داده با `DB_APP_DSN` و نقش history_app انجام می‌شود. `PHASE4_CORS_ALLOWED_ORIGINS` فهرست Originهای کامل جداشده با ویرگول است و پیش‌فرض خالی دارد. پوشش Schema پاسخ موفق ۱۰۶ از ۱۰۶ عملیات در E2 تأیید محلی شد. پذیرش عملیاتی و اتصال UI مقصد باز است.


## ۱۰. هم‌ترازی انتشار نهایی G5 و ابزارهای عملیات

- قالب `.env.phase4.example` باید بیرون مخزن با مقادیر واقعی و دسترسی محدود نگهداری شود. `deploy_config env` فقط تنظیمات لازم غیرمحرمانهٔ bootstrap را خروجی می‌دهد. در `prepare` تنظیمات اختیاری API در `${P4_STATE_DIR}/api-integrations.env` با مجوز `0600` و فرمت raw برای Compose نوشته می‌شوند و SMTP در `${P4_STATE_DIR}/smtp.json` به‌صورت خصوصی render می‌شود. کلید SMTP وارد محیط API نمی‌شود. فایل SMTP فقط transport را مشخص می‌کند و بازیابی را فعال نمی‌کند.
- تنظیمات پرداخت و غنی‌سازی، مدل دوم، Bearer/CORS و SMTP بخش‌های اختیاری قالب هستند. در `ip_test` می‌توان همهٔ اعتبارنامه‌ها را خالی گذاشت و `PHASE4_PAYMENT_MODE=offline_sandbox` را حفظ کرد. مقادیر زمان‌انتظار `PHASE4_PAYMENT_TIMEOUT`، `PHASE4_ENRICHMENT_QDRANT_TIMEOUT` و `PHASE4_ENRICHMENT_LLM_TIMEOUT` به ثانیه و بین صفر (غیرشامل) و ۶۰ هستند. `PHASE4_CONSULTATION_AUDIO_DIR=/var/lib/ragfinance/consultation-audio` مسیر اختصاصی mount در Compose است و `${P4_STATE_DIR}/consultation-audio` با مجوز خصوصی به API متصل می‌شود. آن را همراه آپلودها و دیتابیس پشتیبان‌گیری و در restore آزمایشی بررسی کنید.
- برای API مستقل، `DB_APP_DSN` و `AUTH_MAPPER_DSN` به نقش‌های `history_app` و `auth_mapper` اشاره می‌کنند. تنظیمات OIDC و CORS باید در همان پردازش تزریق شود. اجرای محلی: `python scripts/phase4/run_standalone_local.py --print-dev-token` روی پایگاه loopback میگریت‌شده. راهنمای UI در [قرارداد فارسی](FRONTEND_API_CONTRACT_FA.md) قرار دارد. راه‌اندازی مستقل روی مقصد به reverse proxy HTTPS و IdP مقصد نیاز دارد.
- بستهٔ انتقال از تگ بازبینی‌شده شامل میگریشن‌های `018..041`، API مستقل و مدل‌های Pydantic، OpenAPI، سه ابزار CLI، قالب‌های آزمون و منبع provider بازیابی Keycloak است. `verify_pack` وجود اعضای اجباری، هش همهٔ اعضای manifest و درخت استخراج‌شده را وارسی می‌کند. فایل‌های محلی و اسرار در بسته مجاز نیستند. تگ پیشنهادی `p4-backend-complete` پس از بازبینی و ثبت مالک، مرجع ساخت بسته است. مبنای G5-A برابر `857109d` است.

```bash
python scripts/phase4/export_openapi.py
python scripts/phase4/sync_enrichment_index.py --owner "$ADMIN_OWNER_ID"
python scripts/phase4/import_assessment_packs.py --input assessments.json --actor-owner-id "$ADMIN_OWNER_ID" --dry-run --report-json report.json
# پس از بررسی گزارش: --apply، و برای محتوای تأییدشده --publish
```

ابزار OpenAPI آفلاین است و باید بدون drift باشد. دو ابزار دیگر به DSN خصوصی و مالک ادمین واقعی در `coach_l1` نیاز دارند. برای تک‌مورد sync از `--item UUID` استفاده کنید. در F1 ورود تکراری همسان نسخهٔ جدید نمی‌سازد و بستهٔ ناقص draft می‌ماند. پس از تهیهٔ تگ و checkout تمیز همان SHA، Acceptance Runner ابتدا کل رگرسیون backend را با PostgreSQL 17 واقعی (۴۸ تست مدل از این مرحله deselect می‌شوند) و سپس ۴۸ تست مدل واقعی و دو تست دارایی پین‌شده را اجرا می‌کند. گزارش ردشده یا skip در گیت پذیرش مقصد مانع ادامه است. جزئیات ورودی‌های کارفرما و گیت‌های باقی‌مانده در [سند تحویل G5](PHASE4_BACKEND_FINAL_HANDOFF_FA.md) آمده‌اند.
