from django.core.management.base import BaseCommand,CommandError
from django.contrib.auth import get_user_model
from app.authorization.services import visible_documents
from app.tenancy.context import database_context
from app.retrieval.semantic import index_version


class Command(BaseCommand):
    help='Index authorized current documents with the configured embedding model.'
    def add_arguments(self,parser):
        parser.add_argument('--organization',required=True)
        parser.add_argument('--username',required=True)
    def handle(self,*args,**options):
        user=get_user_model().objects.get(username=options['username'],is_active=True)
        total=0
        with database_context(options['organization'],user.pk,'document.query'):
            versions=[doc.current_version_id for doc in visible_documents(user,options['organization'],'document.query')
                      if doc.processing=='READY' and doc.current_version_id]
        for version_id in versions:
            total+=index_version(user,options['organization'],version_id)
        self.stdout.write(f'Indexed {total} authorized chunks.')
