"""Safe user-facing request states; never render raw provider errors."""
import math
from django.utils import timezone


def request_feedback(message, attempt=None):
    state=message.status
    code=attempt.error_code if attempt else ''
    feedback={'title':'پاسخ آماده نشد','detail':'این درخواست به پاسخ قابل‌نمایش نرسید.',
              'action':'منابع انتخابی را بررسی کنید. در صورت تکرار، شناسهٔ پیگیری را به پشتیبانی بدهید.',
              'tone':'error'}
    if state=='PENDING':
        queued=message.queue_state=='QUEUED'
        feedback.update(title='در صف تهیهٔ پاسخ' if queued else 'در حال تهیهٔ پاسخ',
            detail='درخواست شما ثبت شده و منتظر پردازش است.' if queued else 'سامانه در حال پردازش درخواست است؛ زمان پایان هنوز مشخص نیست.',
            action='می‌توانید بعداً به همین گفتگو برگردید. هنگام نوشتن پرسش تازه، صفحه خودکار تازه نمی‌شود.' if message.queue_state else 'برای مشاهدهٔ نتیجه، گفتگو را تازه کنید.',tone='pending')
    elif state=='CANCELLED':
        feedback.update(title='درخواست لغو شد',detail='پاسخ دیررس این درخواست نمایش داده نمی‌شود.',
            action='برای پرسش تازه از کادر پایین استفاده کنید. تماس از قبل ارسال‌شده ممکن است هزینه داشته باشد.',tone='neutral')
    elif state in {'REVOKED','STALE'}:
        feedback.update(title='منابع یا دسترسی تغییر کرده است',detail='برای حفاظت از اسناد، پاسخ قبلی تحویل داده نشد.',
            action='اسناد مجاز و آماده را دوباره انتخاب کنید و پرسش تازه‌ای بفرستید.')
    elif code in {'HTTP_429','PROVIDER_COOLDOWN'}:
        remaining=0
        if attempt.retry_after:
            remaining=max(0,math.ceil((attempt.retry_after-timezone.now()).total_seconds()))
        feedback.update(title='محدودیت موقت سرویس پاسخ‌گویی',detail='ارائه‌دهنده محدودیت ظرفیت یا سهمیه اعلام کرده است.',
            action=f'حدود {remaining} ثانیه دیگر تلاش کنید؛ اگر تکرار شد، مدیر باید سهمیهٔ حساب AI را بررسی کند.' if remaining else 'می‌توانید دوباره تلاش کنید؛ اگر تکرار شد، مدیر باید سهمیهٔ حساب AI را بررسی کند.')
    elif code in {'PROVIDER_TRANSPORT','QUEUE_INTERRUPTED','CALL_INTERRUPTED'} or (attempt and attempt.status=='UNKNOWN'):
        feedback.update(title='ارتباط پاسخ‌گویی کامل نشد',detail='نتیجهٔ نهایی دریافت نشد و درخواست خودکار تکرار نشده است.',
            action='ارسال دوباره یک درخواست تازه است و ممکن است هزینهٔ جداگانه داشته باشد. برای بررسی درخواست قبلی، شناسهٔ پیگیری را به پشتیبانی بدهید.')
    elif code=='QUEUE_PREFLIGHT_FAILED':
        feedback.update(title='درخواست پیش از ارسال متوقف شد',detail='شرایط منابع، دسترسی یا تنظیمات پاسخ‌گویی هنگام اجرا تأیید نشد.',
            action='منابع آماده و مجاز را دوباره انتخاب کنید؛ در صورت تکرار با مدیر سازمان تماس بگیرید.')
    elif code=='OUTPUT_TRUNCATED':
        feedback.update(title='پاسخ به سقف طول رسید',detail='تولید پاسخ پیش از پایان متوقف شد؛ متن ناقص نمایش داده نشد.',
            action='پرسش را به چند بخش تقسیم کنید یا پاسخ کوتاه‌تر بخواهید. برای مقایسه، موضوع مشخصی مانند دامنهٔ شمول را انتخاب کنید.')
    elif code in {'OUTPUT_NOT_JSON','OUTPUT_SCHEMA','OUTPUT_NO_TEXT','OUTPUT_NO_CHOICE','OUTPUT_ANSWER','OUTPUT_CITATIONS_SCHEMA'}:
        feedback.update(title='قالب پاسخ قابل پردازش نبود',detail='خروجی مدل با ساختار موردنیاز سامانه سازگار نبود؛ این خطا به معنی نبود پاسخ در سند نیست.',
            action='شناسهٔ پیگیری را برای بررسی تنظیمات مدل به پشتیبانی بدهید. درخواست خودکار تکرار نشده است.')
    elif state=='INVALID_RESPONSE' or code.startswith('OUTPUT_') or code in {'SECTION_INSUFFICIENT','SECTION_TOO_LONG','COMPARISON_MISSING_DOCUMENT'}:
        feedback.update(title='پاسخ از بررسی اعتبار عبور نکرد',detail='پاسخ ناقص یا بدون ارجاع معتبر نمایش داده نشد.',
            action='سؤال را محدودتر کنید یا اسناد کمتری انتخاب کنید؛ تکرار خطا را با شناسهٔ پیگیری گزارش دهید.')
    notes=(getattr(message,'queue_payload',None) or {}).get('checkpoint_notes',[])
    if notes and message.queue_state=='PAUSED':
        feedback.update(title='تحلیل متوقف شد؛ بخش‌های موفق محفوظ‌اند',
            detail=f'{len(notes)} بخش با موفقیت پردازش شده و دوباره ارسال نخواهد شد.',
            action='پس از رفع علت توقف، از دکمهٔ ادامه استفاده کنید. مجوز و نسخهٔ منابع پیش از ادامه دوباره بررسی می‌شود.')
    elif notes and state=='PENDING':
        feedback['detail']=f'{len(notes)} بخش تکمیل شده است؛ تحلیل بخش‌های باقی‌مانده ادامه دارد.'
    if message.queue_state=='PAUSED' and not message.queue_payload.get('checkpoint_notes'):
        feedback.update(action='با تأیید هزینه، تلاش مجدد را ثبت کنید؛ هزینهٔ تلاش قبلی ممکن است نامعلوم باشد.')
    return feedback
