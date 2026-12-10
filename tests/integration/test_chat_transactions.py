"""Real transaction boundaries: these must not inherit Django TestCase.atomic."""
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from django.db import connection, connections, transaction
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from app.chat.services import ask, ChatError
from app.core.models import Chunk, Job, Grant, Organization, Message, AIRequestAttempt, ProviderCapability
from app.ingestion.services import process_job
from tests.integration.test_vertical_slice import VerticalSliceFixtures


@override_settings(AI_FEATURES_ENABLED=True,CHAT_MODEL='test-model',AVALAI_API_KEY='test',
    CHAT_QUEUE_ENABLED=False, SEMANTIC_SEARCH_ENABLED=False, RERANK_ENABLED=False,
    AI_BUDGET_ENFORCEMENT=False, AI_CLAIM_CONTRACT_ENABLED=False)
class ChatTransactionTests(VerticalSliceFixtures, TransactionTestCase):
    def managed_connections(self):
        from app.providers.models import AIConnection,AIConnectionState
        from app.providers.security import encrypt_key
        for priority in [1,2]:
            row=AIConnection.objects.create(name=str(priority),operation='chat',logical_model='test-model',
                remote_model='destination',base_url='https://example.com/v1',encrypted_key=encrypt_key('test'),priority=priority)
            AIConnectionState.objects.create(connection=row,revision=row.revision,verified=True)

    def test_managed_chat_failover_with_real_authorization(self):
        import httpx
        from openai import APIConnectionError
        self.managed_connections()
        calls=[]
        def provider(row,request):
            self.assertFalse(connection.in_atomic_block)
            calls.append(row.priority)
            if len(calls)==1:raise APIConnectionError(request=httpx.Request('POST','https://example.com'))
            return self.provider()
        with patch('app.providers.routing.raw_call',side_effect=provider):
            ask(self.owner,self.org.pk,'summarize',document_ids=[str(self.doc.pk)],summary=True)
        self.assertEqual(calls,[1,2])
        self.assertEqual(Message.objects.get().status,'DONE')

    def test_managed_chat_revocation_stops_failover(self):
        import httpx
        from openai import APIConnectionError
        self.managed_connections()
        def provider(row,request):
            Grant.objects.create(document=self.doc,user=self.owner,action='document.query',effect='deny')
            raise APIConnectionError(request=httpx.Request('POST','https://example.com'))
        with patch('app.providers.routing.raw_call',side_effect=provider) as call:
            with self.assertRaises(ChatError):
                ask(self.owner,self.org.pk,'summarize',document_ids=[str(self.doc.pk)],summary=True)
            self.assertEqual(call.call_count,1)
        self.assertEqual(Message.objects.get().status,'FAILED')

    @override_settings(AI_BUDGET_ENFORCEMENT=True,AI_TARIFFS={
        'chat:test-model':{'currency':'USD','reservation_minor':80,
                           'input_per_million':'2','output_per_million':'4'}})
    def test_metering_runtime_and_worker_short_contexts(self):
        from app.billing.metering import metered_call
        from app.core.models import Budget, LedgerEntry
        from app.tenancy.context import database_context
        budget=Budget.objects.create(organization=self.org,limit_minor=200,currency='USD')
        Budget.objects.create(organization=self.other,limit_minor=200,currency='USD')
        def provider():
            self.assertFalse(connection.in_atomic_block)
            with database_context(self.org.pk,self.owner.pk,'document.query'):
                if role == 'danasand_runtime':
                    self.assertFalse(Budget.objects.filter(organization=self.other).exists())
            return SimpleNamespace(usage={'prompt_tokens':10000,'completion_tokens':10000})
        for role in ('danasand_runtime','danasand_worker'):
            with connection.cursor() as cursor:cursor.execute('SET ROLE '+role)
            try:
                metered_call(self.owner,self.org.pk,'chat','test-model',provider)
            finally:
                with connection.cursor() as cursor:cursor.execute('RESET ROLE')
        budget.refresh_from_db()
        self.assertEqual((budget.spent_minor,budget.reserved_minor),(12,0))
        self.assertEqual(LedgerEntry.objects.count(),2)
        other=Budget.objects.get(organization=self.other)
        self.assertEqual((other.spent_minor,other.reserved_minor),(0,0))

    def setUp(self):
        super().setUp()
        if connection.vendor!='postgresql':
            self.skipTest('Requires PostgreSQL and real transaction boundaries')
        import sys
        from pathlib import Path
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'scripts'))
        from database_grants import TENANT_TABLES,RUNTIME_READ,RUNTIME_AUTH_WRITE
        with connection.cursor() as cursor:
            for table in RUNTIME_READ+['core_'+name for name in TENANT_TABLES]+['core_auditevent']:
                cursor.execute('GRANT SELECT ON '+table+' TO danasand_runtime')
            for table,permissions in RUNTIME_AUTH_WRITE.items():
                cursor.execute('GRANT '+permissions+' ON '+table+' TO danasand_runtime')
            for table in TENANT_TABLES:
                cursor.execute('GRANT INSERT,UPDATE,DELETE ON core_'+table+' TO danasand_runtime')
                cursor.execute('GRANT SELECT ON core_'+table+' TO danasand_worker')
            cursor.execute('GRANT INSERT ON core_auditevent TO danasand_runtime')
            cursor.execute('GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO danasand_runtime')
        self.org.external_ai_classifications=[0];self.org.save()
        self.doc=self.create_document()
        process_job(Job.objects.get(version=self.doc.current_version).pk)
        self.doc.refresh_from_db()
        self.chunk=Chunk.objects.get(version=self.doc.current_version)
        ProviderCapability.objects.create(model='test-model',role='chat')

    def test_provider_receives_exact_file_identity_not_legal_edition(self):
        client=MagicMock()
        def respond(**kwargs):
            evidence=json.loads(kwargs['messages'][-1]['content'])['evidence']
            self.assertTrue(evidence)
            for item in evidence:
                self.assertEqual(item['file_version_id'],str(self.doc.current_version_id))
                self.assertEqual(item['file_sha256'],self.doc.current_version.sha256)
                self.assertEqual(item['file_version_number'],self.doc.current_version.number)
                self.assertFalse(item['legal_edition_verified'])
            return self.provider()
        client.chat.completions.create.side_effect=respond
        with patch('openai.OpenAI',return_value=client):
            ask(self.owner,self.org.pk,'summarize',document_ids=[str(self.doc.pk)],summary=True)
        self.assertTrue(client.chat.completions.create.called)

    @override_settings(AI_CLAIM_CONTRACT_ENABLED=True, CHAT_STRUCTURED_OUTPUT=True)
    def test_claim_contract_renders_verified_fields_in_real_answer_path(self):
        client = MagicMock()
        def respond(**kwargs):
            schema = kwargs['response_format']['json_schema']['schema']
            self.assertIn('claims', schema['required'])
            evidence = json.loads(kwargs['messages'][-1]['content'])['evidence'][0]
            alias = schema['properties']['claims']['items']['properties']['evidence_id']['enum'][0]
            content = {'answer': 'This unvalidated summary must not be displayed',
                'citations': [alias], 'insufficient_evidence': False,
                'claims': [{'statement':'تعریف مستند', 'scope':'شرایط منبع',
                    'exceptions':'در این شاهد ذکر نشده', 'basis':'inference',
                    'evidence_id':alias, 'quote':self.chunk.text}]}
            return SimpleNamespace(usage=None, choices=[SimpleNamespace(finish_reason='stop',
                message=SimpleNamespace(content=json.dumps(content)))])
        client.chat.completions.create.side_effect = respond
        with patch('app.chat.services.search', return_value=[self.chunk]), patch('openai.OpenAI', return_value=client):
            result = ask(self.owner, self.org.pk, 'تعریف چیست؟', [str(self.doc.pk)])
        self.assertIn('برداشت از متن', result['answer'])
        self.assertIn('شرایط منبع', result['answer'])
        self.assertNotIn('unvalidated', result['answer'])
        self.assertEqual(Message.objects.get().answer, result['answer'])

    @override_settings(AI_CLAIM_CONTRACT_ENABLED=True, CHAT_STRUCTURED_OUTPUT=True)
    def test_partial_answer_limitation_is_saved_with_verified_claims(self):
        client=MagicMock()
        limitation='در شواهد موجود مبلغ مشخص نشده است.'
        def respond(**kwargs):
            alias=json.loads(kwargs['messages'][-1]['content'])['evidence'][0]['id']
            content={'answer':limitation,'citations':[alias],'insufficient_evidence':True,
                'claims':[{'statement':'فقط شرایط قابل استناد است','scope':'سند حاضر',
                    'exceptions':'ذکر نشده','basis':'explicit','evidence_id':alias,'quote':self.chunk.text}]}
            return SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason='stop',
                message=SimpleNamespace(content=json.dumps(content)))])
        client.chat.completions.create.side_effect=respond
        with patch('app.chat.services.search',return_value=[self.chunk]),patch('openai.OpenAI',return_value=client):
            result=ask(self.owner,self.org.pk,'مبلغ و شرایط چیست؟',[str(self.doc.pk)])
        self.assertTrue(result['insufficient_evidence'])
        self.assertTrue(result['answer'].startswith(limitation))
        self.assertEqual(Message.objects.get().answer,result['answer'])
        self.assertEqual(Message.objects.get().status,'DONE')

    def empty_provider(self, mutation=None):
        result=self.provider(mutation)
        result.choices[0].finish_reason='error'
        result.choices[0].message.content=''
        return result

    @override_settings(AI_BUDGET_ENFORCEMENT=True,AI_TARIFFS={
        'chat:test-model':{'currency':'USD','reservation_minor':80,
                           'input_per_million':'2','output_per_million':'4'}})
    def test_empty_response_recovers_once_with_separate_metering(self):
        from app.billing.metering import metered_call
        from app.core.models import Budget,LedgerEntry
        budget=Budget.objects.create(organization=self.org,limit_minor=200,currency='USD')
        client=MagicMock()
        responses=iter([lambda:self.empty_provider(),lambda:self.provider()])
        def respond(**kwargs):
            result=next(responses)()
            output=10000 if result.choices[0].message.content else 0
            result.usage=SimpleNamespace(model_dump=lambda:{'prompt_tokens':10000,'completion_tokens':output})
            return result
        client.chat.completions.create.side_effect=respond
        with patch('openai.OpenAI',return_value=client), patch('app.billing.metering.metered_call',wraps=metered_call) as meter:
            result=ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        self.assertEqual(result['answer'],'verified answer')
        self.assertEqual(meter.call_count,2)
        budget.refresh_from_db()
        self.assertEqual((budget.spent_minor,budget.reserved_minor),(8,0))
        self.assertEqual(LedgerEntry.objects.count(),2)
        attempt=AIRequestAttempt.objects.get()
        self.assertEqual(attempt.diagnostics['empty_response_recovery']['state'],'received')
        self.assertFalse(attempt.diagnostics['empty_response_recovery']['second_response_empty'])

    def test_filtered_response_is_not_retried_and_has_specific_diagnostic(self):
        client=MagicMock()
        def respond(**kwargs):
            result=self.empty_provider()
            result.choices[0].finish_reason='content_filter'
            return result
        client.chat.completions.create.side_effect=respond
        with patch('openai.OpenAI',return_value=client):
            with self.assertRaisesRegex(ChatError,'ارائه‌دهنده تولید این پاسخ را متوقف کرد'):
                ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        self.assertEqual(client.chat.completions.create.call_count,1)
        self.assertEqual(AIRequestAttempt.objects.get().error_code,'OUTPUT_REFUSED')

    def test_empty_response_recovery_is_bounded(self):
        client=MagicMock()
        client.chat.completions.create.side_effect=lambda **kw:self.empty_provider()
        with patch('openai.OpenAI',return_value=client):
            with self.assertRaises(ChatError):
                ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        self.assertEqual(client.chat.completions.create.call_count,2)
        self.assertEqual(Message.objects.get().status,'INVALID_RESPONSE')

    def test_source_revocation_prevents_empty_response_recovery(self):
        client=MagicMock()
        client.chat.completions.create.side_effect=lambda **kw:self.empty_provider('deny')
        with patch('openai.OpenAI',return_value=client):
            with self.assertRaises(ChatError):
                ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        self.assertEqual(client.chat.completions.create.call_count,1)
        self.assertEqual(AIRequestAttempt.objects.get().diagnostics['empty_response_recovery']['state'],'failed')

    def test_budget_rechecked_before_empty_response_recovery(self):
        from app.billing.metering import metered_call,BudgetError
        client=MagicMock()
        client.chat.completions.create.side_effect=lambda **kw:self.empty_provider()
        calls=[]
        def metering(*args,**kwargs):
            calls.append(1)
            if len(calls)==2:raise BudgetError('budget exhausted')
            return metered_call(*args,**kwargs)
        with patch('openai.OpenAI',return_value=client), patch('app.billing.metering.metered_call',side_effect=metering):
            with self.assertRaises(ChatError):
                ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        self.assertEqual(client.chat.completions.create.call_count,1)
        self.assertEqual(AIRequestAttempt.objects.get().error_code,'BUDGET_BLOCKED')

    def provider(self,mutation=None,invalid=False):
        self.assertFalse(connection.in_atomic_block)
        def independent_connection():
            try:
                with transaction.atomic():
                    # A NOWAIT failure would prove the first connection still holds the org lock.
                    Organization.objects.select_for_update(nowait=True).get(pk=self.org.pk)
                    self.assertTrue(AIRequestAttempt.objects.filter(status='SENT').exists())
                    if mutation=='deny':
                        Grant.objects.create(document_id=self.doc.pk,user_id=self.owner.pk,action='document.query',effect='deny')
                    elif mutation=='cancel':
                        from app.chat.history import cancel_request
                        cancel_request(self.owner,self.org.pk,Message.objects.get().pk)
                    elif mutation=='delete':
                        from app.chat.history import delete_conversation
                        delete_conversation(self.owner,self.org.pk,Message.objects.get().conversation_id)
                    elif mutation=='text':
                        Chunk.objects.filter(pk=self.chunk.pk).update(text='changed during provider call')
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(independent_connection).result(timeout=10)
        content='invalid JSON' if invalid else json.dumps({'answer':'verified answer','citations':[str(self.chunk.pk)]})
        return SimpleNamespace(usage=None,_request_id='test-request',choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=content))])

    def run_request(self,mutation=None,invalid=False,http=False):
        client=MagicMock()
        client.chat.completions.create.side_effect=lambda **kwargs:self.provider(mutation,invalid)
        if http:
            self.client.force_login(self.owner)
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with patch('openai.OpenAI',return_value=client):
                if http:
                    return self.client.post(reverse('chat',args=[self.org.pk]),{'question':'summarize','scope':'selected',
                        'document_ids':[str(self.doc.pk)],'analysis_mode':'summary'})
                return ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')

    def test_http_provider_runs_outside_transaction_and_reservation_is_committed(self):
        response=self.run_request(http=True)
        self.assertEqual(response.status_code,200)
        self.assertContains(response,'verified answer')
        self.assertEqual(Message.objects.get().status,'DONE')

    def test_concurrent_revocation_blocks_answer_and_keeps_attempt(self):
        with self.assertRaises(ChatError): self.run_request(mutation='deny')
        message=Message.objects.get()
        self.assertEqual(message.status,'REVOKED')
        self.assertEqual(message.answer,'')
        self.assertEqual(AIRequestAttempt.objects.get().status,'SUCCEEDED')
        self.assertEqual(AIRequestAttempt.objects.get().error_code,'')

    def test_changed_text_cannot_reuse_old_citation(self):
        with self.assertRaises(ChatError): self.run_request(mutation='text')
        self.assertEqual(Message.objects.get().status,'REVOKED')

    def test_invalid_response_is_durably_recorded(self):
        with self.assertRaises(ChatError): self.run_request(invalid=True)
        self.assertEqual(Message.objects.get().status,'INVALID_RESPONSE')
        self.assertEqual(AIRequestAttempt.objects.get().status,'SUCCEEDED')
        self.assertEqual(AIRequestAttempt.objects.get().error_code,'OUTPUT_NOT_JSON')

    def test_runtime_trash_transition_and_query_invisibility(self):
        from app.documents.services import trash
        from app.tenancy.context import database_context
        from app.core.models import Document
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with database_context(self.org.pk,self.owner.pk,'document.delete'):
                trash(self.owner,self.org.pk,self.doc.pk)
            with database_context(self.org.pk,self.owner.pk,'document.query'):
                self.assertFalse(Document.objects.filter(pk=self.doc.pk).exists())
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')
        self.doc.refresh_from_db()
        self.assertEqual(self.doc.lifecycle,'TRASHED')

    @override_settings(SEMANTIC_SEARCH_ENABLED=True,EMBEDDING_MODEL='test-embed',RERANK_ENABLED=False,AI_BUDGET_ENFORCEMENT=False)
    def test_transient_embedding_fallback_rechecks_permissions_and_does_not_retry(self):
        import hashlib
        from app.core.models import ChunkEmbedding
        from app.retrieval.transactions import retrieval_transaction
        from app.retrieval.semantic import EmbeddingUnavailable
        from app.retrieval.services import search
        ChunkEmbedding.objects.create(chunk=self.chunk,model='test-embed',vector=[1.0,0.0],
            content_hash=hashlib.sha256(self.chunk.text.encode()).hexdigest())
        def unavailable(*args, **kwargs):
            self.assertFalse(connection.in_atomic_block)
            raise EmbeddingUnavailable('temporary')
        with patch('app.retrieval.semantic.vectors',side_effect=unavailable) as provider:
            result=retrieval_transaction(self.owner,self.org.pk,
                lambda: {'hits':search(self.owner,self.org.pk,self.chunk.text)})
        self.assertTrue(result['hits'])
        self.assertEqual(result['retrieval_degraded'],'embedding_unavailable')
        provider.assert_called_once()
        def revoke(*args, **kwargs):
            Grant.objects.create(document=self.doc,user=self.owner,action='document.query',effect='deny')
            raise EmbeddingUnavailable('temporary')
        with patch('app.retrieval.semantic.vectors',side_effect=revoke):
            result=retrieval_transaction(self.owner,self.org.pk,
                lambda:search(self.owner,self.org.pk,self.chunk.text))
        self.assertEqual(result,[])

    @override_settings(AI_BUDGET_ENFORCEMENT=True)
    def test_embedding_fallback_cannot_bypass_unknown_cost_hold(self):
        from app.retrieval.transactions import retrieval_transaction,query_vector
        from app.retrieval.semantic import EmbeddingUnavailable
        with patch('app.retrieval.semantic.vectors',side_effect=EmbeddingUnavailable('temporary')) as provider:
            with self.assertRaises(EmbeddingUnavailable):
                retrieval_transaction(self.owner,self.org.pk,lambda:query_vector('test'))
        provider.assert_called_once()

    def test_embedding_network_has_no_transaction(self):
        from app.retrieval.semantic import index_version
        from app.core.models import ChunkEmbedding
        def embedding(texts, *, user=None, organization_id=None, guard=None):
            self.assertFalse(connection.in_atomic_block)
            return [[1.0,0.0] for _ in texts]
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with patch('app.retrieval.semantic.vectors',side_effect=embedding):
                self.assertEqual(index_version(self.owner,self.org.pk,self.doc.current_version_id),1)
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')
        self.assertEqual(ChunkEmbedding.objects.count(),1)

    def test_embedding_revocation_prevents_storage(self):
        from app.retrieval.semantic import index_version
        from app.core.models import ChunkEmbedding
        from django.core.exceptions import ValidationError
        def embedding(texts, *, user=None, organization_id=None, guard=None):
            self.assertFalse(connection.in_atomic_block)
            Grant.objects.create(document=self.doc,user=self.owner,action='document.query',effect='deny')
            return [[1.0,0.0] for _ in texts]
        with patch('app.retrieval.semantic.vectors',side_effect=embedding):
            with self.assertRaises(ValidationError):
                index_version(self.owner,self.org.pk,self.doc.current_version_id)
        self.assertFalse(ChunkEmbedding.objects.exists())

    @override_settings(SEMANTIC_SEARCH_ENABLED=True,EMBEDDING_MODEL='test-embed')
    def test_query_embedding_failure_is_rendered_without_server_error(self):
        import hashlib
        from django.core.exceptions import ValidationError
        from app.core.models import ChunkEmbedding
        ChunkEmbedding.objects.create(chunk=self.chunk,model='test-embed',vector=[1.0,0.0],
            content_hash=hashlib.sha256(self.chunk.text.encode()).hexdigest())
        self.client.force_login(self.owner)
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with patch('app.retrieval.semantic.vectors',side_effect=ValidationError('embedding unavailable')):
                response=self.client.get(reverse('chat',args=[self.org.pk]),{'q':'synonym','scope':'all'})
            self.assertContains(response,'embedding unavailable',status_code=200)
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')

    @override_settings(SEMANTIC_SEARCH_ENABLED=True,EMBEDDING_MODEL='test-embed')
    def test_query_embedding_outside_transaction_and_revocation_rechecked(self):
        import hashlib
        from app.core.models import ChunkEmbedding
        from app.retrieval.services import search
        from app.retrieval.transactions import retrieval_transaction
        ChunkEmbedding.objects.create(chunk=self.chunk,model='test-embed',vector=[1.0,0.0],
            content_hash=hashlib.sha256(self.chunk.text.encode()).hexdigest())
        def embedding(texts, *, user=None, organization_id=None):
            self.assertFalse(connection.in_atomic_block)
            def revoke():
                try:
                    Grant.objects.create(document=self.doc,user=self.owner,action='document.query',effect='deny')
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=1) as executor:
                executor.submit(revoke).result(timeout=10)
            return [[1.0,0.0]]
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with patch('app.retrieval.semantic.vectors',side_effect=embedding) as provider:
                results=retrieval_transaction(self.owner,self.org.pk,
                    lambda:search(self.owner,self.org.pk,'semantic synonym'))
            self.assertEqual(results,[])
            provider.assert_called_once()
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')

    def test_abandoned_call_becomes_unknown_without_retry(self):
        from datetime import timedelta
        from django.utils import timezone
        from app.chat.recovery import recover_interrupted_attempts
        from app.core.models import Conversation
        thread=Conversation.objects.create(owner=self.owner,organization=self.org)
        message=Message.objects.create(conversation=thread,question='pending')
        attempt=AIRequestAttempt.objects.create(message=message,model='test-model',status='SENT',
            created_at=timezone.now()-timedelta(minutes=11))
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT,UPDATE ON core_airequestattempt TO danasand_worker')
            cursor.execute('GRANT SELECT,UPDATE ON core_message TO danasand_worker')
            cursor.execute('SET ROLE danasand_worker')
        try:
            self.assertEqual(recover_interrupted_attempts(),1)
            self.assertEqual(recover_interrupted_attempts(),0)
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')
        attempt.refresh_from_db();message.refresh_from_db()
        self.assertEqual(attempt.status,'UNKNOWN')
        self.assertEqual(attempt.error_code,'CALL_INTERRUPTED')
        self.assertEqual(message.status,'FAILED')

    def long_request(self, revoke=False, invalid=False, first_insufficient=False):
        self.chunk.text='evidence ' * 1800
        self.chunk.save(update_fields=['text'])
        Chunk.objects.create(version=self.doc.current_version,ordinal=1,locator='page:2',text='second '*2300,normalized='second')
        calls=[]
        def provider(**request):
            self.assertFalse(connection.in_atomic_block)
            data=json.loads(request['messages'][-1]['content'])
            calls.append(data)
            items=data['evidence']
            ids=[item['id'] for item in items] if 'id' in items[0] else [identifier for item in items for identifier in item['ids']]
            if revoke and len(calls)==1:
                Grant.objects.create(document=self.doc,user=self.owner,action='document.query',effect='deny')
            content='bad json' if invalid else json.dumps({'answer':'section summary','citations':ids})
            if first_insufficient and len(calls)==1:
                content=json.dumps({'answer':'not found in this section','citations':[], 'insufficient_evidence':True})
            return SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=content))])
        client=MagicMock();client.chat.completions.create.side_effect=provider
        with patch('openai.OpenAI',return_value=client):
            result=ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        return result,calls

    def test_long_summary_covers_every_chunk_and_tracks_all_calls(self):
        result,calls=self.long_request()
        self.assertEqual(len(calls),3)
        sent={item['id'] for call in calls[:-1] for item in call['evidence']}
        self.assertEqual(sent,{'E1','E2'})
        self.assertEqual({item['text'] for call in calls[:-1] for item in call['evidence']},
                         set(self.doc.current_version.chunks.values_list('text',flat=True)))
        self.assertEqual(set(result['citations']),set(str(pk) for pk in self.doc.current_version.chunks.values_list('pk',flat=True)))
        self.assertTrue(result['hierarchical_summary'])
        diagnostics=list(AIRequestAttempt.objects.order_by('created_at').values_list('diagnostics',flat=True))
        self.assertEqual([d['stage'] for d in diagnostics],['section','section','synthesis'])
        self.assertEqual([d['stage_number'] for d in diagnostics],[1,2,3])
        self.assertTrue(all(d['stage_count']==3 and d['max_output_tokens']>0 for d in diagnostics))
        self.assertEqual(AIRequestAttempt.objects.filter(status='SUCCEEDED').count(),3)
        self.assertEqual(Message.objects.get().status,'DONE')

    def test_insufficient_first_section_does_not_hide_later_evidence(self):
        result,calls=self.long_request(first_insufficient=True)
        self.assertEqual(len(calls),3)
        self.assertEqual(calls[-1]['evidence'][0]['ids'],[])
        self.assertTrue(calls[-1]['evidence'][0]['section_insufficient'])
        last=self.doc.current_version.chunks.get(ordinal=1)
        self.assertEqual(result['citations'],[str(last.pk)])
        self.assertEqual(Message.objects.get().status,'DONE')

    def test_long_summary_revocation_stops_following_stages(self):
        with self.assertRaises(ChatError): self.long_request(revoke=True)
        self.assertEqual(AIRequestAttempt.objects.count(),1)
        self.assertEqual(Message.objects.get().answer,'')

    def test_long_summary_invalid_section_is_not_delivered(self):
        with self.assertRaises(ChatError): self.long_request(invalid=True)
        self.assertEqual(Message.objects.get().status,'FAILED')
        self.assertEqual(AIRequestAttempt.objects.get().error_code,'OUTPUT_NOT_JSON')

    def test_long_summary_runtime_role(self):
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            # Fixture mutation requires tenant context before the coordinator.
            from app.tenancy.context import database_context
            with database_context(self.org.pk,self.owner.pk,'document.query'):
                self.chunk.text='evidence '*1800
                self.chunk.save(update_fields=['text'])
                Chunk.objects.create(version=self.doc.current_version,ordinal=1,locator='page:2',text='second '*2300,normalized='second')
            client=MagicMock()
            def provider(**request):
                self.assertFalse(connection.in_atomic_block)
                items=json.loads(request['messages'][-1]['content'])['evidence']
                ids=[item['id'] for item in items] if 'id' in items[0] else [pk for item in items for pk in item['ids']]
                return SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=json.dumps({'answer':'summary','citations':ids})))])
            client.chat.completions.create.side_effect=provider
            with patch('openai.OpenAI',return_value=client):
                result=ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
            self.assertTrue(result['hierarchical_summary'])
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')

    def test_long_summary_quota_stops_before_another_provider_call(self):
        self.org.ai_monthly_limit=1;self.org.save(update_fields=['ai_monthly_limit'])
        with self.assertRaises(ChatError): self.long_request()
        self.assertEqual(AIRequestAttempt.objects.count(),1)
        self.assertEqual(AIRequestAttempt.objects.get().status,'FAILED')
        self.assertEqual(AIRequestAttempt.objects.get().error_code,'SUMMARY_PLAN_FAILED')
        self.assertEqual(Message.objects.get().answer,'')

    def comparison_request(self, omit_document=False, short=False):
        other=self.create_document()
        process_job(Job.objects.get(version=other.current_version).pk)
        other.refresh_from_db()
        # Identical titles must not merge the two documents into one group.
        other.title=self.doc.title;other.save(update_fields=['title'])
        for doc in [self.doc,other]:
            Chunk.objects.filter(version=doc.current_version).update(text='evidence '*(10 if short else 1800))
        calls=[]
        client=MagicMock()
        def provider(**request):
            self.assertFalse(connection.in_atomic_block)
            data=json.loads(request['messages'][-1]['content']);calls.append(data)
            items=data['evidence']
            ids=[item['id'] for item in items] if 'id' in items[0] else [pk for item in items for pk in item['ids']]
            if omit_document and (short or 'ids' in items[0]): ids=ids[:1]
            return SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=json.dumps({'answer':'comparison','citations':ids})))])
        client.chat.completions.create.side_effect=provider
        with patch('openai.OpenAI',return_value=client):
            result=ask(self.owner,self.org.pk,'compare',[str(self.doc.pk),str(other.pk)],comparison=True)
        return result,calls

    def test_long_comparison_covers_distinct_documents_with_same_title(self):
        result,calls=self.comparison_request()
        self.assertEqual(len(calls),3)
        self.assertNotEqual(calls[0]['evidence'][0]['document_id'],calls[1]['evidence'][0]['document_id'])
        self.assertTrue(result['hierarchical_comparison'])
        self.assertTrue(all(row['all_indexed_text_included'] for row in result['coverage']))

    def test_short_comparison_rejects_one_sided_answer(self):
        with self.assertRaises(ChatError):
            self.comparison_request(omit_document=True,short=True)
        self.assertEqual(Message.objects.get().answer,'')
        self.assertEqual(AIRequestAttempt.objects.get().error_code,'COMPARISON_MISSING_DOCUMENT')

    def test_short_comparison_accepts_both_documents(self):
        result,calls=self.comparison_request(short=True)
        self.assertEqual(len(calls),1)
        self.assertEqual(len(result['citations']),2)

    def test_long_comparison_rejects_missing_document_citation(self):
        with self.assertRaises(ChatError): self.comparison_request(omit_document=True)
        self.assertEqual(Message.objects.get().answer,'')
        self.assertEqual(AIRequestAttempt.objects.filter(error_code='COMPARISON_MISSING_DOCUMENT').count(),1)

    def test_runtime_conversation_erasure_preserves_usage(self):
        result=self.run_request()
        from app.chat.history import delete_conversation
        from app.tenancy.context import database_context
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with database_context(self.org.pk,self.owner.pk,'document.query'):
                delete_conversation(self.owner,self.org.pk,result['conversation_id'])
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')
        self.assertEqual(Message.objects.get().answer,'')
        self.assertEqual(Message.objects.get().question,'')
        self.assertEqual(AIRequestAttempt.objects.count(),1)

    def test_erasure_during_provider_call_stays_deleted(self):
        with self.assertRaises(ChatError): self.run_request(mutation='delete')
        self.assertEqual(Message.objects.get().status,'DELETED')
        self.assertEqual(Message.objects.get().answer,'')

    def test_provider_capacity_error_is_explained_without_retry(self):
        import httpx
        from openai import APIStatusError
        response=httpx.Response(429,request=httpx.Request('POST','https://provider.invalid/chat'))
        client=MagicMock()
        client.chat.completions.create.side_effect=APIStatusError('limited',response=response,body=None)
        with patch('openai.OpenAI',return_value=client):
            with self.assertRaises(ChatError) as caught:
                ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        self.assertIn('سهمیه',str(caught.exception))
        self.assertEqual(client.chat.completions.create.call_count,1)
        self.assertEqual(AIRequestAttempt.objects.get().error_code,'HTTP_429')

    def test_cancellation_during_provider_call_blocks_late_answer(self):
        with self.assertRaises(ChatError): self.run_request(mutation='cancel')
        self.assertEqual(Message.objects.get().status,'CANCELLED')
        self.assertEqual(Message.objects.get().answer,'')
        self.assertEqual(AIRequestAttempt.objects.get().status,'SUCCEEDED')


    def test_persisted_cooldown_blocks_duplicate_call_then_expires(self):
        import httpx
        from datetime import timedelta
        from django.utils import timezone
        from openai import APIStatusError
        response=httpx.Response(429, headers={'Retry-After':'90'},
            request=httpx.Request('POST','https://provider.invalid/chat'))
        client=MagicMock()
        client.chat.completions.create.side_effect=APIStatusError('limited',response=response,body=None)
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with patch('openai.OpenAI',return_value=client):
                for _ in range(2):
                    with self.assertRaises(ChatError):
                        ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')
        self.assertEqual(client.chat.completions.create.call_count,1)
        self.assertEqual(AIRequestAttempt.objects.count(),1)
        attempt=AIRequestAttempt.objects.get()
        self.assertGreater(attempt.retry_after,timezone.now())
        AIRequestAttempt.objects.filter(pk=attempt.pk).update(retry_after=timezone.now()-timedelta(seconds=1))
        from app.core.models import ProviderCooldownState
        ProviderCooldownState.objects.filter(organization=self.org).update(retry_after=timezone.now()-timedelta(seconds=1))
        result=self.run_request()
        self.assertTrue(result['message_id'])

    def test_legacy_attempt_cooldown_remains_private_to_owner(self):
        from datetime import timedelta
        from django.utils import timezone
        from app.chat.capacity import ensure_capacity
        from app.core.models import Conversation
        conversation=Conversation.objects.create(owner=self.owner,organization=self.org)
        message=Message.objects.create(conversation=conversation,question='test')
        AIRequestAttempt.objects.create(message=message,model='test-model',status='FAILED',
            error_code='HTTP_429',retry_after=timezone.now()+timedelta(seconds=60))
        with self.assertRaises(ChatError): ensure_capacity(self.org.pk,'test-model',self.owner.pk)
        ensure_capacity(self.org.pk,'another-model',self.owner.pk)
        ensure_capacity(self.org.pk,'test-model',self.reader.pk)
        import uuid
        ensure_capacity(uuid.uuid4(),'test-model',self.owner.pk)

    def test_shared_cooldown_blocks_other_member_without_exposing_conversation(self):
        from datetime import timedelta
        from django.utils import timezone
        from app.chat.capacity import ensure_capacity,record_cooldown,ProviderCooldown
        from app.tenancy.context import database_context
        from app.core.models import ProviderCooldownState,Conversation
        conversation=Conversation.objects.create(owner=self.owner,organization=self.org)
        deadline=timezone.now()+timedelta(seconds=120)
        from app.authorization.policy import QUERY_DEPENDENCIES
        for action in QUERY_DEPENDENCIES:
            Grant.objects.create(document=self.doc,user=self.reader,action=action,effect='allow')
        with connection.cursor() as cursor:cursor.execute('SET ROLE danasand_runtime')
        try:
            with database_context(self.org.pk,self.owner.pk,'document.query'):
                record_cooldown(self.org.pk,'test-model',deadline)
                record_cooldown(self.org.pk,'test-model',deadline-timedelta(seconds=60))
            with database_context(self.org.pk,self.reader.pk,'document.query'):
                self.assertFalse(Conversation.objects.filter(pk=conversation.pk).exists())
                with self.assertRaises(ProviderCooldown) as caught:
                    ensure_capacity(self.org.pk,'test-model',self.reader.pk)
                self.assertEqual(caught.exception.retry_after,deadline)
                ensure_capacity(self.org.pk,'another-model',self.reader.pk)
                self.assertFalse(ProviderCooldownState.objects.filter(organization=self.other).exists())
            with patch('openai.OpenAI') as provider:
                with self.assertRaises(ProviderCooldown):
                    ask(self.reader,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
                provider.assert_not_called()
            with database_context(self.other.pk,self.outsider.pk,'document.query'):
                ensure_capacity(self.other.pk,'test-model',self.outsider.pk)
                self.assertFalse(ProviderCooldownState.objects.filter(organization=self.org).exists())
        finally:
            with connection.cursor() as cursor:cursor.execute('RESET ROLE')


    def test_concurrent_cooldowns_preserve_longest_deadline(self):
        from datetime import timedelta
        from threading import Barrier
        from django.utils import timezone
        from app.chat.capacity import record_cooldown
        from app.tenancy.context import database_context
        from app.core.models import ProviderCooldownState
        barrier=Barrier(4)
        start=timezone.now()
        def update(seconds):
            try:
                with connections['default'].cursor() as cursor:cursor.execute('SET ROLE danasand_runtime')
                barrier.wait(timeout=15)
                with database_context(self.org.pk,self.owner.pk,'document.query'):
                    record_cooldown(self.org.pk,'test-model',start+timedelta(seconds=seconds))
            finally:
                connections['default'].close()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(update,[120,30,180,60]))
        row=ProviderCooldownState.objects.get(organization=self.org,model='test-model')
        self.assertEqual(row.retry_after,start+timedelta(seconds=180))

    def test_submission_token_prevents_pending_and_completed_replays(self):
        import uuid
        from app.chat.services import DuplicateSubmission
        token=str(uuid.uuid4())
        def answer(**kwargs):
            with self.assertRaises(DuplicateSubmission):
                ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True,submission_token=token)
            return self.provider()
        client=MagicMock()
        client.chat.completions.create.side_effect=answer
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with patch('openai.OpenAI',return_value=client):
                result=ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True,submission_token=token)
                with self.assertRaises(DuplicateSubmission) as caught:
                    ask(self.owner,self.org.pk,'changed question',[str(self.doc.pk)],submission_token=token)
                self.assertEqual(caught.exception.conversation_id,result['conversation_id'])
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')
        self.assertEqual(client.chat.completions.create.call_count,1)
        self.assertEqual(Message.objects.count(),1)
        self.assertEqual(AIRequestAttempt.objects.count(),1)

    def test_invalid_submission_token_does_not_call_provider(self):
        with patch('openai.OpenAI') as provider:
            with self.assertRaises(ChatError):
                ask(self.owner,self.org.pk,'question',[str(self.doc.pk)],submission_token='invalid')
            provider.assert_not_called()
        self.assertFalse(Message.objects.exists())

    def test_web_replay_redirects_to_original_conversation(self):
        import uuid
        self.client.force_login(self.owner)
        url=reverse('chat',args=[self.org.pk])
        page=self.client.get(url)
        self.assertContains(page,'name="submission_token"')
        token=page.context['submission_token']
        uuid.UUID(token)
        data={'question':'summarize','scope':'selected','document_ids':[str(self.doc.pk)],
              'analysis_mode':'summary','submission_token':token}
        client=MagicMock()
        client.chat.completions.create.side_effect=lambda **kwargs:self.provider()
        with patch('openai.OpenAI',return_value=client):
            self.assertEqual(self.client.post(url,data).status_code,200)
            repeated=self.client.post(url,data)
        self.assertEqual(repeated.status_code,302)
        self.assertIn(str(Message.objects.get().conversation_id),repeated.url)
        self.assertEqual(client.chat.completions.create.call_count,1)

    @override_settings(MAX_OUTPUT_TOKENS=4096, ANALYSIS_OUTPUT_TOKENS=8192)
    def test_output_budget_reaches_provider_for_question_summary_and_overview(self):
        self.chunk.text="evidence output budget"
        self.chunk.normalized="evidence output budget"
        self.chunk.save(update_fields=["text","normalized"])
        for options, budget in [({},4096),({'summary':True},8192),({'overview':True},8192)]:
            with self.subTest(options=options):
                client=MagicMock()
                def provider(**request):
                    self.assertEqual(request['max_tokens'],budget)
                    return SimpleNamespace(usage=None,choices=[SimpleNamespace(
                        finish_reason='stop',message=SimpleNamespace(content=json.dumps(
                            {'answer':'supported answer','citations':[str(self.chunk.pk)]})))])
                client.chat.completions.create.side_effect=provider
                with patch('openai.OpenAI',return_value=client):
                    result=ask(self.owner,self.org.pk,'evidence',[str(self.doc.pk)],**options)
                self.assertTrue(result['citations'])
                self.assertEqual(client.chat.completions.create.call_count,1)

    def test_truncated_valid_json_is_rejected_without_retry(self):
        client=MagicMock()
        client.chat.completions.create.return_value=SimpleNamespace(usage=None,choices=[
            SimpleNamespace(finish_reason='length',message=SimpleNamespace(content=json.dumps(
                {'answer':'apparently complete','citations':[str(self.chunk.pk)]})))])
        with patch('openai.OpenAI',return_value=client), self.assertRaises(ChatError):
            ask(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        self.assertEqual(client.chat.completions.create.call_count,1)
        message=Message.objects.get()
        self.assertEqual(message.status,'INVALID_RESPONSE')
        self.assertFalse(message.answer)
        self.assertEqual(AIRequestAttempt.objects.get().error_code,'OUTPUT_TRUNCATED')
        self.assertEqual(set(AIRequestAttempt.objects.get().diagnostics),{'stage','max_output_tokens'})
        self.assertEqual(AIRequestAttempt.objects.get().diagnostics['stage'],'single')

    def test_answer_quality_warning_is_independent_of_model_text(self):
        version=self.doc.current_version
        version.extraction_stats={'numeric_accuracy_unverified':True}
        version.save(update_fields=['extraction_stats'])
        response=self.run_request(http=True)
        self.assertContains(response,'verified answer')
        self.assertContains(response,'answer-quality-warning')
        message=Message.objects.get()
        self.assertEqual(message.answer,'verified answer')
        Grant.objects.create(document=self.doc,user=self.owner,action='document.query',effect='deny')
        response=self.client.get(reverse('chat',args=[self.org.pk]),{'conversation_id':str(message.conversation_id)})
        self.assertNotContains(response,'verified answer')
        self.assertNotContains(response,'answer-quality-warning')

    def test_answer_without_numeric_flag_has_no_quality_warning(self):
        response=self.run_request(http=True)
        self.assertContains(response,'verified answer')
        self.assertNotContains(response,'answer-quality-warning')


    @override_settings(RERANK_ENABLED=True,SEMANTIC_SEARCH_ENABLED=False,REFERENCE_RETRIEVAL_ENABLED=False)
    def test_rerank_outside_transaction_runtime_revocation(self):
        from app.retrieval.services import search
        from app.retrieval.transactions import retrieval_transaction
        self.chunk.text=self.chunk.normalized='alpha first';self.chunk.save()
        Chunk.objects.create(version=self.doc.current_version,ordinal=1,text='alpha second',normalized='alpha second',locator='page:2')
        def provider(*args):
            self.assertFalse(connection.in_atomic_block)
            def revoke():
                try:
                    with transaction.atomic():
                        Organization.objects.select_for_update(nowait=True).get(pk=self.org.pk)
                        Grant.objects.create(document=self.doc,user=self.owner,action='document.query',effect='deny')
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=1) as executor:
                executor.submit(revoke).result(timeout=10)
            return [1,0]
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with patch('app.retrieval.rerank.provider_order',side_effect=provider) as api:
                hits=retrieval_transaction(self.owner,self.org.pk,lambda:search(self.owner,self.org.pk,'alpha',limit=1))
            self.assertEqual(hits,[]);api.assert_called_once()
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')


    @override_settings(SEMANTIC_SEARCH_ENABLED=False,RERANK_ENABLED=False,CHAT_QUEUE_ENABLED=False)
    def test_five_concurrent_requests_cannot_exceed_one_remaining_quota(self):
        from threading import Barrier
        from app.chat.services import prepare_answer
        from app.retrieval.transactions import retrieval_transaction
        self.org.ai_monthly_limit=1;self.org.save(update_fields=['ai_monthly_limit'])
        barrier=Barrier(5)
        def prepare():
            try:
                barrier.wait(timeout=10)
                try:
                    retrieval_transaction(self.owner,self.org.pk,
                        lambda:prepare_answer(self.owner,self.org.pk,'quota test'))
                    return True
                except ChatError:
                    return False
            finally:
                connections.close_all()
        with patch('app.chat.services.search',return_value=[self.chunk]):
            with ThreadPoolExecutor(max_workers=5) as pool:
                results=list(pool.map(lambda _:prepare(),range(5)))
        self.assertEqual(results.count(True),1)
        self.assertEqual(AIRequestAttempt.objects.filter(message__conversation__organization=self.org).count(),1)
