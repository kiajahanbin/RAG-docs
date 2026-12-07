# راهنمای قابلیت‌های زیرساختی محلی

## اجرای امن محلی

`scripts/start-local.ps1` پایگاه را آماده، نقش‌های محدود را ایجاد، migrationها را اعمال و مجوز جدول‌های جدید را تنظیم می‌کند. وب با `danasand_runtime` و پردازشگر با `danasand_worker` اجرا می‌شوند. هیچ‌یک superuser یا BYPASSRLS نیستند. نقش migration برای عملیات مدیریتی محلی است؛ آن را در وب استفاده نکنید.

```powershell
docker compose run --rm migration python manage.py bootstrap_admin
docker compose run --rm migration python manage.py probe_provider
```

## عضویت کاربران

در پنل supervisor، کنار هر کاربر «عضویت در سازمان‌ها» را باز کنید. سازمان را انتخاب و «نمایش نقش‌ها» را بزنید؛ نقش، سطح دسترسی و وضعیت همان عضویت را ذخیره کنید. افزودن سازمان دیگر عضویت قبلی را حذف نمی‌کند. برای لغو عضویت دارای منابع، مالک جایگزین لازم است.

## جست‌وجوی معنایی

مدل منتخب و آزمایش‌شده `text-embedding-3-small` است. large نیز در فهرست مجاز قرار دارد؛ تغییر مدل نیازمند نمایه‌سازی دوباره است. مدل‌های Cohere معرفی‌شده reranker هستند؛ این نسخه از ادغام رتبه‌های واژگانی و معنایی استفاده می‌کند و reranker ندارد.

```dotenv
SEMANTIC_SEARCH_ENABLED=false
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_MODEL_ALLOWLIST=text-embedding-3-small,text-embedding-3-large
EMBEDDING_BASE_URL=https://api.avalai.ir/v1
```

کلید embedding از `AVALAI_API_KEY` استفاده می‌کند. فعال‌سازی `true` باعث ارسال پرسش و متن قطعات مجاز به ارائه‌دهنده می‌شود؛ فقط پس از تأیید ارسال خارجی و تنظیم سیاست سازمان فعال کنید. اسناد جدید پس از پردازش نمایه‌سازی می‌شوند. برای اسناد موجود، با شناسهٔ سازمان و نام کاربر دارای مجوز:

```powershell
docker compose run --rm migration python manage.py index_embeddings --organization ORGANIZATION_UUID --username USERNAME
```

## ارزیابی کیفیت

```powershell
docker compose run --rm migration python manage.py evaluate_ai
docker compose run --rm -e SEMANTIC_SEARCH_ENABLED=true migration python manage.py evaluate_ai --embeddings --answers
```

فرمان دوم فقط corpus ساختگی فارسی را ارسال می‌کند و هزینهٔ API دارد. خروجی در `var/verification/ai-quality.json` ثبت می‌شود. موفقیت پاسخ، خطای provider، تطبیق محدود واژه‌ها و شناسهٔ ارجاع گزارش می‌شوند. این بررسی جایگزین ارزیابی انسانی صحت ادعاها، OCR یا آزمون امنیت prompt injection نیست.

## S3

ذخیره‌ساز پیش‌فرض همچنان محلی است. برای سرویس مقصد این متغیرها را در `.env` تنظیم کنید:

```dotenv
PRIVATE_STORAGE_BACKEND=s3
S3_ENDPOINT_URL=https://YOUR_PRIVATE_S3_ENDPOINT
S3_REGION=us-east-1
S3_BUCKET=YOUR_PRIVATE_BUCKET
S3_PREFIX=private
S3_ACCESS_KEY=YOUR_LOCAL_SECRET
S3_SECRET_KEY=YOUR_LOCAL_SECRET
S3_ENCRYPTION=AES256
S3_KMS_KEY_ID=
```

مجوز bucket باید خواندن/نوشتن، فهرست نسخه‌ها و حذف نسخه‌ها را پوشش دهد. برای KMS مقدار encryption برابر `aws:kms` و شناسهٔ کلید تنظیم شود. فعال‌کردن backend جدید فایل‌های قبلی را منتقل نمی‌کند؛ ابتدا انتقال و تطبیق checksum لازم است. کلید را در مخزن یا چت ثبت نکنید. چرخهٔ عمر و کلیدهای محیط تولید باید مستقل از آزمون محلی تأیید شوند.

آزمون محلی با SeaweedFS و اعتبارهای اختصاصی `S3_TEST_ACCESS_KEY`/`S3_TEST_SECRET_KEY`:

```powershell
docker compose --env-file .env -f compose.s3-test.yaml up -d
.\.venv\Scripts\python.exe scripts/verify_s3.py
```

این آزمون bucket موقت را حذف می‌کند، فایل مشتری را جابه‌جا نمی‌کند و KMS تولید را آزمایش نمی‌کند.

## پشتیبان و بازیابی

```powershell
.\.venv\Scripts\python.exe scripts/verify_local_restore.py
```

نویسندگان وب و worker و scheduler برای snapshot سازگار متوقف و دوباره اجرا می‌شوند. آرشیو رمزگذاری‌شده شامل dump با ACL و فایل‌هاست. بازیابی فقط در پایگاه و پوشهٔ موقت تازه انجام می‌شود؛ پایگاه فعال بازنویسی نمی‌شود. journal جدیدتر حذف روی نسخهٔ بازیابی‌شده اعمال می‌شود. فایل نتیجه `var/backups/latest-drill.json` است.

کلید رمزگشایی باید خارج از ماشین نیز طبق سیاست دسترسی نگهداری شود. برای انتقال به میزبان تازه، نقش‌های مورد استفاده در ACL باید پیش از restore ساخته شوند. پیش از بازکردن سرویس بازیابی‌شده، journal تازهٔ حذف، مجوز نقش‌ها، checksum فایل‌ها و دسترسی بین‌سازمانی بررسی شوند. این فرمان مانور محلی است؛ سیاست زمان‌بندی، نگهداری خارج از سایت و تغییر مسیر ترافیک تولید را اجرا نمی‌کند.
