import hashlib
import time
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError
from app.ingestion.quality import numeric_accuracy_unverified
from django.db import connection, transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from app.authorization.services import can, membership, require_document, visible_documents
from app.chat.services import ChatError, ask, sources_accessible
from app.documents.services import change_grant, restore, storage_path, trash, upload
from app.retrieval.services import search
from .models import AuditEvent, Chunk, Document, Grant, Job, LoginThrottle, Membership, Message


@require_http_methods(['GET', 'POST'])
def login_view(request):
    error = ''
    if request.method == 'POST':
        username = request.POST.get('username', '')[:150]
        # Independent account and IP buckets; forwarded headers are not trusted.
        keys = [hashlib.sha256(value.encode()).hexdigest() for value in
                ('account:' + username.casefold(), 'ip:' + request.META.get('REMOTE_ADDR', ''))]
        blocked = False
        with transaction.atomic():
            buckets = []
            for key in keys:
                bucket, _ = LoginThrottle.objects.select_for_update().get_or_create(key=key)
                if timezone.now() - bucket.window_start >= timedelta(minutes=15):
                    bucket.failures, bucket.window_start = 0, timezone.now()
                blocked |= bucket.failures >= 10
                buckets.append(bucket)
            from app.accounts.security import consume_challenge
            blocked |= not consume_challenge(request, request.POST.get('challenge_id'), request.POST.get('challenge_answer', ''), 'login')
            user = None if blocked else authenticate(request, username=username, password=request.POST.get('password', ''))
            for bucket in buckets:
                bucket.failures = 0 if user else bucket.failures + 1
                bucket.save()
        if user:
            from app.accounts.security import complete_login
            from app.core.models import MFADevice
            if MFADevice.objects.filter(user=user, confirmed=True).exists():
                request.session.cycle_key()
                request.session['pending_auth'] = {'user_id': user.pk, 'time': time.time()}
                return redirect('mfa-login')
            complete_login(request, user)
            return redirect('home')
        error = 'ورود انجام نشد. اطلاعات را بررسی کنید یا پس از ۱۵ دقیقه دوباره تلاش کنید.'
    from app.accounts.security import issue_challenge
    try:
        identifier, image_url = issue_challenge(request, 'login')
    except ValidationError:
        identifier, image_url = None, ''
    return render(request, 'login.html', {'error': error, 'challenge_id': identifier, 'challenge_image': image_url})


@require_POST
def logout_view(request):
    logout(request)
    return redirect('login')


@login_required
@require_POST
def logout_all(request):
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        if session.get_decoded().get('_auth_user_id') == str(request.user.pk):
            session.delete()
    logout(request)
    return redirect('login')


@login_required
def home(request):
    members = Membership.objects.filter(user=request.user, active=True, organization__active=True).select_related('organization')
    return render(request, 'home.html', {'members': members})


def tenant_context(request, organization_id):
    member = membership(request.user, organization_id)
    return {'organization': member.organization, 'member': member,
            'ai_enabled': settings.AI_FEATURES_ENABLED}


@login_required
@require_GET
def library(request, organization_id):
    import uuid
    context = tenant_context(request, organization_id)
    context['upload_token']=str(uuid.uuid4())
    docs = visible_documents(request.user, organization_id)
    query = request.GET.get('q', '').strip()[:250]
    if query:
        from app.retrieval.text import normalize
        docs = [d for d in docs if normalize(query) in normalize(d.title)]
    context.update(documents=docs[:100], count=len(docs), query=query,
                   ready_count=sum(d.processing == 'READY' for d in docs),
                   waiting_count=sum(d.processing != 'READY' for d in docs),
                   can_upload='document.upload' in context['member'].role.capabilities)
    return render(request, 'library.html', context)


