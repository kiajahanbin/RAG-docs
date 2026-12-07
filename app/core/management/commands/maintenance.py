from django.core.management.base import BaseCommand
from app.core.models import DeletionRecord
from app.documents.lifecycle import execute_purge
from app.ingestion.outbox import dispatch, recover_expired_jobs


class Command(BaseCommand):
    help = 'Recover expired jobs, complete requested purges, and optionally dispatch outbox.'

    def add_arguments(self, parser):
        parser.add_argument('--dispatch', action='store_true')

    def handle(self, *args, **options):
        count = recover_expired_jobs()
        purged = 0
        for record in DeletionRecord.objects.filter(completed=False):
            execute_purge(record.document_id)
            purged += 1
        dispatched = dispatch() if options['dispatch'] else 0
        self.stdout.write(f'Recovered {count}; completed purges {purged}; dispatched {dispatched}.')
