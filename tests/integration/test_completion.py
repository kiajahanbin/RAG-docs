import json
from types import SimpleNamespace
from unittest.mock import patch,MagicMock
from datetime import timedelta
from django.test import TestCase,override_settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.urls import reverse
from app.core.models import Job,Outbox,Chunk,ProviderCapability,Message,Report
from app.ingestion.services import process_job
from app.ingestion.outbox import reconcile_pending_jobs
from app.documents.metadata import update_metadata
from app.chat.services import ask,ChatError,sources_accessible
from app.reports.services import create_report
from app.reports.tasks import generate_report
from tests.integration.test_vertical_slice import VerticalSliceFixtures


class ProductCompletionTests(VerticalSliceFixtures,TestCase):
    def ready(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).pk)
        doc.refresh_from_db()
        return doc

    def test_metadata_conflict_and_status_isolation(self):
        doc=self.create_document()
        update_metadata(self.owner,self.org.pk,doc.pk,{'revision':1,'title':'changed','labels':'a,b'})
        with self.assertRaises(ValidationError):
            update_metadata(self.owner,self.org.pk,doc.pk,{'revision':1,'title':'stale'})
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('document-status',args=[self.org.pk,doc.pk])).status_code,404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('document-status',args=[self.org.pk,doc.pk])).status_code,200)

    def test_lost_pending_message_requeued_but_running_not(self):
        doc=self.create_document()
        job=Job.objects.get(version=doc.current_version)
        old=timezone.now()-timedelta(minutes=10)
        Job.objects.filter(pk=job.pk).update(created_at=old)
        event,_=Outbox.objects.update_or_create(job=job,defaults={'delivered_at':old,'attempts':1})
        self.assertEqual(reconcile_pending_jobs(),1)
        event.refresh_from_db();self.assertIsNone(event.delivered_at)
        Job.objects.filter(pk=job.pk).update(status='RUNNING')
        event.delivered_at=old;event.save()
        self.assertEqual(reconcile_pending_jobs(),0)

    def test_async_report_does_not_export_until_worker_and_revokes(self):
        doc=self.ready()
        with patch('app.reports.services.export_bytes') as exporter:
            report=create_report(self.owner,self.org.pk,'report','csv',['title'],queued=True)
            exporter.assert_not_called()
        Report.objects.filter(pk=report.pk).update(status='QUEUED')
        generate_report(str(report.pk))
        report.refresh_from_db();self.assertEqual(report.status,'READY')
        report2=create_report(self.owner,self.org.pk,'report2','csv',['title'],queued=True)
        Report.objects.filter(pk=report2.pk).update(status='QUEUED')
        self.org.active=False;self.org.save()
        generate_report(str(report2.pk))
        report2.refresh_from_db();self.assertEqual(report2.status,'FAILED')

    @override_settings(AI_FEATURES_ENABLED=True,CHAT_MODEL='test-model',AVALAI_API_KEY='test')
    def test_followup_dependencies_quota_and_abstention(self):
        doc=self.ready()
        self.org.external_ai_classifications=[0];self.org.ai_monthly_limit=2;self.org.save()
        ProviderCapability.objects.create(model='test-model',role='chat')
        chunk=Chunk.objects.get(version=doc.current_version)
        client=MagicMock()
        response=SimpleNamespace(usage=None,_request_id='',choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=json.dumps({'answer':'answer','citations':[str(chunk.pk)]})))])
        client.chat.completions.create.return_value=response
        with patch('openai.OpenAI',return_value=client):
            result=ask(self.owner,self.org.pk,'summarize',[str(doc.pk)],summary=True)
            response.choices[0].message.content=json.dumps({'answer':'insufficient','citations':[],'insufficient_evidence':True})
            second=ask(self.owner,self.org.pk,'next',[str(doc.pk)],conversation_id=result['conversation_id'],summary=True)
            self.assertEqual(result['conversation_id'],second['conversation_id'])
            with self.assertRaises(ChatError):
                ask(self.owner,self.org.pk,'again',[str(doc.pk)],summary=True)
        message=Message.objects.get(pk=second['message_id'])
        self.assertEqual(message.dependencies.count(),1)
        doc.lifecycle='TRASHED';doc.save()
        self.assertFalse(sources_accessible(self.owner,message))

    def test_audio_is_private_and_refresh_invalidates(self):
        page=self.client.get(reverse('login'))
        url=reverse('captcha-audio',args=[page.context['challenge_id']])
        response=self.client.get(url)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response['Content-Type'],'audio/wav')
        self.assertTrue(response.content.startswith(b'RIFF'))
        from django.test import Client
        self.assertEqual(Client().get(url).status_code,404)
        self.client.post(reverse('captcha-refresh'))
        self.assertEqual(self.client.get(url).status_code,404)

    def test_document_api_pagination_and_bulk_atomicity(self):
        doc=self.create_document()
        self.client.force_login(self.owner)
        listing=self.client.get(reverse('v1-documents',args=[self.org.pk]))
        self.assertEqual(listing.json()['count'],1)
        self.assertEqual(self.client.get(reverse('api-schema')).json()['openapi'],'3.1.0')
        from uuid import uuid4
        response=self.client.post(reverse('v1-bulk-trash',args=[self.org.pk]),data=json.dumps({'document_ids':[str(doc.pk),str(uuid4())]}),content_type='application/json')
        self.assertEqual(response.status_code,404)
        doc.refresh_from_db();self.assertEqual(doc.lifecycle,'ACTIVE')
        response=self.client.patch(reverse('v1-document',args=[self.org.pk,doc.pk]),data=json.dumps({'revision':1,'title':'new title'}),content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json()['revision'],2)

    def test_support_cannot_cross_tenant_and_records_reply(self):
        from app.core.models import Ticket,Notification
        from app.core.support import update_ticket
        from django.http import Http404
        ticket=Ticket.objects.create(organization=self.org,owner=self.owner,subject='help',body='issue')
        with self.assertRaises(Http404):
            update_ticket(self.outsider,self.other.pk,ticket.pk,{'text':'unauthorized'})
        update_ticket(self.reader,self.org.pk,ticket.pk,{'text':'responded','status':'IN_PROGRESS','assignee':self.reader.pk})
        ticket.refresh_from_db()
        self.assertEqual(ticket.status,'IN_PROGRESS')
        self.assertEqual(ticket.replies.count(),1)
        self.assertTrue(Notification.objects.filter(user=self.owner).exists())
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse('support-desk',args=[self.org.pk])).status_code,200)
