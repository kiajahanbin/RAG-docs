import io
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from django.test import TestCase, override_settings
from django.urls import reverse
from docx import Document as WordDocument

from app.authorization.policy import PERMISSIONS
from app.authorization.services import can, visible_documents
from app.chat.services import sources_accessible
from app.core.models import Conversation, Document, Job, Membership, Message, Organization, Role
from app.documents.services import change_grant, restore, storage_path, trash, upload
from app.ingestion.services import process_job
from app.retrieval.services import search


class VerticalSliceFixtures:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = override_settings(PRIVATE_ROOT=Path(self.temp.name), LOCAL_PROCESSING_ENABLED=True, PRODUCTION=False)
        self.config.enable()
        self.addCleanup(self.config.disable)
        self.owner = get_user_model().objects.create_user('owner', password='test-password-123!')
        self.reader = get_user_model().objects.create_user('reader', password='test-password-456!')
        self.outsider = get_user_model().objects.create_user('outsider', password='test-password-789!')
        from app.accounts.security import begin_enrollment
        from app.core.models import MFADevice
        for user in (self.owner, self.reader, self.outsider):
            begin_enrollment(user)
            MFADevice.objects.filter(user=user).update(confirmed=True)
        self.org = Organization.objects.create(name='سازمان الف')
        self.other = Organization.objects.create(name='سازمان ب')
        self.role = Role.objects.create(organization=self.org, name='contributor', capabilities=sorted(PERMISSIONS))
        for user in (self.owner, self.reader):
            Membership.objects.create(organization=self.org, user=user, role=self.role)
        other_role = Role.objects.create(organization=self.other, name='contributor', capabilities=sorted(PERMISSIONS))
        Membership.objects.create(organization=self.other, user=self.outsider, role=other_role)

    def create_document(self):
        stream = io.BytesIO()
        word = WordDocument()
        word.add_paragraph('بودجه پروژه برابر با ۱۲۳ واحد است.')
        word.save(stream)
        return upload(self.owner, self.org.id, SimpleUploadedFile('budget.docx', stream.getvalue()), 'بودجه محرمانه', 'پروژه')

