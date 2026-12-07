from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from app.authorization.services import require_document
from app.core.models import Job
from app.core.templatetags.ui import ui_label


def processing_guidance(processing, job=None):
    """Describe observable stages, without inventing percentages or completion times."""
    if job and job.status in {'PENDING', 'RUNNING'} and processing == 'READY':
        return 'نسخهٔ جدید در حال آماده‌سازی است؛ نسخهٔ آمادهٔ قبلی همچنان در دسترس است.'
    return {
        'QUARANTINED':'فایل دریافت شد؛ در انتظار بررسی و استخراج متن است. نیازی به بارگذاری دوباره نیست.',
        'VALIDATING':'فایل در حال بررسی است؛ پس از این مرحله استخراج متن آغاز می‌شود.',
        'EXTRACTING':'متن و صفحات اسکن‌شده در حال استخراج‌اند؛ می‌توانید صفحه را ببندید و بعداً بازگردید.',
        'READY':'سند آماده است؛ اکنون می‌توانید سؤال بپرسید یا متن استخراج‌شده را بررسی کنید.',
        'NEEDS_REVIEW':'متن کافی استخراج نشد؛ کیفیت فایل و صفحات اسکن‌شده را بررسی کنید یا از مدیر سند کمک بگیرید.',
        'FAILED':'پردازش کامل نشد؛ علت را بررسی کنید و در صورت داشتن مجوز، استخراج دوباره را اجرا کنید.',
    }.get(processing, 'وضعیت سند را بررسی کنید؛ فقط سند آماده وارد پاسخ‌گویی می‌شود.')


@login_required
@require_GET
def status(request,organization_id,document_id):
    doc=require_document(request.user,organization_id,document_id,'document.view_metadata')
    # A failed historical version must not describe the currently visible file.
    job=Job.objects.filter(version_id=doc.pending_version_id or doc.current_version_id).order_by('-created_at').first()
    response=JsonResponse({'processing':doc.processing,'label':ui_label(doc.processing),
        'job':job.status if job else None,'job_label':ui_label(job.status) if job else '',
        'error':ui_label(job.error_code) if job and job.error_code else '',
        'guidance':processing_guidance(doc.processing,job),
        'terminal':not job or job.status in {'DONE','FAILED','CANCELLED'}})
    response['Cache-Control']='no-store, private'
    return response
