from django.test import TestCase, SimpleTestCase
from django.core.exceptions import ValidationError
from django.urls import reverse
from app.core.models import Conversation, Job
from app.documents.services import change_grants_bulk
from app.authorization.services import can
from app.chat.services import ChatError
from app.ingestion.services import process_job
from app.retrieval.comparison import comparison_chunks, evidence_coverage
from tests.integration.test_vertical_slice import VerticalSliceFixtures


class WorkspaceTests(VerticalSliceFixtures, TestCase):
    def test_upload_retry_keeps_one_document_job_and_storage_charge(self):
        import uuid
        from django.core.files.uploadedfile import SimpleUploadedFile
        from app.documents.services import upload
        from app.core.models import Document
        token=str(uuid.uuid4())
        def send(user):
            return upload(user,self.org.pk,SimpleUploadedFile('sample.pdf',b'%PDF-test'),
                          'retry fixture',submission_token=token)
        first=send(self.owner)
        self.org.refresh_from_db();size=self.org.storage_used
        second=send(self.owner)
        self.org.refresh_from_db()
        self.assertEqual(first.pk,second.pk)
        self.assertEqual(self.org.storage_used,size)
        self.assertEqual(Job.objects.filter(version__document=first).count(),1)
        self.assertEqual(Document.objects.count(),1)
        self.assertNotEqual(send(self.reader).pk,first.pk)

    def test_ajax_upload_validation_preserves_form_and_token(self):
        import uuid
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.owner)
        response=self.client.post(reverse('upload',args=[self.org.pk]),
            {'file':SimpleUploadedFile('invalid.pdf',b'not a PDF'), 'title':'test','upload_token':str(uuid.uuid4())},
            HTTP_ACCEPT='application/json')
        self.assertEqual(response.status_code,400)
        self.assertIn('error',response.json())

    def test_status_guidance_and_draft_scope_respect_access(self):
        doc=self.ready()
        self.client.force_login(self.owner)
        status=self.client.get(reverse('document-status',args=[self.org.pk,doc.pk]))
        self.assertEqual(status.status_code,200)
        self.assertIn('سند آماده است',status.json()['guidance'])
        self.assertIn('no-store',status['Cache-Control'])
        chat=self.client.get(reverse('chat',args=[self.org.pk]))
        self.assertContains(chat,f'data-draft-key="{self.owner.pk}:{self.org.pk}:new"')
        self.assertContains(chat,'id="remember-draft"')
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('document-status',args=[self.org.pk,doc.pk])).status_code,404)

    def test_evidence_quality_navigation_and_download_permission(self):
        from app.core.models import Chunk, Grant
        doc=self.ready()
        doc.current_version.extraction_stats={'numeric_accuracy_unverified':True}
        doc.current_version.save(update_fields=['extraction_stats'])
        first=doc.current_version.chunks.order_by('ordinal').first()
        following=Chunk.objects.create(version=doc.current_version,ordinal=99,locator='page:next',text='next text',normalized='next text')
        self.client.force_login(self.owner)
        url=reverse('evidence',args=[self.org.pk,first.pk])
        response=self.client.get(url)
        self.assertContains(response,reverse('download',args=[self.org.pk,doc.pk]))
        self.assertContains(response,reverse('evidence',args=[self.org.pk,following.pk]))
        self.assertTrue(response.context['numeric_warning'])
        self.assertContains(response,'اصلاح متن استخراج‌شده')
        self.assertNotContains(response,'????')
        Grant.objects.create(document=doc,user=self.owner,action='document.correct_extraction',effect='deny')
        denied=self.client.get(url)
        self.assertNotContains(denied,'name="action" value="correct_chunk"')
        Grant.objects.create(document=doc,user=self.owner,action='document.download',effect='deny')
        response=self.client.get(url)
        self.assertEqual(response.status_code,200)
        self.assertNotContains(response,reverse('download',args=[self.org.pk,doc.pk]))

    def test_empty_page_does_not_discard_other_pages(self):
        from unittest.mock import patch
        doc = self.create_document()
        with patch('app.ingestion.services.extract', return_value=[('page:1',''),('page:2','valid evidence '*30)]):
            process_job(Job.objects.get(version=doc.current_version).pk)
        doc.refresh_from_db()
        self.assertEqual(doc.processing,'READY')
        self.assertEqual(doc.current_version.extraction_stats['empty_locations'],['page:1'])
        self.assertEqual(set(doc.current_version.chunks.values_list('locator',flat=True)),{'page:2'})

    def ready(self):
        doc = self.create_document()
        process_job(Job.objects.get(version=doc.current_version).id)
        doc.refresh_from_db()
        return doc

    def test_comparison_covers_both_documents_without_keyword_match(self):
        docs = [self.ready(), self.ready()]
        chunks = comparison_chunks(self.owner, self.org.id, 'unmatched comparison', [str(d.id) for d in docs])
        self.assertEqual({c.version.document_id for c in chunks}, {d.id for d in docs})
        self.assertTrue(all(row['all_indexed_text_included'] for row in evidence_coverage(chunks)))
        with self.assertRaises(ChatError):
            comparison_chunks(self.reader, self.org.id, 'compare', [str(d.id) for d in docs])

    def test_bulk_share_rolls_back_if_any_recipient_is_outside_organization(self):
        doc = self.ready()
        with self.assertRaises(ValidationError):
            change_grants_bulk(self.owner, self.org.id, doc.id, [self.reader.id, self.outsider.id], ['document.query'])
        self.assertFalse(can(self.reader, doc, 'document.query'))
        self.assertEqual(change_grants_bulk(self.owner, self.org.id, doc.id, [self.reader.id, self.reader.id], ['document.query']), 1)
        self.assertTrue(can(self.reader, doc, 'document.query'))

    def test_pending_request_can_only_be_cancelled_by_its_owner(self):
        from app.core.models import Message
        thread=Conversation.objects.create(organization=self.org,owner=self.owner,title='pending')
        message=Message.objects.create(conversation=thread,question='question',status='PENDING')
        url=reverse('chat',args=[self.org.pk])
        data={'chat_action':'cancel','message_id':str(message.pk)}
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(url,data).status_code,404)
        self.client.force_login(self.owner)
        response=self.client.get(url,{'conversation_id':str(thread.pk)})
        self.assertContains(response,'name="message_id"')
        self.assertEqual(self.client.post(url,data).status_code,302)
        message.refresh_from_db();self.assertEqual(message.status,'CANCELLED')
        response=self.client.get(url,{'conversation_id':str(thread.pk)})
        self.assertNotContains(response,'name="message_id"')

    def test_conversation_erasure_requires_owner_and_confirmation_and_keeps_usage(self):
        from app.core.models import Message, AIRequestAttempt
        thread=Conversation.objects.create(organization=self.org,owner=self.owner,title='private')
        message=Message.objects.create(conversation=thread,question='private question',answer='private answer',status='DONE')
        attempt=AIRequestAttempt.objects.create(message=message,model='test',status='SUCCEEDED',usage={'total_tokens':12})
        url=reverse('chat',args=[self.org.pk])
        data={'chat_action':'delete','conversation_id':str(thread.pk),'confirm_delete':'yes'}
        self.client.force_login(self.reader)
        self.assertEqual(self.client.post(url,data).status_code,404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(url,{**data,'confirm_delete':''}).status_code,400)
        message.refresh_from_db();self.assertEqual(message.question,'private question')
        self.assertEqual(self.client.post(url,data).status_code,302)
        message.refresh_from_db();thread.refresh_from_db();attempt.refresh_from_db()
        self.assertEqual((message.question,message.answer,message.citations),('','',[]))
        self.assertTrue(thread.archived)
        self.assertEqual(thread.title,'')
        self.assertEqual(attempt.usage,{'total_tokens':12})
        self.assertEqual(self.client.get(url,{'conversation_id':str(thread.pk)}).status_code,404)
        self.assertNotContains(self.client.get(url,{'show_archived':'1'}),str(thread.pk))

    def test_conversation_management_is_owner_scoped_and_archive_preserves_record(self):
        thread = Conversation.objects.create(organization=self.org, owner=self.owner, title='Private thread')
        url = reverse('chat', args=[self.org.id])
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(url, {'conversation_id': str(thread.id)}).status_code, 404)
        self.client.force_login(self.owner)
        response = self.client.post(url, {'conversation_id': str(thread.id), 'chat_action': 'archive'})
        self.assertEqual(response.status_code, 302)
        thread.refresh_from_db()
        self.assertTrue(thread.archived)
        self.assertEqual(self.client.get(url, {'conversation_id': str(thread.id)}).status_code, 404)


