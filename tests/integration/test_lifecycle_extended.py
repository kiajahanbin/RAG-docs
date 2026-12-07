from unittest.mock import patch
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from tests.integration.test_vertical_slice import VerticalSliceFixtures
from app.core.models import DeletionRecord, Job, Outbox
from app.documents.lifecycle import execute_purge, request_purge
from app.documents.services import storage_path, trash
from app.documents.versions import add_version, correct_extraction
from app.ingestion.services import process_job
from app.retrieval.services import search


class ExtendedLifecycleTests(VerticalSliceFixtures, TestCase):
    def test_purge_hold_then_idempotent_removal(self):
        document = self.create_document()
        path = storage_path(document.current_version.storage_key)
        trash(self.owner, self.org.id, document.id)
        document.retention_hold = True
        document.save(update_fields=['retention_hold'])
        with self.assertRaises(ValidationError):
            request_purge(self.owner, self.org.id, document.id)
        self.assertTrue(path.exists())
        document.retention_hold = False
        document.save(update_fields=['retention_hold'])
        request_purge(self.owner, self.org.id, document.id)
        execute_purge(document.id)
        execute_purge(document.id)
        document.refresh_from_db()
        self.assertEqual(document.lifecycle, 'PURGED')
        self.assertFalse(path.exists())
        self.assertTrue(DeletionRecord.objects.get(document_id=document.id).completed)

    def test_pending_version_does_not_replace_good_version_on_failure(self):
        import io
        from docx import Document
        from django.core.files.uploadedfile import SimpleUploadedFile
        document = self.create_document()
        process_job(Job.objects.get(version=document.current_version).id)
        document.refresh_from_db()
        previous = document.current_version_id
        stream = io.BytesIO()
        word = Document()
        word.add_paragraph('نسخه جدید قرارداد')
        word.save(stream)
        version = add_version(self.owner, self.org.id, document.id, SimpleUploadedFile('v2.docx', stream.getvalue()))
        document.refresh_from_db()
        self.assertEqual(document.current_version_id, previous)
        job = Job.objects.get(version=version)
        with patch('app.ingestion.services.extract', side_effect=RuntimeError('test parser error')):
            self.assertEqual(process_job(job.id), 'FAILED')
        document.refresh_from_db()
        self.assertEqual(document.processing, 'READY')
        self.assertEqual(document.current_version_id, previous)
        self.assertEqual(process_job(job.id), 'DONE')
        document.refresh_from_db()
        self.assertEqual(document.current_version_id, version.id)

    @override_settings(SEMANTIC_SEARCH_ENABLED=False,RERANK_ENABLED=False)
    def test_correction_preserves_revision_and_outbox(self):
        from app.core.models import ExtractionRevision
        document = self.create_document()
        job = Job.objects.get(version=document.current_version)
        self.assertTrue(Outbox.objects.filter(job=job).exists())
        process_job(job.id)
        document.current_version.extraction_stats={'numeric_accuracy_unverified':True}
        document.current_version.save(update_fields=['extraction_stats'])
        correct_extraction(self.owner, self.org.id, document.id, 'گزارش اصلاحی هزینه', 1)
        document.refresh_from_db()
        self.assertTrue(document.current_version.extraction_stats['numeric_accuracy_unverified'])
        self.assertEqual(document.current_version.extraction_stats['numeric_review_reason'],'previous_warning_preserved')
        self.assertEqual(ExtractionRevision.objects.count(), 1)
        self.assertTrue(search(self.owner, self.org.id, 'اصلاحی'))

    def test_text_corrections_preserve_deleted_and_cancelled_messages(self):
        from app.core.models import AIRequestAttempt, Conversation, Message
        from app.documents.versions import correct_chunk
        for mode in ['full','chunk']:
            with self.subTest(mode=mode):
                doc=self.create_document()
                process_job(Job.objects.get(version=doc.current_version).pk)
                doc.refresh_from_db()
                thread=Conversation.objects.create(organization=self.org,owner=self.owner)
                rows={}
                for status in ['DELETED','CANCELLED','DONE','PENDING']:
                    row=Message.objects.create(conversation=thread,status=status,question='' if status=='DELETED' else 'question',answer='old answer' if status=='DONE' else '')
                    row.dependencies.add(doc.current_version)
                    rows[status]=row
                pending=rows['PENDING']
                pending.queue_state='QUEUED';pending.queue_payload={'old_evidence':'private text'}
                pending.save(update_fields=['queue_state','queue_payload'])
                reserved=AIRequestAttempt.objects.create(message=pending,model='test',status='PENDING')
                sent=AIRequestAttempt.objects.create(message=pending,model='test',status='SENT')
                if mode=='full':
                    correct_extraction(self.owner,self.org.pk,doc.pk,'reviewed text',doc.revision)
                else:
                    correct_chunk(self.owner,self.org.pk,doc.pk,doc.current_version.chunks.first().pk,'reviewed text',doc.revision)
                for original,row in rows.items():
                    row.refresh_from_db()
                    self.assertEqual(row.status,original if original in ['DELETED','CANCELLED'] else 'STALE')
                    self.assertEqual(row.answer,'')
                self.assertEqual(rows['DELETED'].question,'')
                self.assertEqual(rows['PENDING'].queue_payload,{})
                self.assertEqual(rows['PENDING'].queue_state,'STOPPED')
                reserved.refresh_from_db();sent.refresh_from_db()
                self.assertEqual(reserved.status,'FAILED')
                self.assertEqual(reserved.error_code,'SOURCE_CHANGED')
                self.assertEqual(sent.status,'SENT')

    def test_reprocess_clears_queued_evidence_before_conversion(self):
        from app.core.models import Conversation, Message, AIRequestAttempt
        from app.documents.versions import reprocess_document
        from app.chat.queue import process_request
        from django.test import override_settings
        doc=self.create_document();process_job(Job.objects.get(version=doc.current_version).pk)
        doc.refresh_from_db()
        thread=Conversation.objects.create(organization=self.org,owner=self.owner)
        message=Message.objects.create(conversation=thread,status='PENDING',question='q',queue_state='QUEUED',queue_payload={'old_text':'private'})
        message.dependencies.add(doc.current_version)
        attempt=AIRequestAttempt.objects.create(message=message,model='test',status='PENDING')
        job=reprocess_document(self.owner,self.org.pk,doc.pk)
        message.refresh_from_db();attempt.refresh_from_db();doc.refresh_from_db()
        self.assertEqual(doc.processing,'QUARANTINED')
        self.assertEqual(job.status,'PENDING')
        self.assertEqual(message.status,'STALE')
        self.assertEqual(message.queue_payload,{})
        self.assertEqual(message.queue_state,'STOPPED')
        self.assertEqual(attempt.error_code,'SOURCE_CHANGED')
        with override_settings(CHAT_QUEUE_ENABLED=True),patch('openai.OpenAI') as provider:
            self.assertEqual(process_request(message.pk),'SKIPPED')
            provider.assert_not_called()
