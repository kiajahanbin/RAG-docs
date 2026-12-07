import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections, connections
from app.ingestion.outbox import dispatch, recover_expired_jobs, reconcile_pending_jobs


class Command(BaseCommand):
    help = 'Run one local scheduler; durable outbox makes duplicate dispatch harmless.'

    def handle(self, *args, **options):
        while True:
            try:
                close_old_connections()
                from app.billing.periods import advance_due
                advance_due()
                from app.core.models import Challenge
                from django.utils import timezone
                expired = list(Challenge.objects.filter(expires_at__lt=timezone.now()).values_list('pk', flat=True)[:1000])
                Challenge.objects.filter(pk__in=expired).delete()
                recover_expired_jobs()
                reconcile_pending_jobs()
                from app.chat.recovery import recover_interrupted_attempts
                recover_interrupted_attempts()
                dispatch()
                from app.chat.queue import recover_requests, dispatch_requests
                recover_requests()
                dispatch_requests()
                from app.reports.tasks import dispatch_reports
                dispatch_reports()
                from app.core.health import beat
                from app.ingestion.tasks import heartbeat
                beat('scheduler')
                heartbeat.delay()
                from app.core.models import DeletionRecord
                from app.documents.lifecycle import execute_purge
                from django.core.exceptions import ValidationError
                for record in DeletionRecord.objects.filter(completed=False)[:20]:
                    try:
                        execute_purge(record.document_id)
                    except ValidationError:
                        pass  # A retention hold keeps the request pending.
            except Exception:
                connections.close_all()
                # No exception body: broker errors can contain credentials.
                self.stderr.write('Outbox dispatch unavailable; retrying in 5 seconds.')
            time.sleep(5)