@login_required
@require_POST
def upload_view(request, organization_id):
    membership(request.user, organization_id)
    files = request.FILES.getlist('file')
    if len(files) != 1:
        messages.error(request, 'هر درخواست باید دقیقاً یک فایل داشته باشد.')
        return redirect('library', organization_id=organization_id)
    try:
        document = upload(request.user, organization_id, files[0], request.POST.get('title', ''), request.POST.get('labels', ''),request.POST.get('upload_token'))
        if request.headers.get('Accept') == 'application/json':
            from django.urls import reverse
            return JsonResponse({'url':reverse('document',args=[organization_id,document.id])})
        messages.success(request, 'فایل خصوصی دریافت شد و در صف بررسی قرار گرفت.')
        return redirect('document', organization_id=organization_id, document_id=document.id)
    except ValidationError as exc:
        if request.headers.get('Accept') == 'application/json':
            return JsonResponse({'error':'؛ '.join(exc.messages)},status=400)
        messages.error(request, '؛ '.join(exc.messages))
        return redirect('library', organization_id=organization_id)


@login_required
@require_GET
def document_view(request, organization_id, document_id):
    document = require_document(request.user, organization_id, document_id, 'document.view_metadata')
    context = tenant_context(request, organization_id)
    context.update(document=document,
        chunks=document.current_version.chunks.order_by('ordinal')[:100] if document.current_version and can(request.user, document, 'document.read') else [],
        can_read=can(request.user, document, 'document.read'),
        can_query=can(request.user, document, 'document.query'),
        can_download=can(request.user, document, 'document.download'),
        can_share=can(request.user, document, 'document.share'),
        can_delete=can(request.user, document, 'document.delete'),
        can_version=can(request.user, document, 'document.add_version'),
        can_correct=can(request.user, document, 'document.correct_extraction'),
        jobs=Job.objects.filter(version__document=document).order_by('-created_at')[:5])
    if context['can_share']:
        context['members'] = Membership.objects.filter(organization_id=organization_id, active=True).select_related('user')
        context['grants'] = Grant.objects.filter(document=document).select_related('user')
    from app.core.models import Folder
    folders=Folder.objects.filter(organization_id=organization_id)
    if not context['member'].is_owner:
        folders=folders.filter(owner=request.user)
    context.update(can_edit=can(request.user,document,'document.update_metadata'),folders=folders,metadata_labels=', '.join(document.labels.values_list('name',flat=True)))
    if context['can_edit'] and context['can_read'] and document.current_version:
        from app.documents.tags import suggest_tags
        text='\n'.join(document.current_version.chunks.order_by('ordinal').values_list('text',flat=True)[:100])
        context['suggested_tags']=suggest_tags(document.title,text)
    return render(request, 'document.html', context)


@login_required
@require_GET
def download(request, organization_id, document_id):
    document = require_document(request.user, organization_id, document_id, 'document.download')
    version = document.current_version
    if not version or document.processing != 'READY':
        raise Http404
    from app.documents.storage import exists,open_file
    if not exists(version.storage_key):
        raise Http404
    return FileResponse(open_file(version.storage_key), as_attachment=True, filename=version.original_name,
                        content_type='application/octet-stream')


@login_required
@require_POST
def share(request, organization_id, document_id):
    try:
        from app.documents.services import change_grants_bulk
        targets=request.POST.getlist('user_ids') or request.POST.getlist('user_id')
        count=change_grants_bulk(request.user, organization_id, document_id, targets,
                     request.POST.getlist('actions'), request.POST.get('effect', 'allow'),
                     request.POST.get('revoke') == 'true')
        messages.success(request, f'دسترسی {count} همکار به‌روزرسانی شد.')
    except (ValueError, ValidationError):
        messages.error(request, 'تغییر دسترسی مجاز نیست؛ عضو، نقش و مجوزها را بررسی کنید.')
    return redirect('document', organization_id=organization_id, document_id=document_id)


@login_required
@require_POST
def trash_view(request, organization_id, document_id):
    trash(request.user, organization_id, document_id)
    messages.success(request, 'سند به سطل بازیافت منتقل شد؛ دسترسی به پاسخ‌های وابسته نیز بررسی می‌شود.')
    return redirect('library', organization_id=organization_id)


