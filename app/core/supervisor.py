"""Platform operations without document-content access."""
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from app.accounts.security import recent_mfa
from app.core.models import (PlatformSupervisor, PlatformAuditEvent, MFADevice, Organization,
    Document, Job, AIRequestAttempt, ProviderCapability, AccountSession, Outbox)


def is_supervisor(user):
    return user.is_authenticated and PlatformSupervisor.objects.filter(
        user_id=user.pk, active=True, user__is_active=True).exists()


def platform_context(request):
    return {'platform_supervisor': is_supervisor(request.user),
            'billing_enabled': settings.BILLING_ENABLED}


@transaction.atomic
def change_status(actor, kind, identifier, enabled, reason):
    from .lifecycle import authorize
    authorize(actor,reason)
    if kind == 'organization':
        target = Organization.objects.select_for_update().get(pk=identifier)
        if enabled and (target.archived_at or target.deleted_at):
            raise ValidationError('سازمان بایگانی‌شده باید از مسیر بازیابی فعال شود.')
        target.active = enabled
        target.policy_revision += 1
        target.save(update_fields=['active', 'policy_revision'])
    elif kind == 'user':
        target = get_user_model().objects.select_for_update().get(pk=identifier)
        if target.pk == actor.pk or PlatformSupervisor.objects.filter(user=target, active=True).exists():
            raise ValidationError('حساب خود یا supervisor دیگر را از این صفحه نمی‌توان تعلیق کرد.')
        from app.core.models import UserTombstone
        if UserTombstone.objects.filter(user=target).exists():
            raise ValidationError('حساب حذف‌شده قابل فعال‌سازی نیست.')
        target.is_active = enabled
        target.save(update_fields=['is_active'])
        if not enabled:
            records = AccountSession.objects.filter(user=target)
            Session.objects.filter(session_key__in=records.values('session_key')).delete()
            records.update(revoked_at=timezone.now())
    else:
        raise ValidationError('عملیات نامعتبر است.')
    PlatformAuditEvent.objects.create(actor=actor, action=kind + ('.enable' if enabled else '.disable'),
                                      target=str(target.pk), reason=reason.strip())


@login_required
@require_http_methods(['GET', 'POST'])
def dashboard(request):
    if not is_supervisor(request.user):
        raise Http404
    if not MFADevice.objects.filter(user=request.user, confirmed=True).exists() or not recent_mfa(request):
        messages.info(request, 'برای ورود به پنل supervisor، کد تأیید دومرحله‌ای را در امنیت حساب وارد کنید.')
        request.session['security_next']=request.path
        return redirect('security')
    if request.method == 'POST':
        try:
            if request.POST.get('enabled') not in {'0', '1'}:
                raise ValidationError('وضعیت نامعتبر است.')
            change_status(request.user, request.POST.get('kind'), request.POST.get('target'),
                          request.POST['enabled'] == '1', request.POST.get('reason', ''))
            messages.success(request, 'تغییر ذخیره و در رخدادهای مدیریتی ثبت شد.')
        except (ValidationError, ValueError, Organization.DoesNotExist, get_user_model().DoesNotExist):
            messages.error(request, 'تغییر انجام نشد؛ هدف و علت را بررسی کنید. تعلیق حساب supervisor مجاز نیست.')
        return redirect('supervisor')
    users = get_user_model().objects.filter(usertombstone__isnull=True).order_by('username')
    organizations = Organization.objects.filter(deleted_at__isnull=True).order_by('name')
    query=request.GET.get('q','').strip()[:150]
    state=request.GET.get('state','')
    if query:
        users=users.filter(Q(username__icontains=query)|Q(email__icontains=query)|Q(first_name__icontains=query)|Q(last_name__icontains=query))
        organizations=organizations.filter(name__icontains=query)
    if state in {'active','inactive'}:
        users=users.filter(is_active=state=='active')
        organizations=organizations.filter(active=state=='active')
    from app.core.health import snapshot
    health,queue_age=snapshot()
    from app.providers.routing import managed_ready
    ready=managed_ready('chat',settings.CHAT_MODEL)
    return render(request, 'supervisor.html', {
        'service_health':health,'queue_age':queue_age,
        'query':query, 'state':state,
        'organization_count': organizations.count(), 'user_count': users.count(),
        'document_count': Document.objects.exclude(lifecycle='PURGED').count(),
        'organizations': Paginator(organizations, 20).get_page(request.GET.get('org_page')),
        'accounts': Paginator(users, 20).get_page(request.GET.get('user_page')),
        'events': Paginator(PlatformAuditEvent.objects.select_related('actor').order_by('-created_at'), 30).get_page(request.GET.get('event_page')),
        'supervisor_ids': set(PlatformSupervisor.objects.filter(active=True).values_list('user_id', flat=True)),
        'jobs': Job.objects.values('status').annotate(total=Count('id')).order_by('status'),
        'ai_attempts': AIRequestAttempt.objects.values('status').annotate(total=Count('id')).order_by('status'),
        'outbox_pending': Outbox.objects.filter(delivered_at__isnull=True).count(),
        'ai_enabled': settings.AI_FEATURES_ENABLED, 'chat_model': settings.CHAT_MODEL,
        'provider_verified': ready if ready is not None else ProviderCapability.objects.filter(model=settings.CHAT_MODEL, role='chat').exists(),
    })
