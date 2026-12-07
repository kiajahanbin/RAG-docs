"""Classify abandoned provider calls without retrying or inventing a cost."""
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from app.core.models import AIRequestAttempt, Message


@transaction.atomic
def recover_interrupted_attempts(limit=100):
    cutoff=timezone.now()-timedelta(minutes=10)
    attempts=AIRequestAttempt.objects.select_for_update(skip_locked=True).filter(
        status='SENT',created_at__lt=cutoff).order_by('created_at')[:limit]
    count=0
    for attempt in attempts:
        attempt.status='UNKNOWN'
        attempt.error_code='CALL_INTERRUPTED'
        attempt.save(update_fields=['status','error_code'])
        Message.objects.filter(pk=attempt.message_id,status='PENDING').update(status='FAILED')
        count+=1
    return count
