"""Database-backed chat queue; broker messages contain identifiers only."""
import json
from datetime import timedelta
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone
from app.core.models import AIRequestAttempt, Message
from app.tenancy.context import database_context


def enqueue(user, organization_id, question, document_ids=None, **options):
    from .services import prepare_answer
    from app.retrieval.transactions import retrieval_transaction

    def prepare():
        result = prepare_answer(user, organization_id, question, document_ids, **options)
        if 'request' not in result:
            return result
        # Store evidence atomically with the pending message; never put it in Redis.
        from app.retrieval.transactions import retrieval_degraded
        if retrieval_degraded():
            result['retrieval_degraded']='embedding_unavailable'
        payload = json.loads(json.dumps(result, cls=DjangoJSONEncoder))
        Message.objects.filter(pk=result['message']).update(queue_state='QUEUED', queue_payload=payload)
        AIRequestAttempt.objects.filter(pk=result['attempt']).update(status='PENDING')
        return {'queued': True, 'conversation_id': str(result['conversation']), 'message_id': str(result['message'])}

    return retrieval_transaction(user, organization_id, prepare)


def process_request(message_id):
    from .services import execute_prepared, ChatError
    from .long_summary import check_sources
    from .capacity import ensure_capacity, ProviderCooldown
    if not settings.CHAT_QUEUE_ENABLED:
        return 'DISABLED'
    # A committed claim prevents broker redelivery from calling the provider twice.
    with transaction.atomic():
        message = Message.objects.select_for_update().filter(pk=message_id,queue_state='QUEUED').first()
        if not message:
            return 'SKIPPED'
        if message.status != 'PENDING':
            message.queue_state='STOPPED'; message.queue_payload={}
            message.save(update_fields=['queue_state','queue_payload'])
            return 'STOPPED'
        prepared=message.queue_payload
        message.queue_state='RUNNING'; message.queue_started_at=timezone.now()
        message.save(update_fields=['queue_state','queue_started_at'])
    message=Message.objects.select_related('conversation__owner').get(pk=message_id)
    user=message.conversation.owner
    organization_id=message.conversation.organization_id
    try:
        with database_context(organization_id,user.pk,'document.query'):
            check_sources(user,organization_id,prepared)
            if not settings.AI_FEATURES_ENABLED or prepared['request']['model'] != settings.CHAT_MODEL:
                raise ChatError('AI configuration changed while queued.')
            ensure_capacity(organization_id,settings.CHAT_MODEL,user.pk)
            AIRequestAttempt.objects.filter(pk=prepared['attempt'],status='PENDING').update(status='SENT',created_at=timezone.now())
        execute_prepared(user,organization_id,prepared)
        return 'DONE'
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning('Chat queue execution failed (%s)',type(exc).__name__)
        # Do not log source text, raw provider exceptions or secrets.
        with database_context(organization_id,user.pk,'document.query'):
            current=Message.objects.select_for_update().get(pk=message_id)
            if str(current.queue_payload.get('attempt')) != str(prepared['attempt']):
                return 'SUPERSEDED'
            Message.objects.filter(pk=message_id,status='PENDING').update(status='FAILED')
            AIRequestAttempt.objects.filter(message_id=message_id,status='SENT').update(status='UNKNOWN',error_code='QUEUE_INTERRUPTED')
            diagnostic = {'error_code': 'PROVIDER_COOLDOWN', 'retry_after': exc.retry_after} if isinstance(exc, ProviderCooldown) else {'error_code': 'QUEUE_PREFLIGHT_FAILED'}
            AIRequestAttempt.objects.filter(message_id=message_id,status='PENDING').update(status='FAILED',**diagnostic)
        return 'FAILED'
    finally:
        with database_context(organization_id,user.pk,'document.query'):
            current=Message.objects.select_for_update().filter(pk=message_id,queue_state='RUNNING').first()
            if current and str(current.queue_payload.get('attempt'))==str(prepared['attempt']):
                from .checkpoints import pause_or_clear
                pause_or_clear(current,user,organization_id)


def dispatch_requests(limit=20):
    if not settings.CHAT_QUEUE_ENABLED:
        return 0
    from .tasks import answer_request
    ids=list(Message.objects.filter(queue_state='QUEUED',status='PENDING').order_by('created_at').values_list('pk',flat=True)[:limit])
    for key in ids:
        answer_request.delay(str(key))
    return len(ids)


@transaction.atomic
def recover_requests(limit=100):
    # Never retry a claimed request: a dead worker may already have incurred cost.
    cutoff=timezone.now()-timedelta(minutes=45)
    rows=Message.objects.select_for_update(skip_locked=True).filter(queue_state='RUNNING',queue_started_at__lt=cutoff).order_by('queue_started_at')[:limit]
    count=0
    for message in rows:
        if message.status=='PENDING':
            message.status='FAILED'
        message.save(update_fields=['status'])
        if message.queue_payload.get('request'):
            from .checkpoints import pause_or_clear
            user=message.conversation.owner
            with database_context(message.conversation.organization_id,user.pk,'document.query'):
                pause_or_clear(message,user,message.conversation.organization_id)
        else:
            message.queue_state='STOPPED';message.queue_payload={}
            message.save(update_fields=['queue_state','queue_payload'])
        AIRequestAttempt.objects.filter(message=message,status='SENT').update(status='UNKNOWN',error_code='QUEUE_INTERRUPTED')
        AIRequestAttempt.objects.filter(message=message,status='PENDING').update(status='FAILED',error_code='QUEUE_INTERRUPTED')
        count+=1
    # Erased/cancelled/revoked queued items do not retain a second evidence copy.
    Message.objects.filter(queue_state='QUEUED').exclude(status='PENDING').update(queue_state='STOPPED',queue_payload={})
    return count
