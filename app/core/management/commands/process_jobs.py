from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from app.core.models import Job
from app.ingestion.services import process_job


class Command(BaseCommand):
    help = 'Process pending local-development jobs. Never enables production parsing.'

    def add_arguments(self, parser):
        parser.add_argument('--retry-failed', action='store_true')

    def handle(self, *args, **options):
        if not settings.LOCAL_PROCESSING_ENABLED or settings.PRODUCTION:
            raise CommandError('Set LOCAL_PROCESSING_ENABLED=true only in development. Isolated production processing is not implemented.')
        states = ['PENDING', 'FAILED'] if options['retry_failed'] else ['PENDING']
        ids = list(Job.objects.filter(status__in=states).values_list('id', flat=True)[:100])
        for identifier in ids:
            self.stdout.write(f'{identifier}: {process_job(identifier)}')
