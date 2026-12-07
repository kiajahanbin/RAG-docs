from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from app.core.models import Job, Outbox


def dispatch(limit=100):
    from app.ingestion.tasks import process_document
    delivered = 0
    for identifier in list(Outbox.objects.filter(delivered_at__isnull=True).order_by('created_at').values_list('id', flat=True)[:limit]):
        with transaction.atomic():
            event = Outbox.objects.select_for_update().get(pk=identifier)
            if event.delivered_at:
                continue
            event.attempts += 1
            event.save(update_fields=['attempts'])
            process_document.delay(str(event.job_id))
            event.delivered_at = timezone.now()
            event.save(update_fields=['delivered_at'])
            delivered += 1
    return delivered


@transaction.atomic
def recover_expired_jobs():
    jobs = Job.objects.select_for_update().filter(status='RUNNING', lease_until__lt=timezone.now())
    count = 0
    for job in jobs:
        doc = job.version.document
        if doc.lifecycle != 'ACTIVE' or doc.revision != job.expected_revision:
            job.status = 'CANCELLED'
        else:
            job.status, job.error_code = 'FAILED', 'LEASE_EXPIRED'
            if doc.pending_version_id != job.version_id:
                doc.processing = 'FAILED'
                doc.save(update_fields=['processing'])
            Outbox.objects.update_or_create(job=job, defaults={'delivered_at': None})
        job.save(update_fields=['status', 'error_code'])
        count += 1
    return count

@transaction.atomic
def reconcile_pending_jobs(limit=100):
    """Re-deliver only jobs never claimed, after a bounded broker grace period."""
    cutoff=timezone.now()-timedelta(minutes=5)
    jobs=Job.objects.select_for_update(skip_locked=True,of=('self',)).filter(
        status='PENDING',created_at__lt=cutoff,version__document__organization__active=True,
        version__document__owner__is_active=True).select_related('version__document')[:limit]
    count=0
    for job in jobs:
        doc=job.version.document
        if doc.lifecycle!='ACTIVE' or doc.revision!=job.expected_revision:
            job.status='CANCELLED';job.save(update_fields=['status']);continue
        event,created=Outbox.objects.get_or_create(job=job)
        if not created and event.delivered_at and event.delivered_at<cutoff:
            if event.attempts>=5:
                job.status='FAILED';job.error_code='QUEUE_UNCLAIMED';job.save(update_fields=['status','error_code'])
            else:
                event.delivered_at=None;event.save(update_fields=['delivered_at']);count+=1
        elif created:
            count+=1
    return count
