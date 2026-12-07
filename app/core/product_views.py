"""Server-rendered product modules. All mutations are CSRF-protected POSTs."""
import json
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_GET
from app.accounts.security import recent_mfa
from app.authorization.policy import PERMISSIONS
from app.authorization.services import can, membership, require_document, visible_documents
from app.core.models import Comment, Favorite, GraphEdge, Invoice, LedgerEntry, Membership, Notification, Report, Role, Team, Ticket, WorkflowDefinition, WorkflowInstance
from app.documents.services import storage_path
from app.tenancy.services import change_member, create_role, create_team, require_capability, set_external_policy, transfer_ownership
from .views import tenant_context


@login_required
@require_GET
def graph_data(request, organization_id):
    import hashlib
    from app.core.models import GraphEntity
    from app.knowledge_graph.services import edge_visible
    require_capability(request.user, organization_id, 'graph.view')
    exporting = request.GET.get('export') == '1'
    if exporting:
        require_capability(request.user, organization_id, 'graph.export')
    docs = visible_documents(request.user, organization_id)[:100]
    allowed_ids = {str(d.id) for d in docs}
    nodes = [{'id': str(d.id), 'label': d.title, 'kind': 'document'} for d in docs]
    edges, labels = [], {}
    for doc in docs:
        for label in doc.labels.all():
            identifier = 'label-' + hashlib.sha256(label.normalized.encode()).hexdigest()[:16]
            if identifier not in labels and len(labels) < 100:
                labels[identifier] = {'id': identifier, 'label': label.name, 'kind': 'label'}
            if identifier in labels:
                edges.append({'source': str(doc.id), 'target': identifier, 'kind': 'HAS_LABEL'})
    nodes += list(labels.values())
    for edge in GraphEdge.objects.filter(organization_id=organization_id, status__in=['PROPOSED', 'APPROVED']).select_related('source_document', 'target_document')[:300]:
        if str(edge.source_document_id) in allowed_ids and str(edge.target_document_id) in allowed_ids and edge_visible(request.user, edge):
            edges.append({'source': str(edge.source_document_id), 'target': str(edge.target_document_id),
                'kind': edge.kind, 'status': edge.status})
    for entity in GraphEntity.objects.filter(organization_id=organization_id)[:100]:
        facts = [f for f in entity.facts.select_related('source__version__document')
                 if can(request.user, f.source.version.document, 'document.query')
                 and f.source.version.document.current_version_id == f.source.version_id]
        if facts and len(nodes) < 300:
            nodes.append({'id': str(entity.id), 'label': next((f.value for f in facts if f.key == 'name'), entity.kind),
                'kind': entity.kind, 'facts': [{'key': f.key, 'value': f.value} for f in facts]})
    response = JsonResponse({'nodes': nodes, 'edges': edges})
    if exporting:
        response['Content-Disposition'] = 'attachment; filename="authorized-graph.json"'
    return response


def fail(request, error):
    messages.error(request, '؛ '.join(error.messages) if isinstance(error, ValidationError) else 'اطلاعات واردشده معتبر نیست.')