@login_required
@require_GET
def trash_list(request, organization_id):
    context = tenant_context(request, organization_id)
    context['documents'] = visible_documents(request.user, organization_id, 'document.restore')
    return render(request, 'trash.html', context)


@login_required
@require_POST
def restore_view(request, organization_id, document_id):
    try:
        restore(request.user, organization_id, document_id)
        messages.success(request, 'سند خصوصی و بدون اشتراک قبلی بازیابی شد؛ پردازش دوباره لازم است.')
    except ValidationError as exc:
        messages.error(request, '؛ '.join(exc.messages))
    return redirect('trash-list', organization_id=organization_id)


@login_required
@require_http_methods(['GET', 'POST'])
def chat_view(request, organization_id):
    from app.tenancy.context import database_context
    from app.retrieval.transactions import retrieval_transaction
    try:
        prepared=retrieval_transaction(request.user,organization_id,
            lambda: _prepare_chat_page(request,organization_id))
    except ValidationError as exc:
        with database_context(organization_id,request.user.pk,'document.query'):
            prepared=_prepare_chat_page(request,organization_id,skip_search=True)
        if isinstance(prepared,tuple):
            prepared[0]['error']='؛ '.join(exc.messages)
    if not isinstance(prepared,tuple):
        return prepared
    context,question,document_ids,conversation=prepared
    if request.method=='POST' and not context.get('error'):
        extra={}
        if request.POST.get('submission_token'):
            extra['submission_token']=request.POST['submission_token']
        if request.POST.get('conversation_id'):
            extra['conversation_id']=request.POST['conversation_id']
        if request.POST.get('summary')=='1' or request.POST.get('analysis_mode')=='summary':
            extra['summary']=True
        elif request.POST.get('analysis_mode')=='overview':
            extra['overview']=True
        elif request.POST.get('analysis_mode')=='compare':
            extra['comparison']=True
        try:
            from app.chat.queue import enqueue
            handler=enqueue if settings.CHAT_QUEUE_ENABLED else ask
            context['answer']=handler(request.user,organization_id,question,document_ids,**extra)
            if context['answer'].get('queued'):
                from django.urls import reverse
                return redirect(reverse('chat',args=[organization_id])+'?conversation_id='+context['answer']['conversation_id'])
            context['conversation_id']=context['answer'].get('conversation_id','')
        except (ChatError,ValidationError) as exc:
            from app.chat.services import DuplicateSubmission
            if isinstance(exc, DuplicateSubmission):
                from django.urls import reverse
                return redirect(reverse('chat', args=[organization_id])+'?conversation_id='+exc.conversation_id)
            context['error']=str(exc)
    with database_context(organization_id,request.user.pk,'document.query'):
        # Never render stale permissions or a source revoked after generation.
        context.update(tenant_context(request,organization_id))
        answer=context.get('answer')
        if answer and answer.get('message_id'):
            message=Message.objects.select_related('conversation').filter(pk=answer['message_id']).first()
            if not message or message.status!='DONE' or not sources_accessible(request.user,message):
                context.pop('answer',None)
                context['error']='دسترسی منابع تغییر کرده است؛ پاسخ تحویل نشد.'
        context['documents']=[d for d in visible_documents(request.user,organization_id,'document.query')
                              if d.processing=='READY' and d.publication!='ARCHIVED']
        return _render_chat_page(request,organization_id,context,document_ids,conversation)


