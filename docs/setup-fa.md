# راهنمای اجرای محلی — ۲۰۲۶/۱۲/۰۸

مسیر توصیه‌شده Windows، Python 3.14 و Docker Desktop با Linux containers است. ابتدا [README](../README.md) را اجرا کنید. `start-local.ps1` یک Scheduled Task برای مبدل ایجاد می‌کند؛ پردازش سند به Docker، ClamAV، worker و این مبدل نیاز دارد.

## تنظیمات و حساب نخست

اسکریپت `.env.example` را تنها در نبود `.env` کپی می‌کند و رازهای خالی را تصادفی می‌سازد. روی نصب موجود، `.env` را جایگزین نکنید. `provision_database_roles.py` نقش‌های محدود runtime و worker را می‌سازد؛ کانتینر migration با نقش مالک schema اجرا می‌شود. ساخت حساب نخست و اعطای supervisor از migration انجام می‌شوند:

```powershell
docker compose --env-file .env run --rm migration python manage.py bootstrap_admin
```

این فرمان فقط روی دیتابیس بدون کاربر اجرا می‌شود. پس از ورود و ثبت MFA:

```powershell
docker compose --env-file .env run --rm migration python manage.py set_supervisor YOUR_USERNAME
```

## فعال‌سازی اختیاری AI

قابلیت‌ها در نصب پایه خاموش‌اند. مقادیر زیر مثال تنظیم مسیر هستند، نه تضمین عرضهٔ مدل توسط ارائه‌دهنده. مدل مقصد را از حساب خودتان انتخاب کنید. در `.env` فقط یک مقدار برای هر متغیر داشته باشید:

```dotenv
AI_FEATURES_ENABLED=true
CHAT_MODEL=chat-primary
MODEL_ALLOWLIST=chat-primary
AI_CLAIM_CONTRACT_ENABLED=true
SEMANTIC_SEARCH_ENABLED=true
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_MODEL_ALLOWLIST=text-embedding-3-small
RERANK_ENABLED=true
RERANK_MODEL=rank-primary
RERANK_MODEL_ALLOWLIST=rank-primary
```

تنظیمات جدید را اعمال کنید:

```powershell
docker compose --env-file .env -f compose.yaml -f compose.test.yaml up -d --force-recreate web worker scheduler
```

در `/supervisor/ai-connections/` آدرس پایه و کلید حساب خودتان را وارد کنید؛ کاربردها را تیک بزنید و برای هرکدام مدل مسیر و مدل مقصد را مشخص کنید. مدل مسیر باید با تنظیم بالا یکسان باشد. مثلاً `chat-primary` به مدل گفتگوی موجود در حساب متصل می‌شود. اگر API اختصاصی rerank ندارید، برای `rank-primary` روش «رتبه‌بندی با مدل گفتگو» و مدل متنی سازگار انتخاب کنید. اتصال‌ها را فعال، انتخاب و آزمون کنید؛ سلامت سبز مربوط به همان مدل و revision است.

در تنظیمات سازمان، ارسال طبقه‌بندی‌های مجاز به AI خارجی را صریحاً فعال کنید؛ حساب تازه به‌صورت پیش‌فرض مجوز ارسال خارجی ندارد. allowlist و داشتن کلید به‌تنهایی این مجوز را ایجاد نمی‌کند. راهنمای نمایه‌سازی در [pgvector](pgvector.md) و [اتصال‌های AI](ai-connections.md) آمده است. تعویض مدل embedding نیاز به نمایه‌سازی سازگار دارد.

کلیدهای فرم مدیر به‌صورت رمزگذاری‌شده در دیتابیس محلی نگهداری می‌شوند. `AVALAI_API_KEY` در نمونه خالی است؛ برای اتصال‌های مدیریت‌شده به قرار دادن کلید در کد نیازی نیست. کنترل هزینه پیش‌فرض خاموش است؛ فعال‌سازی آن به تعرفهٔ معتبر و بودجه نیاز دارد. [راهنمای هزینه](ai-cost-control.md).

## عیب‌یابی و توقف

```powershell
docker compose --env-file .env -f compose.yaml -f compose.test.yaml ps
docker compose --env-file .env logs --tail 100 web worker scheduler
Get-ScheduledTaskInfo -TaskName DanasandLocalConverter
Invoke-RestMethod http://127.0.0.1:8000/health/
```

ClamAV در اولین راه‌اندازی برای دریافت امضاها زمان نیاز دارد. اگر نصب Scheduled Task مجاز نبود، مبدل را در ترمینال جدا اجرا و آن ترمینال را باز نگه دارید:

```powershell
./.venv/Scripts/python.exe scripts/converter_host.py --spool var/converter --watch
```

برای توقف بدون حذف داده‌ها:

```powershell
Stop-ScheduledTask -TaskName DanasandLocalConverter
docker compose --env-file .env -f compose.yaml -f compose.test.yaml stop
```

فرمان‌های حذف volume دیتابیس را روی نصب دارای داده اجرا نکنید. Git پشتیبان دیتابیس نیست؛ داده‌ها در volume PostgreSQL و `var/` باقی می‌مانند. [عملیات و بازیابی](operations-fa.md).

## آزمون‌ها

```powershell
docker compose --env-file .env -f compose.yaml -f compose.test.yaml up -d postgres redis
./.venv/Scripts/python.exe scripts/test_postgres.py
```

آزمون مرورگر به Playwright و مرورگر سازگار نیاز دارد. ارزیابی‌های واقعی AI با حساب خودتان اجرا می‌شوند؛ گزارش‌های قبلی نباید بازنویسی شوند. راه‌اندازی کامل Linux/macOS در این راهنما تأیید نشده است؛ Scheduled Task مخصوص Windows است.