@login_required
@require_http_methods(['GET', 'POST'])
def organization_admin(request, organization_id):
    actor = require_capability(request.user, organization_id, 'members.manage')
    if request.method == 'POST':
        if not recent_mfa(request):
            messages.error(request, 'برای مدیریت اعضا و سیاست‌ها، ابتدا هویت خود را در امنیت حساب تأیید کنید.')
            request.session['security_next']=request.path
            return redirect('security')
        try:
            action = request.POST.get('action')
            if action == 'role':
                create_role(request.user, organization_id, request.POST.get('name', ''), request.POST.getlist('capabilities'))
            elif action == 'invite':
                from app.accounts.invitations import invite
                url = invite(request.user, organization_id, request.POST.get('email', ''), request.POST.get('role'))
                messages.success(request, 'پیوند دعوت سه‌روزه؛ فقط با گیرندهٔ موردنظر به اشتراک بگذارید: ' + url)
            elif action == 'member':
                change_member(request.user, organization_id, int(request.POST['member']), int(request.POST['role']),
                    active=request.POST.get('active') == 'on', successor_id=request.POST.get('successor') or None)
            elif action == 'transfer':
                transfer_ownership(request.user, organization_id, int(request.POST['successor']))
            elif action == 'team':
                create_team(request.user, organization_id, request.POST.get('name', ''), [int(x) for x in request.POST.getlist('members')])
            elif action == 'policy':
                set_external_policy(request.user, organization_id, [int(x) for x in request.POST.getlist('classifications')], request.POST.get('reason', ''))
            else:
                raise ValidationError('عملیات مجاز نیست.')
            messages.success(request, 'تغییرات ثبت شد.')
        except (ValidationError, ValueError, KeyError) as error:
            fail(request, error)
        return redirect('organization-admin', organization_id=organization_id)
    context = tenant_context(request, organization_id)
    context.update(members=Membership.objects.filter(organization_id=organization_id).select_related('user', 'role'),
        roles=Role.objects.filter(organization_id=organization_id), permissions=sorted(set(actor.role.capabilities) & PERMISSIONS),
        teams=Team.objects.filter(organization_id=organization_id))
    return render(request, 'products/organization.html', context)


@login_required
@require_http_methods(['GET', 'POST'])
def workflows(request, organization_id):
    from app.workflows.services import advance, publish_definition, start
    context = tenant_context(request, organization_id)
    if request.method == 'POST':
        try:
            action = request.POST.get('action')
            if action == 'create':
                states = [x.strip() for x in request.POST.get('states', '').replace('،', ',').split(',') if x.strip()]
                data = {'states': states, 'initial': states[0] if states else '', 'transitions': [
                    {'from': a, 'to': b, 'permission': 'document.approve'} for a, b in zip(states, states[1:])]}
                publish_definition(request.user, organization_id, request.POST.get('name', ''), data)
            elif action == 'start':
                start(request.user, organization_id, request.POST.get('definition'), request.POST.get('document'))
            elif action == 'advance':
                advance(request.user, organization_id, request.POST.get('instance'), request.POST.get('target'),
                    int(request.POST.get('revision', '0')), request.POST.get('reason', ''))
            else:
                raise ValidationError('عملیات نامعتبر است.')
            messages.success(request, 'فرایند به‌روزرسانی شد.')
        except (ValidationError, ValueError) as error:
            fail(request, error)
        return redirect('workflows', organization_id=organization_id)
    docs = visible_documents(request.user, organization_id)
    instances = list(WorkflowInstance.objects.filter(document_id__in=[d.id for d in docs]).select_related('definition', 'document'))
    for instance in instances:
        instance.targets = [x['to'] for x in instance.definition.definition['transitions'] if x['from'] == instance.state]
    context.update(documents=docs, instances=instances, definitions=WorkflowDefinition.objects.filter(organization_id=organization_id, published=True, retired=False))
    return render(request, 'products/workflows.html', context)


@login_required
@require_http_methods(['GET', 'POST'])
def billing(request, organization_id):
    from django.conf import settings
    if not settings.BILLING_ENABLED:
        raise Http404
    from app.billing.services import create_invoice, record_receipt
    require_capability(request.user, organization_id, 'billing.manage')
    if request.method == 'POST':
        if not recent_mfa(request):
            request.session['security_next']=request.path
            return redirect('security')
        try:
            if request.POST.get('action') == 'create':
                create_invoice(request.user, organization_id, int(request.POST.get('amount', '0')),
                    request.POST.get('currency', ''), request.POST.get('description', ''))
            elif request.POST.get('action') == 'receipt':
                record_receipt(request.user, organization_id, request.POST.get('invoice'), request.POST.get('reference', ''))
            else:
                raise ValidationError('عملیات نامعتبر است.')
            messages.success(request, 'سند مالی ثبت شد.')
        except (ValidationError, ValueError, Invoice.DoesNotExist) as error:
            fail(request, error)
        return redirect('billing', organization_id=organization_id)
    context = tenant_context(request, organization_id)
    context.update(invoices=Invoice.objects.filter(organization_id=organization_id).order_by('-created_at'),
        ledger=LedgerEntry.objects.filter(organization_id=organization_id).order_by('-created_at')[:100])
    return render(request, 'products/billing.html', context)


