## ۱. روشن و خاموش کردن فلگ‌های UI

فرمان‌ها را پس از اتصال با `ssh rag-finance-arvan` اجرا کنید. فایل `/etc/rag-arvan-candidate/web-ui.env` از طریق `/etc/systemd/system/rag-arvan-web.service.d/20-ui-runtime.conf` به سرویس وب متصل است. مقادیر زیر در ۱۷ دسامبر ۲۰۲۶ تأیید شدند.

```dotenv
UI_SHOW_RESPONSE_CITATIONS=false
UI_SHOW_RESPONSE_DURATION=false
UI_WAITING_STAGE_SECONDS=0,6,16,30
```

خط فلگ دلخواه را اجرا کنید. برای خاموش‌کردن، در همان خط `true` را به `false` عوض کنید. کلید انتظار چهار آستانهٔ عددی می‌گیرد. پس از ویرایش یک ری‌استارت وب، بدون بیلد، کافی است.

```bash
sudo sed -i 's/^UI_SHOW_RESPONSE_CITATIONS=.*/UI_SHOW_RESPONSE_CITATIONS=true/' /etc/rag-arvan-candidate/web-ui.env
sudo sed -i 's/^UI_SHOW_RESPONSE_DURATION=.*/UI_SHOW_RESPONSE_DURATION=true/' /etc/rag-arvan-candidate/web-ui.env
sudo systemctl restart rag-arvan-web.service
```

## ۲. پچ‌های زنده و بازگشت

**پیام انتظار چهارمرحله‌ای** — بازگشت به ثانیه‌شمار قدیمی با دو بکاپ سادهٔ `.bak` و بکاپ صفحهٔ تاریخچه از پیش از فلگ‌ها. این بازگشت فلگ‌های زمان اجرای بیلد وب را هم کنار می‌گذارد.

```bash
cd /opt/rag-finance-staging/phase3/arvan-candidate/apps/web &&
sudo cp -a -- src/ui/product-chat.tsx.bak src/ui/product-chat.tsx &&
sudo cp -a -- src/ui/response-display.ts.bak src/ui/response-display.ts &&
sudo cp -a -- app/history/page.tsx.20261217T164142Z.bak app/history/page.tsx &&
sudo -u rag-arvan-web env PATH="/opt/rag-finance-staging/phase3/tools/bin:$PATH" node node_modules/next/dist/bin/next build &&
sudo systemctl restart rag-arvan-web.service
```

**فلگ‌های UI و زمان‌بندی قابل تنظیم** — بازگشت به بیلد چهارمرحله‌ای قبلی با بکاپ‌های زمان‌دار، سپس بیلد و ری‌استارت وب.

```bash
cd /opt/rag-finance-staging/phase3/arvan-candidate/apps/web &&
sudo cp -a -- src/ui/product-chat.tsx.20261217T164142Z.bak src/ui/product-chat.tsx &&
sudo cp -a -- src/ui/response-display.ts.20261217T164142Z.bak src/ui/response-display.ts &&
sudo cp -a -- app/history/page.tsx.20261217T164142Z.bak app/history/page.tsx &&
sudo -u rag-arvan-web env PATH="/opt/rag-finance-staging/phase3/tools/bin:$PATH" node node_modules/next/dist/bin/next build &&
sudo systemctl restart rag-arvan-web.service
```

برای بازگشت فقط از اتصال env، drop-in را غیرفعال کنید و systemd را دوباره بار کنید. بکاپ واحد اصلی `/etc/systemd/system/rag-arvan-web.service.20261217T172150Z.bak` است.

```bash
drop=/etc/systemd/system/rag-arvan-web.service.d/20-ui-runtime.conf
sudo mv -- "$drop" "$drop.disabled" &&
sudo systemctl daemon-reload &&
sudo systemctl restart rag-arvan-web.service
```

**پرامپت روتر BUG-21** — بازگرداندن پرامپت قبلی و ری‌استارت API.

