"""Explicit live regression on a selected authorized document; preserves cost history."""
import json
import time
from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from app.authorization.services import membership, can
from app.chat.services import ask, ChatError
from app.core.models import Conversation, Document, Chunk
from app.tenancy.context import database_context


class Command(BaseCommand):
    help='Run the reported tax-document questions, preserve attempts, archive test conversations. Incurs API calls.'

    def add_arguments(self, parser):
        parser.add_argument('--username',required=True)
        parser.add_argument('--organization',required=True)
        parser.add_argument('--document',required=True)
        parser.add_argument('--output',required=True)
        parser.add_argument('--case', action='append', choices=['persons', 'definition', 'overview'])

    def handle(self,*args,**options):
        from django.core.exceptions import ValidationError
        user=get_user_model().objects.get(username=options['username'],is_active=True)
        org=options['organization'];doc_id=options['document']
        with database_context(org,user.pk,'document.query'):
            membership(user,org)
            doc=Document.objects.select_related('current_version').get(pk=doc_id,organization_id=org)
            if not can(user,doc,'document.query') or doc.processing!='READY':
                raise CommandError('Document is not ready or permitted.')
            report={'model':settings.CHAT_MODEL,'structured_output':settings.CHAT_STRUCTURED_OUTPUT,
                'document_id':str(doc.pk),'version_id':str(doc.current_version_id),
                'cases':[],'human_review_required':True,'production_quality_verified':False}
        cases=[('persons','چه اشخاصی مشمول مالیات هستند؟',False),
               ('definition','مالیات مستقیم چیست؟',False),
               ('overview','نکات اصلی این سند چیست؟',True)]
        for name,question,overview in cases:
            if options['case'] and name not in options['case']:
                continue
            with database_context(org,user.pk,'document.query'):
                thread=Conversation.objects.create(organization_id=org,owner=user,title='آزمون کیفیت: '+question)
            row={'case':name,'question':question,'conversation_id':str(thread.pk)}
            try:
                result=ask(user,org,question,[doc_id],conversation_id=str(thread.pk),overview=overview)
                row.update(answer=result['answer'],citations=result['citations'],coverage=result.get('coverage'),
                           insufficient_evidence=result.get('insufficient_evidence'))
                with database_context(org,user.pk,'document.query'):
                    row['evidence']=list(Chunk.objects.filter(pk__in=result['citations'],version_id=report['version_id'])
                        .values('id','locator','text'))
            except (ChatError,ValidationError) as exc:
                row['error']=str(exc)
            finally:
                with database_context(org,user.pk,'document.query'):
                    Conversation.objects.filter(pk=thread.pk,owner=user).update(archived=True)
            report['cases'].append(row)
            path=Path(options['output']);path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
            self.stdout.write(json.dumps({'case':name,'delivered':'answer' in row}))
            time.sleep(15)
