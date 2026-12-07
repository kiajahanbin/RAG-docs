# Danasand — دستیار اسناد فارسی

سامانهٔ چندسازمانی برای پردازش اسناد، OCR فارسی، جست‌وجوی لغوی و برداری، گفتگو با استناد، خلاصه‌سازی و مقایسه. تنظیم اتصال‌های AI، مدل هر کاربرد و ترتیب جایگزینی ارائه‌دهندگان در پنل مدیر کل انجام می‌شود.

**وضعیت:** قابل اجرای محلی؛ پذیرش نهایی تولید و پایلوت انسانی هنوز کامل نیست. گزارش‌های تاریخ‌دار در `docs/` شواهد توسعه‌اند، نه تضمین کیفیت یا ظرفیت تولید. [محدودیت‌ها](docs/limitations.md) و [ارزیابی hybrid](docs/quality-hybrid-20261207.md).

## اجرای سریع در Windows / PowerShell

پیش‌نیازها: Git، Python 3.14 با دستور `python`، Docker Desktop روشن با Linux containers و Compose v2، اینترنت برای دریافت تصاویر و وابستگی‌ها. پورت‌های محلی ۸۰۰۰ و ۵۵۴۳۲ باید آزاد باشند. کلید AI برای اجرای پایه لازم نیست.

```powershell
git clone https://github.com/kiajahanbin/RAG-docs.git
cd RAG-docs
./scripts/start-local.ps1
```

اسکریپت محیط مجازی و وابستگی‌های قفل‌شده را نصب می‌کند، رازهای محلیِ خالی را می‌سازد، PostgreSQL/Redis و نقش‌های محدود دیتابیس را آماده می‌کند، migrationها و سرویس‌ها را اجرا می‌کند و مبدل را با Scheduled Task به نام `DanasandLocalConverter` فعال می‌کند. رمزها و داده‌های موجود جایگزین نمی‌شوند. اگر سیاست PowerShell مانع اجرای فایل شد، در همان ترمینال اجرا کنید:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
./scripts/start-local.ps1
```

روی دیتابیس خالی، حساب و سازمان خود را تعاملی بسازید:

```powershell
docker compose --env-file .env run --rm migration python manage.py bootstrap_admin
```

برنامه: **http://127.0.0.1:8000**. حساب یا رمز پیش‌فرض وجود ندارد. ابتدا MFA را در بخش امنیت حساب فعال کنید. سپس برای دسترسی به مدیریت کل، `YOUR_USERNAME` را جایگزین کنید:

```powershell
docker compose --env-file .env run --rm migration python manage.py set_supervisor YOUR_USERNAME
```

**[راهنمای اجرای فارسی و فعال‌سازی AI](docs/setup-fa.md)**

## اتصال هوش مصنوعی

AI پیش‌فرض خاموش است. در `.env` مدل‌های مسیر، allowlist و قابلیت‌های موردنیاز را تنظیم کنید و سرویس‌های برنامه را بازسازی کنید. کلید خودتان را در **`/supervisor/ai-connections/`** وارد کنید و برای هر کاربرد آزمون اتصال بگیرید. گفتگو، embedding و rerank مستقل‌اند؛ OCR از Tesseract در مبدل محلی استفاده می‌کند.

- [ارائه‌دهندگان، Ollama و failover](docs/ai-connections.md)
- [کنترل هزینه](docs/ai-cost-control.md)
- [راهنمای کاربر](docs/user-guide-fa.md) و [مدیر](docs/admin-guide-fa.md)

## بررسی و آزمون

پس از راه‌اندازی:

```powershell
docker compose --env-file .env config --quiet
docker compose --env-file .env exec web python manage.py check
docker compose --env-file .env run --rm migration python manage.py makemigrations --check --dry-run
./.venv/Scripts/python.exe scripts/test_postgres.py
Invoke-RestMethod http://127.0.0.1:8000/health/
```

آزمون‌ها از دیتابیس تست مجزا استفاده می‌کنند. ابزارهای ارزیابی زندهٔ AI جدا هستند و با حساب خودتان ممکن است هزینه داشته باشند.

## ساختار و محرمانگی

`app/`: کد، migrationها، قالب‌ها، فایل‌های ایستا و مجموعه‌های ارزیابی؛ `tests/`: آزمون‌ها؛ `scripts/`: ابزارها؛ `deploy/`: تصویر مبدل؛ `docs/`: راهنما و گزارش‌های توسعه.

مخزن شامل کد کامل و قالب خالی `.env.example` است. `.env` واقعی، کلیدهای API، دیتابیس و credentialهای داخل آن، اسناد مشتری، backupها، محیط مجازی و خروجی‌های محلی منتشر نمی‌شوند. ارجاع اسناد تاریخی به `var/verification/` به شواهد محلیِ منتشرنشده اشاره دارد. فایل `.env` و به‌خصوص `SECURITY_ENCRYPTION_KEY` را برای نصب خودتان امن پشتیبان بگیرید؛ تغییر آن ممکن است داده‌های رمزگذاری‌شده را غیرقابل‌بازیابی کند.

Compose برای توسعهٔ محلی است. پیش از اتصال اینترنت عمومی، TLS، دامنه، ذخیره‌سازی، مدیریت رازها، پشتیبان/بازیابی، کنترل خروجی شبکه و آزمون بار محیط هدف باید تکمیل شوند. [معماری](docs/architecture.md)، [API](docs/api.md) و [چک‌لیست انتشار](docs/release-checklist.md).
