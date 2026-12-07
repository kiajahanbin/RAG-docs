from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.views.decorators.http import require_POST
from app.authorization.services import require_document
from app.accounts.security import recent_mfa
from app.core.models import Job
from .versions import add_version, correct_extraction
from .lifecycle import request_purge


@login_required
@require_POST
def document_action(request, organization_id, document_id):
    action = request.POST.get('action')
    try:
        if action == 'metadata':
            from .metadata import update_metadata
            update_metadata(request.user,organization_id,document_id,request.POST)
        elif action == 'version':
            file = request.FILES.get('file')
            if not file:
                raise ValidationError('فایل نسخهٔ جدید را انتخاب کنید.')
            add_version(request.user, organization_id, document_id, file)
        elif action == 'correct_chunk':
            from .versions import correct_chunk
            correct_chunk(request.user, organization_id, document_id, request.POST.get('chunk_id'), request.POST.get('text', ''), int(request.POST.get('revision', '0')))
        elif action == 'correct':
            correct_extraction(request.user, organization_id, document_id, request.POST.get('text', ''), int(request.POST.get('revision', '0')))
        elif action == 'retry':
            doc = require_document(request.user, organization_id, document_id, 'document.correct_extraction')
            job = Job.objects.filter(version__document=doc, status='FAILED').order_by('-created_at').first()
            if not job:
                raise ValidationError('کار ناموفق قابل تلاش مجدد وجود ندارد.')
            from app.core.models import Outbox
            Outbox.objects.update_or_create(job=job, defaults={'delivered_at': None})
        elif action == 'reprocess':
            from .versions import reprocess_document
            reprocess_document(request.user,organization_id,document_id)
        else:
            raise ValidationError('عملیات نامعتبر است.')
        messages.success(request, 'درخواست ثبت شد.')
    except (ValidationError, ValueError) as exc:
        messages.error(request, '؛ '.join(exc.messages) if isinstance(exc, ValidationError) else 'مقدار واردشده معتبر نیست.')
    return redirect('document', organization_id=organization_id, document_id=document_id)


@login_required
@require_POST
def purge(request, organization_id, document_id):
    if not recent_mfa(request):
        return redirect('security')
    try:
        request_purge(request.user, organization_id, document_id)
        messages.success(request, 'درخواست حذف قطعی ثبت شد و در صف نگهداری اجرا خواهد شد.')
    except ValidationError as exc:
        messages.error(request, '؛ '.join(exc.messages))
    return redirect('trash-list', organization_id=organization_id)
