from datetime import timedelta
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import render,redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from app.authorization.services import membership
from app.core.models import Ticket,TicketReply,Membership,Notification
from app.core.views import tenant_context
from app.documents.services import audit


@transaction.atomic
def update_ticket(user,organization_id,identifier,data):
    member=membership(user,organization_id)
    ticket=Ticket.objects.select_for_update().filter(pk=identifier,organization_id=organization_id).first()
    manager='support.manage' in member.role.capabilities
    if not ticket or (ticket.owner_id!=user.pk and not manager):
        raise Http404
    text=data.get('text','').strip()
    if len(text)>5000:
        raise ValidationError('متن پاسخ بیش از حد مجاز است.')
    if manager:
        status=data.get('status',ticket.status)
        if status not in {'OPEN','IN_PROGRESS','WAITING','CLOSED'}:
            raise ValidationError('وضعیت نامعتبر است.')
        assignee_id=data.get('assignee') or None
        if assignee_id:
            assignee=Membership.objects.filter(user_id=assignee_id,organization_id=organization_id,active=True,user__is_active=True).select_related('role').first()
            if not assignee or 'support.manage' not in assignee.role.capabilities:
                raise ValidationError('مسئول باید عضو فعال پشتیبانی همین سازمان باشد.')
        ticket.assignee_id=assignee_id
        ticket.status=status
    elif text:
        ticket.status='OPEN'
    if text:
        TicketReply.objects.create(ticket=ticket,author=user,text=text)
    ticket.updated_at=timezone.now()
    ticket.save()
    recipients={ticket.owner_id,ticket.assignee_id}-{user.pk,None}
    for recipient in recipients:
        Notification.objects.create(organization_id=organization_id,user_id=recipient,text='تیکت پشتیبانی به‌روزرسانی شد.')
    audit(organization_id,user,'ticket.update',ticket.pk)
    return ticket


@login_required
@require_http_methods(['GET','POST'])
def desk(request,organization_id):
    context=tenant_context(request,organization_id)
    manager='support.manage' in context['member'].role.capabilities
    query=request.GET.get('q','')[:150]
    tickets=Ticket.objects.filter(organization_id=organization_id).select_related('owner','assignee')
    if not manager:
        tickets=tickets.filter(owner=request.user)
    if request.method=='POST':
        try:
            update_ticket(request.user,organization_id,request.POST.get('ticket'),request.POST)
            messages.success(request,'تیکت به‌روزرسانی شد.')
            return redirect('support-desk',organization_id=organization_id)
        except (ValidationError,ValueError) as exc:
            messages.error(request,'؛ '.join(exc.messages) if isinstance(exc,ValidationError) else 'شناسه نامعتبر است.')
    if query:
        tickets=tickets.filter(Q(subject__icontains=query)|Q(body__icontains=query))
    state=request.GET.get('status','')
    if state in {'OPEN','IN_PROGRESS','WAITING','CLOSED'}:
        tickets=tickets.filter(status=state)
    from django.core.paginator import Paginator
    agents=[m.user for m in Membership.objects.filter(organization_id=organization_id,active=True,user__is_active=True).select_related('role','user') if 'support.manage' in m.role.capabilities]
    context.update(tickets=Paginator(tickets.order_by('-updated_at'),20).get_page(request.GET.get('page')),agents=agents,manager=manager,query=query,state=state,now=timezone.now())
    return render(request,'products/support.html',context)
