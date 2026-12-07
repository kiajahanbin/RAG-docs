from datetime import timedelta
from unittest.mock import MagicMock, patch
from django.test import override_settings
from django.db import connection
from django.utils import timezone
from app.core.models import Message, AIRequestAttempt, Grant
from app.chat.queue import enqueue, process_request, recover_requests, dispatch_requests
from tests.integration.test_chat_transactions import ChatTransactionTests


class ChatQueueTests(ChatTransactionTests):
    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_single_failure_can_resume_only_once_with_explicit_cost_confirmation(self):
        from app.chat.checkpoints import resume_request
        from app.chat.services import ChatError
        queued=self.queue_request()
        client=MagicMock();client.chat.completions.create.side_effect=RuntimeError('interrupted')
        with patch('openai.OpenAI',return_value=client):
            self.assertEqual(process_request(queued['message_id']),'FAILED')
        message=Message.objects.get(pk=queued['message_id'])
        self.assertEqual(message.queue_state,'PAUSED')
        self.assertEqual(AIRequestAttempt.objects.get().status,'UNKNOWN')
        with self.assertRaises(ChatError):resume_request(self.owner,self.org.pk,message.pk,False)
        resume_request(self.owner,self.org.pk,message.pk,True)
        with self.assertRaises(ChatError):resume_request(self.owner,self.org.pk,message.pk,True)
        self.assertEqual(AIRequestAttempt.objects.filter(message=message).count(),2)
        client.chat.completions.create.side_effect=lambda **kwargs:self.provider()
        with patch('openai.OpenAI',return_value=client):
            self.assertEqual(process_request(message.pk),'DONE')
            self.assertEqual(process_request(message.pk),'SKIPPED')
        self.assertEqual(client.chat.completions.create.call_count,2)

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_degraded_retrieval_survives_queue_and_is_visible_in_history(self):
        from django.urls import reverse
        with patch('app.retrieval.transactions.retrieval_degraded',return_value=True):
            queued=self.queue_request()
        message=Message.objects.get(pk=queued['message_id'])
        self.assertEqual(message.queue_payload['retrieval_degraded'],'embedding_unavailable')
        client=MagicMock();client.chat.completions.create.side_effect=lambda **kwargs:self.provider()
        with patch('openai.OpenAI',return_value=client):
            self.assertEqual(process_request(message.pk),'DONE')
        self.assertEqual(AIRequestAttempt.objects.get(message=message).diagnostics['retrieval_degraded'],'embedding_unavailable')
        self.client.force_login(self.owner)
        page=self.client.get(reverse('chat',args=[self.org.pk]),{'conversation_id':str(message.conversation_id)})
        self.assertContains(page,'embedding_unavailable',count=0)
        self.assertContains(page,'جست‌وجوی جایگزین')

    def queue_request(self):
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            return enqueue(self.owner,self.org.pk,'summarize',[str(self.doc.pk)],summary=True)
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_queue_commits_without_provider_and_redelivery_is_safe(self):
        with patch('openai.OpenAI') as provider:
            queued=self.queue_request()
            provider.assert_not_called()
        self.assertEqual(AIRequestAttempt.objects.get().status,'PENDING')
        self.assertEqual(Message.objects.get().queue_state,'QUEUED')
        client=MagicMock()
        client.chat.completions.create.side_effect=lambda **kwargs:self.provider()
        with connection.cursor() as cursor:
            cursor.execute('GRANT SELECT ON auth_user,core_providercapability TO danasand_worker')
            cursor.execute('GRANT UPDATE ON core_message,core_airequestattempt,core_organization TO danasand_worker')
            cursor.execute('SET ROLE danasand_worker')
        try:
            with patch('openai.OpenAI',return_value=client):
                self.assertEqual(process_request(queued['message_id']),'DONE')
                self.assertEqual(process_request(queued['message_id']),'SKIPPED')
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')
        self.assertEqual(client.chat.completions.create.call_count,1)
        self.assertEqual(Message.objects.get().queue_payload,{})
        self.assertEqual(Message.objects.get().status,'DONE')

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_revocation_while_queued_prevents_provider_call(self):
        queued=self.queue_request()
        Grant.objects.create(document=self.doc,user=self.owner,action='document.query',effect='deny')
        with patch('openai.OpenAI') as provider:
            self.assertEqual(process_request(queued['message_id']),'FAILED')
            provider.assert_not_called()
        self.assertEqual(Message.objects.get().queue_payload,{})
        self.assertEqual(AIRequestAttempt.objects.get().status,'FAILED')

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_cancelled_queue_does_not_execute_or_retain_sources(self):
        from app.chat.history import cancel_request
        queued=self.queue_request()
        cancel_request(self.owner,self.org.pk,queued['message_id'])
        with patch('openai.OpenAI') as provider:
            self.assertEqual(process_request(queued['message_id']),'SKIPPED')
            provider.assert_not_called()
        self.assertEqual(Message.objects.get().queue_payload,{})

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_broker_failure_leaves_request_queued_for_next_dispatch(self):
        self.queue_request()
        with patch('app.chat.tasks.answer_request.delay',side_effect=RuntimeError('offline')):
            with self.assertRaises(RuntimeError): dispatch_requests()
        self.assertEqual(Message.objects.get().queue_state,'QUEUED')
        with patch('app.chat.tasks.answer_request.delay') as send:
            self.assertEqual(dispatch_requests(),1)
            send.assert_called_once_with(str(Message.objects.get().pk))

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_abandoned_claim_pauses_without_automatic_replay(self):
        queued=self.queue_request()
        Message.objects.update(queue_state='RUNNING',queue_started_at=timezone.now()-timedelta(minutes=46))
        AIRequestAttempt.objects.update(status='SENT')
        self.assertEqual(recover_requests(),1)
        self.assertEqual(AIRequestAttempt.objects.get().status,'UNKNOWN')
        self.assertEqual(Message.objects.get().queue_state,'PAUSED')
        self.assertTrue(Message.objects.get().queue_payload.get('request'))
        with patch('openai.OpenAI') as provider:
            self.assertEqual(process_request(queued['message_id']),'SKIPPED')
            provider.assert_not_called()


    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_web_returns_queued_conversation_without_provider_call(self):
        from django.urls import reverse
        self.client.force_login(self.owner)
        with patch('openai.OpenAI') as provider:
            response=self.client.post(reverse('chat',args=[self.org.pk]),
                {'question':'summarize','scope':'selected','document_ids':[str(self.doc.pk)],'analysis_mode':'summary'})
            provider.assert_not_called()
        self.assertEqual(response.status_code,302)
        self.assertEqual(Message.objects.get().queue_state,'QUEUED')
        page=self.client.get(response.url)
        self.assertContains(page,'data-queued-request')

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_long_summary_runs_through_queue(self):
        import json
        from types import SimpleNamespace
        from app.core.models import Chunk
        self.chunk.text='context '*1800;self.chunk.normalized=self.chunk.text;self.chunk.save()
        Chunk.objects.create(version=self.doc.current_version,ordinal=1,locator='page:2',
            text='second '*2000,normalized='second '*2000)
        queued=self.queue_request()
        def respond(**kwargs):
            data=json.loads(kwargs['messages'][-1]['content'])
            citations=[]
            for item in data['evidence']:
                citations.extend(item.get('ids', [item.get('id')]))
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(
                content=json.dumps({'answer':'section summary','citations':citations})))],usage=None)
        client=MagicMock();client.chat.completions.create.side_effect=respond
        with patch('openai.OpenAI',return_value=client):
            self.assertEqual(process_request(queued['message_id']),'DONE')
        self.assertEqual(client.chat.completions.create.call_count,3)
        self.assertEqual(Message.objects.get().queue_payload,{})

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_cooldown_after_enqueue_preserves_reason_without_provider_call(self):
        queued=self.queue_request()
        message=Message.objects.get(pk=queued['message_id'])
        until=timezone.now()+timedelta(seconds=90)
        prior=Message.objects.create(conversation=message.conversation,question='earlier',status='FAILED')
        AIRequestAttempt.objects.create(message=prior,model='test-model',status='FAILED',error_code='HTTP_429',retry_after=until)
        with patch('openai.OpenAI') as provider:
            self.assertEqual(process_request(message.pk),'FAILED')
            self.assertEqual(process_request(message.pk),'SKIPPED')
            provider.assert_not_called()
        attempt=AIRequestAttempt.objects.get(message=message)
        self.assertEqual(attempt.error_code,'PROVIDER_COOLDOWN')
        self.assertEqual(attempt.retry_after,until)
        self.assertEqual(attempt.status,'FAILED')
        message.refresh_from_db()
        self.assertEqual(message.queue_state,'PAUSED')
        self.assertTrue(message.queue_payload.get('request'))

    def paused_analysis(self):
        import json
        from types import SimpleNamespace
        from app.core.models import Chunk
        self.chunk.text='context '*1800;self.chunk.save()
        Chunk.objects.create(version=self.doc.current_version,ordinal=1,locator='page:2',text='second '*2300,normalized='second')
        queued=self.queue_request()
        calls=[]
        def respond(**kwargs):
            data=json.loads(kwargs['messages'][-1]['content']);calls.append(data)
            ids=[item['id'] for item in data['evidence']]
            content=json.dumps({'answer':'valid section','citations':ids}) if len(calls)==1 else 'bad json'
            return SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=content))])
        client=MagicMock();client.chat.completions.create.side_effect=respond
        with patch('openai.OpenAI',return_value=client):
            self.assertEqual(process_request(queued['message_id']),'FAILED')
        message=Message.objects.get(pk=queued['message_id'])
        self.assertEqual(message.queue_state,'PAUSED')
        self.assertEqual(len(message.queue_payload['checkpoint_notes']),1)
        return message,calls

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_resume_preserves_completed_section_and_delivers_only_final_answer(self):
        import json
        from types import SimpleNamespace
        from app.chat.checkpoints import resume_request
        from app.chat.services import ChatError
        message,previous=self.paused_analysis()
        with self.assertRaises(ChatError): resume_request(self.owner,self.org.pk,message.pk)
        resume_request(self.owner,self.org.pk,message.pk,acknowledge_cost=True)
        with self.assertRaises(ChatError): resume_request(self.owner,self.org.pk,message.pk,acknowledge_cost=True)
        calls=[]
        def respond(**kwargs):
            data=json.loads(kwargs['messages'][-1]['content']);calls.append(data)
            ids=[pk for item in data['evidence'] for pk in item.get('ids',[item.get('id')])]
            return SimpleNamespace(usage=None,choices=[SimpleNamespace(finish_reason='stop',message=SimpleNamespace(content=json.dumps({'answer':'completed','citations':ids})))])
        client=MagicMock();client.chat.completions.create.side_effect=respond
        with patch('openai.OpenAI',return_value=client):
            self.assertEqual(process_request(message.pk),'DONE')
            self.assertEqual(process_request(message.pk),'SKIPPED')
        self.assertEqual(len(calls),2)
        self.assertEqual(calls[0]['evidence'],previous[1]['evidence'])
        message.refresh_from_db()
        self.assertEqual(message.status,'DONE')
        self.assertEqual(message.queue_payload,{})
        self.assertEqual(AIRequestAttempt.objects.count(),4)

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_resume_rechecks_permission_and_cancel_erases_checkpoint(self):
        from app.chat.checkpoints import resume_request
        from app.chat.history import cancel_request
        from app.chat.services import ChatError
        message,_=self.paused_analysis()
        Grant.objects.create(document=self.doc,user=self.owner,action='document.query',effect='deny')
        with patch('openai.OpenAI') as provider:
            with self.assertRaises(ChatError): resume_request(self.owner,self.org.pk,message.pk,acknowledge_cost=True)
            provider.assert_not_called()
        cancel_request(self.owner,self.org.pk,message.pk)
        message.refresh_from_db()
        self.assertEqual(message.queue_payload,{})
        self.assertEqual(message.status,'CANCELLED')

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_crash_keeps_completed_sections_but_requires_explicit_resume(self):
        message,_=self.paused_analysis()
        Message.objects.filter(pk=message.pk).update(status='PENDING',queue_state='RUNNING',queue_started_at=timezone.now()-timedelta(minutes=46))
        AIRequestAttempt.objects.filter(message=message,status='SUCCEEDED',error_code='OUTPUT_NOT_JSON').update(status='SENT')
        self.assertEqual(recover_requests(),1)
        message.refresh_from_db()
        self.assertEqual(message.queue_state,'PAUSED')
        self.assertEqual(len(message.queue_payload['checkpoint_notes']),1)
        with patch('openai.OpenAI') as provider:
            self.assertEqual(process_request(message.pk),'SKIPPED')
            provider.assert_not_called()

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_resume_under_runtime_role_and_web_form(self):
        from app.chat.checkpoints import resume_request
        from app.tenancy.context import database_context
        from django.urls import reverse
        message,_=self.paused_analysis()
        self.client.force_login(self.owner)
        page=self.client.get(reverse('chat',args=[self.org.pk]),{'conversation_id':str(message.conversation_id)})
        self.assertContains(page,'confirm_resume')
        with connection.cursor() as cursor: cursor.execute('SET ROLE danasand_runtime')
        try:
            with database_context(self.org.pk,self.owner.pk,'document.query'):
                self.assertEqual(resume_request(self.owner,self.org.pk,message.pk,True),message.conversation_id)
        finally:
            with connection.cursor() as cursor: cursor.execute('RESET ROLE')

    @override_settings(CHAT_QUEUE_ENABLED=True)
    def test_old_execution_cannot_validate_after_manual_resume(self):
        from app.chat.checkpoints import resume_request
        from app.chat.long_summary import check_sources
        from app.chat.services import ChatError
        from app.tenancy.context import database_context
        message,_=self.paused_analysis()
        old=dict(message.queue_payload)
        resume_request(self.owner,self.org.pk,message.pk,True)
        with database_context(self.org.pk,self.owner.pk,'document.query'):
            with self.assertRaises(ChatError): check_sources(self.owner,self.org.pk,old)
        message.refresh_from_db()
        self.assertEqual(message.status,'PENDING')
        self.assertEqual(message.queue_state,'QUEUED')