def _prepare_chat_page(request, organization_id, skip_search=False):
    context = tenant_context(request, organization_id)
    from app.core.models import Conversation
    from django.shortcuts import get_object_or_404
    params = request.POST if request.method == 'POST' else request.GET
    conversation=None
    if request.method=='POST' and params.get('chat_action')=='resume':
        from app.chat.checkpoints import resume_request
        from app.chat.services import ChatError
        from django.contrib import messages
        from django.urls import reverse
        try:
            thread_id=resume_request(request.user,organization_id,params.get('message_id'),
                acknowledge_cost=params.get('confirm_resume')=='yes')
        except (ValueError,ValidationError):
            raise Http404
        except ChatError as exc:
            messages.error(request,str(exc))
            return redirect('chat',organization_id=organization_id)
        return redirect(reverse('chat',args=[organization_id])+'?conversation_id='+str(thread_id))
    if request.method=='POST' and params.get('chat_action')=='cancel':
        from app.chat.history import cancel_request
        from django.urls import reverse
        try:
            thread_id=cancel_request(request.user,organization_id,params.get('message_id'))
        except (ValueError,ValidationError):
            raise Http404
        return redirect(reverse('chat',args=[organization_id])+'?conversation_id='+str(thread_id))
    if request.method=='POST' and params.get('chat_action')=='delete':
        if params.get('confirm_delete')!='yes':
            from django.http import HttpResponseBadRequest
            return HttpResponseBadRequest('برای حذف محتوای گفتگو، تأیید حذف را علامت بزنید.')
        from app.chat.history import delete_conversation
        try:
            delete_conversation(request.user,organization_id,params.get('conversation_id'))
        except (ValueError,ValidationError):
            raise Http404
        return redirect('chat',organization_id=organization_id)
    if params.get('conversation_id'):
        try:
            conversation=get_object_or_404(Conversation,pk=params['conversation_id'],organization_id=organization_id,owner=request.user,archived=False)
        except (ValueError,ValidationError):
            raise Http404
        context['conversation_id']=str(conversation.pk)
    if request.method=='POST' and params.get('chat_action') in {'rename','archive'}:
        if not conversation:
            raise Http404
        if params['chat_action']=='archive':
            conversation.archived=True;conversation.save(update_fields=['archived'])
            return redirect('chat',organization_id=organization_id)
        title=params.get('title','').strip()[:160]
        if title:
            conversation.title=title;conversation.save(update_fields=['title'])
        from django.urls import reverse
        return redirect(reverse('chat',args=[organization_id])+'?conversation_id='+str(conversation.pk))
    question = request.POST.get('question', '').strip() if request.method == 'POST' else request.GET.get('q', '').strip()
    context['question'] = question[:4000]
    params = request.POST if request.method == 'POST' else request.GET
    scope = params.get('scope', 'selected' if params.getlist('document_ids') else 'all')
    selected_ids = list(dict.fromkeys(params.getlist('document_ids')))
    documents = [d for d in visible_documents(request.user, organization_id, 'document.query')
                 if d.processing == 'READY' and d.publication != 'ARCHIVED']
    available_ids = {str(d.id) for d in documents}
    if request.method=='GET' and conversation and not selected_ids:
        prior=conversation.messages.filter(status='DONE').order_by('-created_at').first()
        if prior and sources_accessible(request.user,prior):
            selected_ids=list(dict.fromkeys(str(v.document_id) for v in prior.dependencies.all()))
            scope='selected'
    if request.method == 'GET' and not params:
        scope = 'selected'
        selected_ids = [str(documents[0].id)] if len(documents) == 1 else []
    document_ids = selected_ids if scope == 'selected' else None
    context.update(documents=documents, selected_ids=selected_ids, scope=scope)
    if scope not in {'all', 'selected'}:
        context['error'] = 'محدودهٔ جست‌وجو معتبر نیست.'
    elif scope == 'selected' and (question or request.method == 'POST') and (not selected_ids or not set(selected_ids) <= available_ids):
        context['error'] = 'حداقل یک سند آماده و مجاز انتخاب کنید؛ ممکن است دسترسی یا وضعیت سند تغییر کرده باشد.'
    context['ai_policy_blocked'] = any(
        d.classification not in context['organization'].external_ai_classifications
        for d in documents if document_ids is None or str(d.id) in document_ids)
    try:
        context['results'] = search(request.user, organization_id, question[:4000], document_ids) if not skip_search and request.method=='GET' and question and not context.get('error') else []
    except ValidationError as exc:
        context['results']=[]
        context['error']='؛ '.join(exc.messages)
    return context,question,document_ids,conversation


