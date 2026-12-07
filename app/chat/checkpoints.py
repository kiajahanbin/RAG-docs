"""Private section checkpoints: explicit resume, fresh authorization, no automatic replay."""
from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from app.core.models import Message, AIRequestAttempt, Organization
from app.authorization.services import membership


def pause_or_clear(message, user, organization_id):
    from .long_summary import check_sources
    if message.queue_payload.get('request') and message.status in {'FAILED','INVALID_RESPONSE'}:
        try:
            check_sources(user,organization_id,message.queue_payload,allowed_statuses=('FAILED','INVALID_RESPONSE'))
        except Exception:
            pass
        else:
            message.queue_state='PAUSED'
            message.save(update_fields=['queue_state'])
            return
    message.queue_state='FINISHED';message.queue_payload={}
    message.save(update_fields=['queue_state','queue_payload'])


@transaction.atomic
def resume_request(user, organization_id, message_id, acknowledge_cost=False):
    from .services import ChatError
    from .long_summary import check_sources
    from .capacity import ensure_capacity
    membership(user,organization_id)
    org=Organization.objects.select_for_update().get(pk=organization_id)
    message=get_object_or_404(Message.objects.select_for_update(),pk=message_id,
        conversation__organization_id=organization_id,conversation__owner=user,conversation__archived=False)
    if message.queue_state!='PAUSED' or not message.queue_payload.get('request'):
        raise ChatError('این درخواست قابل ادامه نیست یا قبلاً برای ادامه ثبت شده است.')
    prepared=dict(message.queue_payload)
    check_sources(user,organization_id,prepared,allowed_statuses=('FAILED','INVALID_RESPONSE'))
    if not settings.CHAT_QUEUE_ENABLED or not settings.AI_FEATURES_ENABLED or prepared['request']['model']!=settings.CHAT_MODEL:
        raise ChatError('تنظیمات مدل تغییر کرده است؛ پرسش تازه‌ای ثبت کنید.')
    if not acknowledge_cost:
        raise ChatError('برای ادامه، هزینهٔ مراحل باقی‌مانده و احتمال تکرار مرحلهٔ ناموفق را تأیید کنید.')
    ensure_capacity(organization_id,settings.CHAT_MODEL,user.pk)
    month=timezone.now().replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    if AIRequestAttempt.objects.filter(message__conversation__organization=org,created_at__gte=month).count()>=org.ai_monthly_limit:
        raise ChatError('سهمیهٔ سازمان برای ادامه کافی نیست.')
    attempt=AIRequestAttempt.objects.create(message=message,model=settings.CHAT_MODEL,status='PENDING')
    prepared['attempt']=str(attempt.pk)
    message.queue_payload=prepared;message.queue_state='QUEUED';message.status='PENDING'
    message.queue_started_at=None
    message.save(update_fields=['queue_payload','queue_state','status','queue_started_at'])
    from app.documents.services import audit
    audit(organization_id,user,'conversation.analysis_resumed',message.pk)
    return message.conversation_id
