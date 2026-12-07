مانور restore پس از انتقال نیز موفق شد: ۶۴ جدول، ۶ فایل و ۵۱ سیاست RLS؛ catalog مجوزها تطبیق داشت. زمان محلی حدود ۷۱٫۴۵ ثانیه است و RTO تولید محسوب نمی‌شود. شاهد: var/backups/latest-drill.json.

# جست‌وجوی برداری PostgreSQL — ۲۰۲۶-۱۱-۰۷

نوع ستون core_chunkembedding.vector از JSONB به vector تبدیل شد. تصویر Docker اکنون pgvector/pgvector:0.8.2-pg17-trixie با PostgreSQL 17 است. volume قبلی حفظ شده است. توزیع Trixie برای سازگاری collation دیتابیس موجود ضروری است؛ جایگزینی با Bookworm در این محیط درست نیست.

۲۷۹ بردار فعلی بدون درخواست embedding مجدد منتقل شدند. vector از float32 استفاده می‌کند؛ نمایش عددی ممکن است نسبت به JSON اعشار متفاوتی داشته باشد. تعداد ردیف‌ها و hash متن ثابت ماند؛ ترتیب ده نتیجهٔ نخست در ۹ پرسش برداری از داده‌های موجود با روش Python قبلی یکسان بود. فایل شاهد: var/verification/pgvector-parity.json.

محاسبهٔ فاصلهٔ کسینوسی، حذف embedding با متن کهنه و ابعاد متفاوت، مرتب‌سازی و LIMIT اکنون در SQL انجام می‌شوند. فقط قطعه‌های منتخب به برنامه برمی‌گردند و آرایهٔ بردارها به Python منتقل نمی‌شود. فیلتر اسناد مجاز، RLS و کنترل پس از فراخوانی provider حفظ شده‌اند.
این استقرار exact search است؛ HNSW/IVFFlat فعال نشده‌اند. برای ۲۷۹ قطعه نیاز عملی اثبات نشده؛ اضافه‌کردن ANN به ارزیابی recall با فیلتر tenant و حجم نماینده نیاز دارد. این انتقال ادعای مقیاس میلیون‌سندی یا افزایش تضمینی سرعت ندارد.

نصب تازه: تصویر pgvector بالا، سپس manage.py migrate با نقش migration که اجازهٔ CREATE EXTENSION دارد. نقش‌های وب و worker نیازی به مجوز ساخت extension ندارند. وابستگی Python جدید اضافه نشده؛ VectorField کوچک محلی ورودی/خروجی list و پارامتر SQL صریح vector را مدیریت می‌کند.
آزمون: ۵۴ آزمون PostgreSQL، زیرساخت، RLS و تراکنش موفق؛ makemigrations --check بدون تغییر؛ دو بازیابی واقعی با embedding و reranker موفق.
بازگشت: ابتدا writerها متوقف شوند؛ با همین تصویر دارای extension، migrate core 0025 اجرا شود تا ستون به JSONB برگردد؛ سپس نسخهٔ سازگار کد قبلی مستقر شود. پسوند vector عمداً در rollback حذف نمی‌شود. هر تغییر تصویر سیستم‌عامل نیازمند تطبیق collation است.
مرجع فنی: https://github.com/pgvector/pgvector