def _render_chat_page(request, organization_id, context, document_ids, conversation):
    from app.core.models import Conversation
    params=request.POST if request.method=='POST' else request.GET
    context['history'] = [m for m in Message.objects.filter(conversation_id=context.get('conversation_id') or None,conversation__organization_id=organization_id,
        conversation__owner=request.user, status='DONE').select_related('conversation').order_by('-created_at')[:50]
        if not context.get('error') and sources_accessible(request.user, m)
        and (document_ids is None or all(str(v.document_id) in document_ids for v in m.dependencies.all()))]
    context['history'].reverse()
    context['request_states']=Message.objects.filter(
        conversation_id=context.get('conversation_id') or None,
        conversation__organization_id=organization_id,conversation__owner=request.user
    ).exclude(status__in=['DONE','DELETED']).order_by('-created_at')[:10]

    from app.chat.presentation import request_feedback
    from app.core.models import AIRequestAttempt
    context['request_states']=list(context['request_states'])
    attempts={}
    for attempt in AIRequestAttempt.objects.filter(message_id__in=[m.pk for m in context['request_states']]).order_by('-created_at','-id'):
        attempts.setdefault(attempt.message_id,attempt)
    for pending in context['request_states']:
        pending.feedback=request_feedback(pending,attempts.get(pending.pk))

    degraded_ids=set(AIRequestAttempt.objects.filter(message_id__in=[m.pk for m in context['history']],diagnostics__retrieval_degraded='embedding_unavailable').values_list('message_id',flat=True))
    for message in context['history']:
        message.retrieval_degraded=message.pk in degraded_ids
        message.numeric_quality_warning=any(numeric_accuracy_unverified(v.extraction_stats) for v in message.dependencies.all())
        message.visible_citations=[c for c in Chunk.objects.filter(pk__in=message.citations).select_related('version__document')
            if can(request.user,c.version.document,'document.query') and c.version.document.current_version_id==c.version_id]
        from app.chat.evidence_checks import evidence_review
        message.evidence_review=evidence_review(message.answer,[c.text for c in message.visible_citations])
    threads=[]
    archived_view=params.get('show_archived')=='1'
    context['archived_view']=archived_view
    for thread in Conversation.objects.filter(organization_id=organization_id,owner=request.user,archived=archived_view).exclude(messages__status='DELETED').order_by('-created_at')[:40]:
        latest=thread.messages.filter(status='DONE').select_related('conversation').order_by('-created_at').first()
        accessible=latest and sources_accessible(request.user,latest)
        threads.append({'id':str(thread.pk),'archived':thread.archived,'title':(thread.title or latest.question[:80]) if accessible else 'گفتگوی ناتمام یا منابع خارج از دسترس'})
    context.update(threads=threads,analysis_mode=params.get('analysis_mode','question'),conversation=conversation)
    if context.get('answer') and not context.get('error'):
        context['question']=''
    import uuid
    context['submission_token']=str(uuid.uuid4())
    return render(request, 'chat.html', context)


