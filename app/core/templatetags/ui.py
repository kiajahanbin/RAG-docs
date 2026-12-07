from django import template

register = template.Library()
LABELS = {
    'QUARANTINED': 'در انتظار بررسی', 'VALIDATING': 'بررسی فایل',
    'EXTRACTING': 'استخراج متن', 'INDEXING': 'آماده‌سازی جست‌وجو',
    'READY': 'آماده', 'NEEDS_REVIEW': 'نیازمند بازبینی', 'FAILED': 'ناموفق',
    'CANCELLED': 'لغوشده', 'PENDING': 'در صف', 'RUNNING': 'در حال پردازش',
    'DONE': 'تکمیل‌شده', 'REJECTED': 'ردشده',
    'OCR_REQUIRED': 'این فایل به تشخیص متن تصویر نیاز دارد.',
    'NO_TEXT': 'متن قابل استفاده پیدا نشد.',
    'PARSER_FAILED': 'خواندن فایل انجام نشد؛ ساختار فایل را بررسی کنید.',
    'PASSWORD_REQUIRED': 'فایل رمزگذاری شده است.',
    'PAGE_LIMIT': 'تعداد صفحه از حد مجاز بیشتر است.',
    'TEXT_LIMIT': 'متن استخراج‌شده از حد مجاز بیشتر است.',
    'PIXEL_LIMIT': 'ابعاد تصویر از حد مجاز بیشتر است.',
    'ARCHIVE_LIMIT': 'محتوای فشردهٔ فایل از حد مجاز بیشتر است.',
    'INVALID_DOCX': 'ساختار فایل Word معتبر نیست.',
    'UNSAFE_ARCHIVE': 'ساختار فایل برای پردازش مجاز نیست.',
    'ISOLATED_DOC_CONVERTER_REQUIRED': 'تبدیل فایل Word قدیمی هنوز در دسترس نیست.',
    'SUSPENDED': 'پردازش به علت تعلیق دسترسی متوقف شد.',
    'ANTIVIRUS_UNAVAILABLE': 'سرویس بررسی امنیت فایل در دسترس نیست؛ دوباره تلاش کنید.',
    'ANTIVIRUS_REJECTED': 'فایل در بررسی امنیتی رد شد.',
    'CONVERTER_FAILED': 'تبدیل فایل ناموفق بود.',
    'CONVERTER_TIMEOUT': 'مهلت تبدیل فایل پایان یافت.',
    'CONVERTER_OUTPUT_INVALID': 'خروجی پردازشگر معتبر نیست.',
    'CONVERTER_OUTPUT_LIMIT': 'خروجی پردازشگر از حد مجاز بیشتر است.',
    'LEASE_EXPIRED': 'پردازش متوقف شد و برای تلاش مجدد در صف قرار گرفت.',
    'document.query': 'پرسش از سند', 'document.read': 'خواندن متن کامل',
    'document.download': 'دریافت اصل فایل', 'document.view_metadata': 'مشاهدهٔ مشخصات',
    'document.view_evidence': 'مشاهدهٔ شاهد محدود', 'document.share': 'اشتراک سند',
    'document.delete': 'انتقال به سطل بازیافت', 'document.restore': 'بازیابی سند',
    'document.upload': 'بارگذاری سند', 'document.trash': 'انتقال به سطل بازیافت',
    'grant.create': 'ثبت مجوز', 'grant.revoke': 'لغو مجوز',
    'allow': 'مجاز', 'deny': 'منع صریح',
}


@register.filter
def ui_label(value):
    return LABELS.get(str(value), 'نیازمند بررسی' if value else '')
