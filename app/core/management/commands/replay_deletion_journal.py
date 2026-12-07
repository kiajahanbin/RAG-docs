import json
from pathlib import Path
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from app.core.models import DeletionRecord,Document
from app.documents.lifecycle import execute_purge


class Command(BaseCommand):
    help='Reapply an authenticated newer deletion journal before reopening a restored database.'
    def add_arguments(self,parser):
        parser.add_argument('journal')
    def handle(self,*args,**options):
        from app.accounts.security import cipher
        rows=json.loads(cipher().decrypt(Path(options['journal']).read_bytes()))
        applied=0
        for row in rows:
            with transaction.atomic():
                doc=Document.objects.select_for_update().filter(pk=row['document_id']).first()
                if not doc:
                    continue
                keys=list(dict.fromkeys(row['keys']+list(doc.versions.values_list('storage_key',flat=True))))
                DeletionRecord.objects.update_or_create(document_id=doc.pk,defaults={
                    'organization_id':doc.organization_id,'keys':keys,'completed':False})
                doc.lifecycle='PURGE_PENDING'
                if row['completed']:
                    # A newer completed deletion is authoritative over an old backup's hold.
                    doc.retention_hold=False
                doc.save(update_fields=['lifecycle','retention_hold'])
            if row['completed']:
                execute_purge(doc.pk)
            applied+=1
        self.stdout.write(f'Reapplied {applied} deletion tombstones.')