@login_required
@require_http_methods(['GET', 'POST'])
def reports(request, organization_id):
    from app.reports.services import COLUMNS, create_report, report_accessible
    require_capability(request.user, organization_id, 'report.view')
    if request.method == 'POST':
        try:
            create_report(request.user, organization_id, request.POST.get('name', ''),
                request.POST.get('format', ''), request.POST.getlist('columns'), queued=True)
            messages.success(request, 'گزارش در صف تولید قرار گرفت؛ پس از آماده‌شدن تا ۲۴ ساعت قابل دریافت است.')
        except (ValidationError, ValueError) as error:
            fail(request, error)
        return redirect('reports', organization_id=organization_id)
    context = tenant_context(request, organization_id)
    context.update(columns=COLUMNS.items(), reports=[r for r in Report.objects.filter(organization_id=organization_id,
        owner=request.user).order_by('-created_at')[:100] if report_accessible(request.user, r)])
    return render(request, 'products/reports.html', context)


@login_required
@require_GET
def report_download(request, organization_id, report_id):
    from app.reports.services import report_accessible
    report = Report.objects.filter(pk=report_id, organization_id=organization_id, status='READY').first()
    if not report or not report_accessible(request.user, report):
        raise Http404
    from app.documents.storage import exists,open_file
    if not exists(report.storage_key):
        raise Http404
    return FileResponse(open_file(report.storage_key), as_attachment=True, filename=f'report-{report.id}.{report.format}')


@login_required
@require_http_methods(['GET', 'POST'])
def collaboration(request, organization_id):
    context = tenant_context(request, organization_id)
    if request.method == 'POST':
        try:
            action = request.POST.get('action')
            if action in {'comment', 'favorite'}:
                doc = require_document(request.user, organization_id, request.POST.get('document'), 'document.read')
                if action == 'comment':
                    text = request.POST.get('text', '').strip()
                    if not 1 <= len(text) <= 4000:
                        raise ValidationError('نظر باید بین ۱ تا ۴۰۰۰ نویسه باشد.')
                    Comment.objects.create(document=doc, author=request.user, text=text)
                else:
                    item, created = Favorite.objects.get_or_create(document=doc, user=request.user)
                    if not created:
                        item.delete()
            elif action == 'ticket':
                subject, body = request.POST.get('subject', '').strip(), request.POST.get('body', '').strip()
                if not subject or len(subject) > 150 or not body or len(body) > 5000:
                    raise ValidationError('عنوان و متن تیکت را در اندازهٔ مجاز وارد کنید.')
                Ticket.objects.create(organization_id=organization_id, owner=request.user, subject=subject, body=body, due_at=timezone.now()+timedelta(hours=48))
            else:
                raise ValidationError('عملیات نامعتبر است.')
            messages.success(request, 'ثبت شد.')
        except (ValidationError, ValueError) as error:
            fail(request, error)
        return redirect('collaboration', organization_id=organization_id)
    docs = visible_documents(request.user, organization_id, 'document.read')
    context.update(documents=docs, comments=Comment.objects.filter(document_id__in=[d.id for d in docs]).select_related('document', 'author').order_by('-created_at')[:100],
        tickets=Ticket.objects.filter(organization_id=organization_id, owner=request.user).order_by('-created_at'),
        favorites=Favorite.objects.filter(user=request.user, document_id__in=[d.id for d in docs]).select_related('document'))
    return render(request, 'products/collaboration.html', context)