class ExtractionAndTagTests(SimpleTestCase):
    def test_corrupt_or_empty_text_requires_ocr(self):
        from app.ingestion.quality import needs_ocr, extraction_report
        self.assertTrue(needs_ocr(''))
        self.assertTrue(needs_ocr('\ufffd' * 100))
        self.assertFalse(needs_ocr('اطلاعات و امنیت داده ' * 20))
        report = extraction_report([('page:1', '', 'ocr'), ('page:2', 'متن معتبر ' * 40, 'text')])
        self.assertEqual(report['weak_locations'], ['page:1'])
        self.assertEqual(report['ocr_blocks'], 1)

    def test_tag_suggestions_are_bounded_unique_and_ignore_stopwords(self):
        from app.documents.tags import suggest_tags
        tags = suggest_tags('امنیت داده', 'امنیت داده و مدیریت اطلاعات ' * 30)
        self.assertTrue(tags)
        self.assertLessEqual(len(tags), 8)
        self.assertEqual(len(tags), len(set(tags)))
        self.assertNotIn('و', tags)
        self.assertEqual(suggest_tags('', ''), [])


class EvidenceOriginalTests(VerticalSliceFixtures, TestCase):
    def ready(self):
        doc=self.create_document()
        process_job(Job.objects.get(version=doc.current_version).id)
        doc.refresh_from_db()
        return doc

    def test_pdf_preview_requires_current_clean_source_and_download_permission(self):
        from io import BytesIO
        from unittest.mock import patch
        from app.core.models import Grant
        doc=self.ready()
        version=doc.current_version
        version.media_type='application/pdf'; version.scan_status='CLEAN'
        version.save(update_fields=['media_type','scan_status'])
        chunk=version.chunks.first()
        chunk.locator='page:2';chunk.save(update_fields=['locator'])
        self.client.force_login(self.owner)
        url=reverse('evidence-original',args=[self.org.pk,chunk.pk])
        page=self.client.get(reverse('evidence',args=[self.org.pk,chunk.pk]))
        self.assertContains(page,url+'#page=2')
        self.assertContains(page,'evidence-pdf-viewer')
        self.assertIn("frame-ancestors 'none'",page['Content-Security-Policy'])
        with patch('app.documents.storage.exists',return_value=True), patch('app.documents.storage.open_file',return_value=BytesIO(b'%PDF-1.4')):
            response=self.client.get(url)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response['Content-Type'],'application/pdf')
            self.assertIn('inline',response['Content-Disposition'])
            self.assertEqual(response['X-Frame-Options'],'DENY')
            self.assertIn("frame-ancestors 'none'",response['Content-Security-Policy'])
            self.assertIn('no-store',response['Cache-Control'])
        Grant.objects.create(document=doc,user=self.owner,action='document.download',effect='deny')
        self.assertEqual(self.client.get(url).status_code,404)
        denied=self.client.get(reverse('evidence',args=[self.org.pk,chunk.pk]))
        self.assertNotContains(denied,url)
        self.assertNotContains(denied,'evidence-pdf-viewer')

    def test_image_preview_enforces_type_scan_version_and_permissions(self):
        from io import BytesIO
        from unittest.mock import patch
        from app.core.models import Grant
        doc=self.ready();version=doc.current_version;chunk=version.chunks.first()
        self.client.force_login(self.owner)
        url=reverse('evidence-original',args=[self.org.pk,chunk.pk])
        page_url=reverse('evidence',args=[self.org.pk,chunk.pk])
        for media in ('image/png','image/jpeg'):
            version.media_type=media;version.scan_status='CLEAN';version.save()
            with patch('app.documents.storage.exists',return_value=True), patch('app.documents.storage.open_file',return_value=BytesIO(b'image')):
                response=self.client.get(url)
                self.assertEqual(response.status_code,200)
                self.assertEqual(response['Content-Type'],media)
                self.assertIn('no-store',response['Cache-Control'])
                self.assertEqual(response['X-Content-Type-Options'],'nosniff')
                self.assertEqual(b''.join(response.streaming_content),b'image')
            self.assertContains(self.client.get(page_url),'evidence-original-image')
            version.scan_status='PENDING';version.save()
            with patch('app.documents.storage.open_file') as opened:
                self.assertEqual(self.client.get(url).status_code,404)
                opened.assert_not_called()
            self.assertNotContains(self.client.get(page_url),'evidence-original-image')
        version.scan_status='CLEAN';version.save()
        Grant.objects.create(document=doc,user=self.owner,action='document.download',effect='deny')
        self.assertEqual(self.client.get(url).status_code,404)
        self.assertNotContains(self.client.get(page_url),'evidence-original-image')

    def test_non_pdf_cannot_be_served_inline(self):
        doc=self.ready();self.client.force_login(self.owner)
        url=reverse('evidence-original',args=[self.org.pk,doc.current_version.chunks.first().pk])
        self.assertEqual(self.client.get(url).status_code,404)

    def test_unclean_and_noncurrent_versions_are_rejected_before_storage(self):
        from unittest.mock import patch
        doc=self.ready();version=doc.current_version
        version.media_type='application/pdf';version.scan_status='PENDING'
        version.save(update_fields=['media_type','scan_status'])
        chunk=version.chunks.first()
        self.client.force_login(self.owner)
        url=reverse('evidence-original',args=[self.org.pk,chunk.pk])
        with patch('app.documents.storage.open_file') as opened:
            self.assertEqual(self.client.get(url).status_code,404)
            opened.assert_not_called()
            version.scan_status='CLEAN';version.save(update_fields=['scan_status'])
            doc.current_version=None;doc.save(update_fields=['current_version'])
            self.assertEqual(self.client.get(url).status_code,404)
            opened.assert_not_called()

    def test_cross_organization_original_is_not_visible(self):
        import uuid
        doc=self.ready();self.client.force_login(self.owner)
        url=reverse('evidence-original',args=[uuid.uuid4(),doc.current_version.chunks.first().pk])
        self.assertEqual(self.client.get(url).status_code,404)