@override_settings(SEMANTIC_SEARCH_ENABLED=False,RERANK_ENABLED=False,CHAT_QUEUE_ENABLED=False)
class VerticalSliceTests(VerticalSliceFixtures, TestCase):
    @override_settings(AI_FEATURES_ENABLED=True)
    def test_chat_has_one_direct_question_form_and_selects_only_document(self):
        from unittest.mock import patch
        doc = self.create_document()
        process_job(Job.objects.get(version=doc.current_version).id)
        self.client.force_login(self.owner)
        url = reverse('chat', args=[self.org.id])
        response = self.client.get(url)
        self.assertEqual(response.context['selected_ids'], [str(doc.id)])
        self.assertContains(response, 'id="ask-form"', count=1)
        # Main conversation and floating assistant each have one question field.
        self.assertContains(response, 'id="assistant-ask"', count=1)
        self.assertContains(response, 'name="question"', count=2)
        self.assertNotContains(response, 'name="q"')
        self.assertNotContains(response, 'name="scope" value="all"')
        self.assertTrue(response.context['ai_policy_blocked'])
        with patch('app.core.views.ask', return_value={'answer': 'test answer', 'citations': []}) as ask:
            response = self.client.post(url, {'question': 'newly typed question', 'scope': 'selected', 'document_ids': [str(doc.id)]})
            self.assertEqual(ask.call_args.args[2:], ('newly typed question', [str(doc.id)]))
            self.assertContains(response, 'test answer')

    def test_chat_selection_limits_results_and_preserves_generation_scope(self):
        from unittest.mock import patch
        first, second = self.create_document(), self.create_document()
        for doc in (first, second):
            process_job(Job.objects.get(version=doc.current_version).id)
        self.client.force_login(self.owner)
        url = reverse('chat', args=[self.org.id])
        response = self.client.get(url, {'q': 'بودجه', 'scope': 'selected', 'document_ids': [str(first.id)]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual({c.version.document_id for c in response.context['results']}, {first.id})
        self.assertEqual(response.context['selected_ids'], [str(first.id)])
        with patch('app.core.views.ask', return_value={'answer': 'test', 'citations': []}) as ask:
            self.client.post(url, {'question': 'بودجه', 'scope': 'selected', 'document_ids': [str(first.id), str(second.id)]})
            self.assertEqual(ask.call_args.args[3], [str(first.id), str(second.id)])

    def test_chat_empty_or_unauthorized_selection_never_broadens_scope(self):
        from unittest.mock import patch
        doc = self.create_document()
        process_job(Job.objects.get(version=doc.current_version).id)
        self.client.force_login(self.reader)
        url = reverse('chat', args=[self.org.id])
        for identifiers in ([], [str(doc.id)], ['invalid-id']):
            with patch('app.core.views.ask') as ask:
                response = self.client.post(url, {'question': 'بودجه', 'scope': 'selected', 'document_ids': identifiers})
                self.assertEqual(response.context['results'], [])
                self.assertTrue(response.context['error'])
                ask.assert_not_called()
                self.assertNotContains(response, doc.title)

    def test_rendered_revoke_form_submits_permission_codes(self):
        from html.parser import HTMLParser
        doc = self.create_document()
        change_grant(self.owner, self.org.id, doc.id, self.reader.id, ['document.read'])
        self.client.force_login(self.owner)
        response = self.client.get(reverse('document', args=[self.org.id, doc.id]))
        class Inputs(HTMLParser):
            values = {}
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'input' and attrs.get('type') == 'hidden' and attrs.get('name') in {'actions', 'effect', 'user_id', 'revoke'}:
                    self.values[attrs['name']] = attrs.get('value')
        parser = Inputs()
        parser.feed(response.content.decode())
        self.assertEqual(parser.values['actions'], 'document.read')
        self.assertEqual(parser.values['effect'], 'allow')
        self.client.post(reverse('share', args=[self.org.id, doc.id]), parser.values)
        self.assertFalse(can(self.reader, doc, 'document.read'))

    def test_isolated_ocr_preserves_source_kind(self):
        from unittest.mock import patch
        doc = self.create_document()
        with override_settings(LOCAL_PROCESSING_ENABLED=False, ANTIVIRUS_HOST='test', CONVERTER_SPOOL_ROOT='test'):
            with patch('app.ingestion.isolation.scan_file'), patch('app.ingestion.isolation.isolated_extract', return_value=[['page 1', 'Synthetic OCR evidence', 'ocr']]):
                self.assertEqual(process_job(Job.objects.get(version=doc.current_version).id), 'DONE')
        self.assertEqual(doc.current_version.chunks.get().source_kind, 'ocr')

    def test_upload_process_query_limited_evidence_revoke(self):
        doc = self.create_document()
        self.assertEqual(process_job(Job.objects.get(version=doc.current_version).id), 'DONE')
        doc.refresh_from_db()
        self.assertEqual(doc.processing, 'READY')
        self.assertEqual(search(self.reader, self.org.id, 'بودجه'), [])
        change_grant(self.owner, self.org.id, doc.id, self.reader.id, ['document.query'])
        results = search(self.reader, self.org.id, 'بودجه')
        self.assertTrue(results)
        self.assertFalse(can(self.reader, doc, 'document.read'))
        self.assertFalse(can(self.reader, doc, 'document.download'))
        self.client.force_login(self.reader)
        self.assertEqual(self.client.get(reverse('evidence', args=[self.org.id, results[0].id])).status_code, 200)
        self.assertEqual(self.client.get(reverse('download', args=[self.org.id, doc.id])).status_code, 404)
        conversation = Conversation.objects.create(organization=self.org, owner=self.reader)
        message = Message.objects.create(conversation=conversation, question='بودجه؟', answer='پاسخ آزمایشی', status='DONE')
        message.dependencies.add(doc.current_version)
        self.assertTrue(sources_accessible(self.reader, message))
        change_grant(self.owner, self.org.id, doc.id, self.reader.id, ['document.query'], revoke=True)
        self.assertFalse(sources_accessible(self.reader, message))
        self.assertEqual(self.client.get(reverse('evidence', args=[self.org.id, results[0].id])).status_code, 404)

    def test_cross_tenant_uuid_and_labels_do_not_leak(self):
        doc = self.create_document()
        self.client.force_login(self.outsider)
        self.assertEqual(self.client.get(reverse('document', args=[self.other.id, doc.id])).status_code, 404)
        self.assertEqual(self.client.get(reverse('library', args=[self.org.id])).status_code, 404)
        self.assertNotContains(self.client.get(reverse('graph', args=[self.other.id])), 'بودجه محرمانه')
        self.assertEqual(visible_documents(self.outsider, self.other.id), [])

    def test_trash_preserves_original_restore_removes_grants_and_old_jobs(self):
        doc = self.create_document()
        old_job = Job.objects.get(version=doc.current_version)
        change_grant(self.owner, self.org.id, doc.id, self.reader.id, ['document.query'])
        trash(self.owner, self.org.id, doc.id)
        self.assertTrue(storage_path(doc.current_version.storage_key).exists())
        self.assertEqual(search(self.owner, self.org.id, 'بودجه'), [])
        restore(self.owner, self.org.id, doc.id)
        doc.refresh_from_db()
        self.assertEqual(doc.lifecycle, 'ACTIVE')
        self.assertEqual(doc.grants.count(), 0)
        self.assertEqual(process_job(old_job.id), 'CANCELLED')

    def test_deny_overrides_owner_and_member_suspension(self):
        doc = self.create_document()
        change_grant(self.owner, self.org.id, doc.id, self.owner.id, ['document.read'], effect='deny')
        self.assertFalse(can(self.owner, doc, 'document.read'))
        Membership.objects.filter(organization=self.org, user=self.owner).update(active=False)
        self.assertFalse(can(self.owner, doc, 'document.query'))

    def test_csrf_and_post_only_logout(self):
        from django.test import Client
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.get(reverse('logout')).status_code, 405)
        self.assertEqual(client.post(reverse('upload', args=[self.org.id])).status_code, 403)

    def test_private_library_and_pages_render(self):
        self.client.force_login(self.owner)
        for route in ('library', 'chat', 'graph', 'trash-list', 'audit'):
            self.assertEqual(self.client.get(reverse(route, args=[self.org.id])).status_code, 200)

    def test_signature_and_quota_reject_without_creating_document(self):
        from django.core.exceptions import ValidationError
        with self.assertRaises(ValidationError):
            upload(self.owner, self.org.id, SimpleUploadedFile('fake.pdf', b'<script>unsafe</script>'), 'جعلی')
        Organization.objects.filter(pk=self.org.pk).update(storage_limit=1)
        with self.assertRaises(ValidationError):
            self.create_document()
        self.assertEqual(Document.objects.count(), 0)
        self.assertEqual(list(Path(self.temp.name).rglob('*.docx')), [])

    def test_expired_grant_has_no_effect(self):
        from datetime import timedelta
        from django.utils import timezone
        from app.core.models import Grant
        doc = self.create_document()
        change_grant(self.owner, self.org.id, doc.id, self.reader.id, ['document.query'])
        Grant.objects.filter(document=doc, user=self.reader).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertFalse(can(self.reader, doc, 'document.query'))

    def test_logout_all_revokes_other_device(self):
        from django.test import Client
        other = Client()
        other.force_login(self.owner)
        self.client.force_login(self.owner)
        self.client.post(reverse('logout-all'))
        self.assertEqual(other.get(reverse('home')).status_code, 302)

    def test_multi_tenant_tabs_use_url_context(self):
        other_role = Role.objects.get(organization=self.other)
        Membership.objects.create(organization=self.other, user=self.owner, role=other_role)
        doc = self.create_document()
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(reverse('library', args=[self.org.id])), doc.title)
        self.assertNotContains(self.client.get(reverse('library', args=[self.other.id])), doc.title)
        self.assertContains(self.client.get(reverse('library', args=[self.org.id])), doc.title)

    def test_provider_is_never_called_without_external_policy(self):
        from unittest.mock import patch
        from app.chat.services import ChatError, ask
        from app.core.models import ProviderCapability
        doc = self.create_document()
        process_job(Job.objects.get(version=doc.current_version).id)
        ProviderCapability.objects.create(model='synthetic-test-model', role='chat')
        with override_settings(AI_FEATURES_ENABLED=True, CHAT_MODEL='synthetic-test-model'):
            with patch('openai.OpenAI') as client:
                with self.assertRaises(ChatError):
                    ask(self.owner, self.org.id, 'بودجه')
                client.assert_not_called()

    def test_worker_suspended_during_extraction_cannot_publish(self):
        from unittest.mock import patch
        doc = self.create_document()
        def suspend(_path):
            Membership.objects.filter(organization=self.org, user=self.owner).update(active=False)
            return [('بند ۱', 'بودجه آزمایشی')]
        with patch('app.ingestion.services.extract', side_effect=suspend):
            self.assertEqual(process_job(Job.objects.get(version=doc.current_version).id), 'FAILED')
        doc.refresh_from_db()
        self.assertEqual(doc.processing, 'FAILED')
        self.assertFalse(doc.current_version.chunks.exists())

    def test_account_suspension_rechecks_database_not_cached_request_user(self):
        doc = self.create_document()
        self.assertTrue(can(self.owner, doc, 'document.query'))
        get_user_model().objects.filter(pk=self.owner.pk).update(is_active=False)
        # The request's user object still says active; the DB is authoritative.
        self.assertTrue(self.owner.is_active)
        self.assertFalse(can(self.owner, doc, 'document.query'))

    def test_isolated_reading_quality_is_persisted(self):
        from unittest.mock import patch
        doc=self.create_document()
        blocks=[['page 1','Preserved original text 12','original',{'ocr_fallback':True,'numeric_disagreement':True}]]
        with override_settings(LOCAL_PROCESSING_ENABLED=False,ANTIVIRUS_HOST='test',CONVERTER_SPOOL_ROOT='test'):
            with patch('app.ingestion.isolation.scan_file'),patch('app.ingestion.isolation.isolated_extract',return_value=blocks):
                self.assertEqual(process_job(Job.objects.get(version=doc.current_version).id),'DONE')
        doc.refresh_from_db()
        self.assertEqual(doc.current_version.chunks.get().source_kind,'original')
        self.assertEqual(doc.current_version.extraction_stats['ocr_fallback_locations'],['page 1'])
        self.assertTrue(doc.current_version.extraction_stats['numeric_accuracy_unverified'])