```bash
cd /opt/rag-finance-staging/phase3/arvan-candidate/src/phase3/rag_runtime &&
sudo cp -a -- arvan_live_dispatch.py.20261217T172053Z.bak arvan_live_dispatch.py &&
sudo systemctl restart rag-arvan-api.service
```

**تقویت گیت و پرامپت روتر** — بازگشت به پچ قبلی BUG-21.

```bash
cd /opt/rag-finance-staging/phase3/arvan-candidate/src/phase3/rag_runtime &&
sudo cp -a -- arvan_live_dispatch.py.20261217T174756Z.bak arvan_live_dispatch.py &&
sudo systemctl restart rag-arvan-api.service
```

**متن NO_ANSWER** — بازگشت هم‌زمان فایل منبع و بیلد قبلی وب بدون بیلد دوباره.

```bash
cd /opt/rag-finance-staging/phase3/arvan-candidate/apps/web &&
test -f .next.20261217T174846Z.bak/BUILD_ID &&
sudo cp -a -- src/ui/answer-visibility.ts.20261217T174846Z.bak src/ui/answer-visibility.ts &&
saved=$(sudo mktemp -d "$PWD/.next-no-answer-rollback.XXXXXX") &&
sudo mv -- .next "$saved/" &&
sudo mv -- .next.20261217T174846Z.bak .next &&
sudo systemctl restart rag-arvan-web.service
```

**حفظ تاریخچه هنگام قطع اتصال** — بازگشت فایل چت و بیلد قبلی وب بدون بیلد دوباره.

```bash
cd /opt/rag-finance-staging/phase3/arvan-candidate/apps/web &&
test -r src/ui/product-chat.tsx.20261217T182647Z.bak &&
test -f .next.20261217T182647Z.bak/BUILD_ID &&
saved=$(sudo mktemp -d "$PWD/.next-chat-connection-rollback.XXXXXX") &&
sudo cp -a -- src/ui/product-chat.tsx.20261217T182647Z.bak src/ui/product-chat.tsx &&
sudo mv -- .next "$saved/" &&
sudo mv -- .next.20261217T182647Z.bak .next &&
sudo systemctl restart rag-arvan-web.service
```

## ۳. سلامت سرویس‌ها و لاگ زنده

```bash
systemctl is-active rag-arvan-web.service rag-arvan-api.service
curl -fsS -o /dev/null -w 'loopback HTTP %{http_code}\n' http://127.0.0.1:3000/api/product-capabilities
curl -fsS -o /dev/null -w 'public HTTP %{http_code}\n' https://ragfinance.ir/api/product-capabilities
sudo journalctl -u rag-arvan-web.service -u rag-arvan-api.service -n 50 -f
```

وب باید `200` بدهد. برای بررسی مستقیم API خصوصی با گواهی موجود BFF، پاسخ مورد انتظار به درخواست بدون امضا `401` است.

```bash
sudo python3 - "$(systemctl show -p MainPID --value rag-arvan-web.service)" <<'PY'
import json, ssl, sys, urllib.error, urllib.request
from pathlib import Path

env = dict(item.split(b'=', 1) for item in Path(f'/proc/{sys.argv[1]}/environ').read_bytes().split(b'\0') if b'=' in item)
config = json.loads(Path(env[b'AUTH_STAGING_CONFIG_FILE'].decode()).read_text())
tls = ssl.create_default_context(cafile=config['tls_ca_file'])
tls.load_cert_chain(config['tls_client_cert_file'], config['tls_client_key_file'])
try:
    with urllib.request.urlopen(config['product_origin'] + '/v1/conversations', context=tls, timeout=6) as result:
        raise SystemExit(f'Unexpected HTTP {result.status}')
except urllib.error.HTTPError as error:
    print(f'API mTLS HTTP {error.code}')
    sys.exit(0 if error.code == 401 else 1)
PY
```

## ۴. وضعیت متن NO_ANSWER

متن «برای این پرسش در منابع فعلی پاسخ مستندی پیدا نشد.» در بیلد زنده فعال است. تغییر بعدی متن در `apps/web/src/ui/answer-visibility.ts` به بیلد و ری‌استارت وب نیاز دارد.