@login_required
@require_GET
def evidence(request, organization_id, chunk_id):
    chunk = Chunk.objects.select_related('version__document').filter(pk=chunk_id, version__document__organization_id=organization_id).first()
    if not chunk:
        raise Http404
    doc = require_document(request.user, organization_id, chunk.version.document_id, 'document.view_evidence')
    if (not can(request.user, doc, 'document.view_metadata')
            or doc.current_version_id != chunk.version_id or doc.processing != 'READY'):
        raise Http404
    context = tenant_context(request, organization_id)
    siblings=Chunk.objects.filter(version_id=chunk.version_id)
    import re
    page_match=re.fullmatch(r'(?:page:|صفحه\s+)([0-9۰-۹٠-٩]+)',chunk.locator.strip())
    context.update(pdf_page=int(page_match.group(1)) if page_match and int(page_match.group(1))>0 else None,
        can_preview_image=chunk.version.media_type in ('image/png','image/jpeg') and chunk.version.scan_status=='CLEAN',
        can_preview_pdf=chunk.version.media_type=='application/pdf' and chunk.version.scan_status=='CLEAN',
        chunk=chunk, document=doc,
        previous_chunk=siblings.filter(ordinal__lt=chunk.ordinal).order_by('-ordinal').first(),
        next_chunk=siblings.filter(ordinal__gt=chunk.ordinal).order_by('ordinal').first(),
        numeric_warning=numeric_accuracy_unverified(chunk.version.extraction_stats),
        can_download=can(request.user,doc,'document.download'),
        can_correct=can(request.user,doc,'document.correct_extraction'))
    return render(request, 'evidence.html', context)


@login_required
@require_GET
def evidence_original(request, organization_id, chunk_id):
    chunk=Chunk.objects.select_related('version__document').filter(pk=chunk_id,version__document__organization_id=organization_id).first()
    if not chunk:
        raise Http404
    doc=require_document(request.user,organization_id,chunk.version.document_id,'document.download')
    if (not can(request.user,doc,'document.view_evidence') or not can(request.user,doc,'document.view_metadata')
            or doc.current_version_id!=chunk.version_id or doc.processing!='READY'
            or chunk.version.media_type not in ('application/pdf','image/png','image/jpeg') or chunk.version.scan_status!='CLEAN'):
        raise Http404
    from app.documents.storage import exists,open_file
    if not exists(chunk.version.storage_key):
        raise Http404
    response=FileResponse(open_file(chunk.version.storage_key),as_attachment=False,
        filename=chunk.version.original_name,content_type=chunk.version.media_type)
    response['Cache-Control']='private, no-store'
    return response


@login_required
@require_GET
def graph(request, organization_id):
    context = tenant_context(request, organization_id)
    if 'graph.view' not in context['member'].role.capabilities:
        raise Http404
    docs = visible_documents(request.user, organization_id)[:100]
    labels = {}
    for document in docs:
        for label in document.labels.all():
            entry = labels.setdefault(label.normalized, {'name': label.name, 'documents': []})
            entry['documents'].append(document)
    context['groups'] = list(labels.values())[:100]
    return render(request, 'graph.html', context)


@login_required
@require_GET
def audit_view(request, organization_id):
    context = tenant_context(request, organization_id)
    if 'audit.view' not in context['member'].role.capabilities:
        raise Http404
    context['events'] = AuditEvent.objects.filter(organization_id=organization_id).order_by('-created_at')[:100]
    return render(request, 'audit.html', context)


@require_GET
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
        return JsonResponse({'status': 'ok', 'ai_enabled': settings.AI_FEATURES_ENABLED,
                             'release': 'development-slice'})
    except Exception:
        return JsonResponse({'status': 'unavailable'}, status=503)


@login_required
@require_GET
def documents_api(request, organization_id):
    documents = visible_documents(request.user, organization_id)
    return JsonResponse({'results': [{'id': str(d.id), 'title': d.title, 'processing': d.processing,
        'publication': d.publication} for d in documents[:100]], 'count': len(documents)})


@login_required
@require_GET
def search_api(request, organization_id):
    try:
        from app.retrieval.transactions import retrieval_transaction
        results = retrieval_transaction(request.user,organization_id,
            lambda: search(request.user, organization_id, request.GET.get('q', '')[:4000]))
    except ValidationError as exc:
        return JsonResponse({'error': exc.messages}, status=503)
    return JsonResponse({'mode': 'hybrid' if settings.SEMANTIC_SEARCH_ENABLED else 'lexical_only', 'results': [{'chunk_id': str(c.id),
        'document_id': str(c.version.document_id), 'version_id': str(c.version_id),
        'locator': c.locator, 'text': c.text} for c in results]})
