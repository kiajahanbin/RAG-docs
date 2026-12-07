import uuid
from types import SimpleNamespace
from unittest.mock import patch
import httpx
from openai import APIConnectionError, APIStatusError
from django.test import TestCase, override_settings
from django.core.exceptions import ValidationError
from app.providers.models import AIConnection, AIConnectionState
from app.providers.routing import dispatch, health, managed_ready
from app.providers.security import encrypt_key, decrypt_key, validate_endpoint
from app.providers.forms import ConnectionForm


@override_settings(AI_BUDGET_ENFORCEMENT=False,MODEL_ALLOWLIST=['route'],EMBEDDING_MODEL_ALLOWLIST=['vector'])
class ConnectionTests(TestCase):
    def row(self,priority=10,**kwargs):
        row=AIConnection.objects.create(name=str(priority),operation='chat',logical_model='route',
            remote_model='actual',base_url='https://example.com/v1',encrypted_key=encrypt_key('secret'),priority=priority,**kwargs)
        AIConnectionState.objects.create(connection=row,revision=row.revision,verified=True)
        return row

    def call(self,**kwargs):
        return dispatch(None,None,'chat','route',{},lambda:'legacy',usage=lambda r:None,**kwargs)

    def error(self,status):
        response=httpx.Response(status,request=httpx.Request('POST','https://example.com'))
        return APIStatusError('private provider body',response=response,body=None)

    def test_priority_and_global_cooldown(self):
        first=self.row(1);second=self.row(2)
        with patch('app.providers.routing.raw_call',side_effect=[self.error(503),'ok','next']) as call:
            self.assertEqual(self.call(),'ok')
            self.assertEqual(self.call(),'next')
        self.assertEqual([c.args[0].pk for c in call.call_args_list],[first.pk,second.pk,second.pk])
        first.state.refresh_from_db()
        self.assertEqual(first.state.error_code,'HTTP_503')
        self.assertIsNotNone(first.state.cooldown_until)

    def test_auth_rate_limit_and_transport_failover(self):
        first=self.row(1);self.row(2)
        errors=[self.error(n) for n in [401,403,404,408,429]]+[APIConnectionError(request=httpx.Request('POST','https://example.com'))]
        for error in errors:
            AIConnectionState.objects.update(cooldown_until=None)
            with self.subTest(error=type(error)),patch('app.providers.routing.raw_call',side_effect=[error,'ok']):
                self.assertEqual(self.call(),'ok')

    def test_bad_request_does_not_retry(self):
        self.row(1);self.row(2)
        with patch('app.providers.routing.raw_call',side_effect=self.error(400)) as call:
            with self.assertRaises(APIStatusError):self.call()
            self.assertEqual(call.call_count,1)

    def test_disabled_does_not_fall_back_to_environment(self):
        self.row(enabled=False)
        self.assertFalse(managed_ready('chat','route'))
        with self.assertRaises(APIConnectionError):self.call()

    def test_unverified_and_rotated_are_not_used(self):
        row=self.row();row.revision=uuid.uuid4();row.save()
        self.assertFalse(managed_ready('chat','route'))
        with self.assertRaises(APIConnectionError):self.call()

    def test_old_probe_cannot_verify_rotated_key(self):
        row=self.row()
        AIConnectionState.objects.filter(connection=row).update(revision=uuid.uuid4(),verified=False)
        health(row,True,verified=True)
        row.state.refresh_from_db()
        self.assertFalse(row.state.verified)

    def test_retry_bound(self):
        for i in range(7):self.row(i)
        with patch('app.providers.routing.raw_call',side_effect=self.error(503)) as call:
            with self.assertRaises(APIConnectionError):self.call()
            self.assertEqual(call.call_count,5)

    def test_revocation_stops_before_second_provider(self):
        self.row(1);self.row(2)
        with patch('app.providers.routing.raw_call',side_effect=self.error(503)) as call:
            with self.assertRaises(ValidationError):
                self.call(guard=self.guard())
            self.assertEqual(call.call_count,1)

    def guard(self):
        from unittest.mock import Mock
        return Mock(side_effect=[None,ValidationError('revoked')])

    def test_metering_failure_never_bypassed(self):
        self.row(1);self.row(2)
        with patch('app.billing.metering.metered_call',side_effect=ValidationError('budget')) as meter:
            with self.assertRaises(ValidationError):self.call()
            self.assertEqual(meter.call_count,1)

    def test_actual_provider_and_tariff_are_metered(self):
        row=self.row()
        with patch('app.billing.metering.metered_call',return_value='ok') as meter:
            self.call()
        self.assertEqual(meter.call_args.args[3],'actual')
        self.assertEqual(meter.call_args.kwargs['provider_id'],row.pk)
        self.assertEqual(meter.call_args.kwargs['configured_tariff'],{})

    def test_legacy_works_without_managed_records(self):
        self.assertIsNone(managed_ready('chat','route'))
        self.assertEqual(self.call(),'legacy')

    def test_key_encrypted(self):
        row=self.row()
        self.assertNotIn('secret',row.encrypted_key)
        self.assertEqual(decrypt_key(row.encrypted_key),'secret')

    def test_form_and_key_rotation(self):
        data=dict(name='test',provider='openai',operation='chat',logical_model='route',remote_model='actual',
            base_url='https://api.openai.com/v1',priority=1,enabled=True,timeout_seconds=30,reason='test')
        form=ConnectionForm(data)
        self.assertFalse(form.is_valid());self.assertIn('api_key',form.errors)
        data['api_key']='private-key'
        form=ConnectionForm(data)
        self.assertTrue(form.is_valid(),form.errors)
        self.assertNotIn('private-key',form.as_p())
        row=self.row()
        data['api_key']=''
        form=ConnectionForm(data,instance=row)
        self.assertFalse(form.is_valid());self.assertIn('api_key',form.errors)

    def test_embedding_alias_rejected(self):
        form=ConnectionForm(dict(name='x',provider='openai',operation='embedding',logical_model='vector',remote_model='different',
            base_url='https://api.openai.com/v1',priority=1,timeout_seconds=30,reason='test',api_key='key'))
        self.assertFalse(form.is_valid());self.assertIn('remote_model',form.errors)

    def test_endpoint_restrictions(self):
        for url in ['http://example.com','https://user:secret@example.com','https://example.com?key=secret','https://127.0.0.1','http://169.254.169.254']:
            with self.subTest(url=url),self.assertRaises(ValidationError):validate_endpoint(url)
        self.assertEqual(validate_endpoint('http://host.docker.internal:11434/v1',True),'http://host.docker.internal:11434/v1')

    def test_anonymous_cannot_access_panel(self):
        self.assertEqual(self.client.get('/supervisor/ai-connections/').status_code,404)

    def login_supervisor(self):
        import time
        from django.contrib.auth import get_user_model
        from app.core.models import PlatformSupervisor,MFADevice
        user=get_user_model().objects.create_user(username='provider-admin')
        PlatformSupervisor.objects.create(user=user)
        MFADevice.objects.create(user=user,confirmed=True,encrypted_secret='unused')
        self.client.force_login(user)
        session=self.client.session;session['mfa_at']=time.time();session.save()
        return user

    def test_admin_save_probe_and_secret_never_rendered(self):
        self.login_supervisor()
        response=self.client.post('/supervisor/ai-connections/',dict(name='primary',provider='openai',operation='chat',
            logical_model='route',remote_model='actual',base_url='https://api.openai.com/v1',priority=1,enabled=True,
            timeout_seconds=30,reason='Add provider',api_key='new-private-key'))
        self.assertEqual(response.status_code,302)
        row=AIConnection.objects.get()
        self.assertEqual(decrypt_key(row.encrypted_key),'new-private-key')
        self.assertFalse(row.state.verified)
        response=self.client.get(f'/supervisor/ai-connections/{row.pk}/edit/')
        self.assertEqual(response.status_code,200)
        self.assertNotContains(response,'new-private-key')
        with patch('app.providers.views.raw_call',return_value=SimpleNamespace()),patch('app.chat.response_validation.validate_answer'):
            response=self.client.post(f'/supervisor/ai-connections/{row.pk}/probe/')
        self.assertEqual(response.status_code,302)
        row.state.refresh_from_db()
        self.assertTrue(row.state.verified)
        self.assertEqual(row.state.status,'healthy')
        self.assertContains(self.client.get('/supervisor/ai-connections/'),'healthy')

    def test_probe_get_is_not_allowed(self):
        self.login_supervisor();row=self.row()
        with patch('app.providers.views.raw_call') as call:
            self.assertEqual(self.client.get(f'/supervisor/ai-connections/{row.pk}/probe/').status_code,405)
            call.assert_not_called()

    def multi_payload(self,operations=('chat','embedding','rerank')):
        return dict(name='shared',provider='openai',base_url='https://api.openai.com/v1',api_key='shared-key',
            priority=3,enabled=True,timeout_seconds=30,reason='Configure multiple models',operations=list(operations),
            chat_logical_model='route',chat_remote_model='chat-model',embedding_logical_model='vector',
            embedding_remote_model='vector',rerank_logical_model='rank',rerank_remote_model='rank-model')

    @override_settings(RERANK_MODEL_ALLOWLIST=['rank'])
    def test_multiple_models_share_credential_and_edit_group(self):
        self.login_supervisor()
        response=self.client.post('/supervisor/ai-connections/',self.multi_payload())
        self.assertEqual(response.status_code,302)
        rows=list(AIConnection.objects.order_by('operation'))
        self.assertEqual(len(rows),3)
        self.assertEqual(len({r.credential_group for r in rows}),1)
        self.assertEqual({r.operation:r.remote_model for r in rows},{'chat':'chat-model','embedding':'vector','rerank':'rank-model'})
        self.assertTrue(all(decrypt_key(r.encrypted_key)=='shared-key' for r in rows))
        response=self.client.get(f'/supervisor/ai-connections/{rows[1].pk}/edit/')
        self.assertEqual(response.status_code,200)
        self.assertEqual(set(response.context['form'].initial['operations']),{'chat','embedding','rerank'})
        payload=self.multi_payload(('embedding',));payload['api_key']='rotated-key'
        response=self.client.post(f'/supervisor/ai-connections/{rows[1].pk}/edit/',payload)
        self.assertEqual(response.status_code,302)
        self.assertEqual(list(AIConnection.objects.filter(selected=True).values_list('operation',flat=True)),['embedding'])
        self.assertTrue(all(decrypt_key(r.encrypted_key)=='rotated-key' for r in AIConnection.objects.all()))
        payload=self.multi_payload();payload['api_key']=''
        response=self.client.post(f'/supervisor/ai-connections/{rows[1].pk}/edit/',payload)
        self.assertEqual(response.status_code,302)
        self.assertEqual(AIConnection.objects.filter(selected=True).count(),3)
        self.assertEqual(AIConnection.objects.count(),3)
        self.assertTrue(all(decrypt_key(r.encrypted_key)=='rotated-key' for r in AIConnection.objects.all()))

    def test_selected_model_required_and_atomic_validation(self):
        self.login_supervisor()
        payload=self.multi_payload(('chat','embedding'));payload['embedding_remote_model']=''
        response=self.client.post('/supervisor/ai-connections/',payload)
        self.assertEqual(response.status_code,200)
        self.assertIn('embedding_remote_model',response.context['form'].errors)
        self.assertFalse(AIConnection.objects.exists())

    def test_unselected_models_not_required(self):
        from app.providers.forms import MultiConnectionForm
        payload=self.multi_payload(('chat',))
        for field in list(payload):
            if field.startswith(('embedding_','rerank_')):del payload[field]
        form=MultiConnectionForm(payload)
        self.assertTrue(form.is_valid(),form.errors)
        self.assertEqual(len(form.validated),1)

    def test_no_operation_is_rejected(self):
        from app.providers.forms import MultiConnectionForm
        form=MultiConnectionForm(self.multi_payload(()))
        self.assertFalse(form.is_valid())
        self.assertIn('operations',form.errors)

    def test_runtime_cannot_modify_credentials_without_platform_context(self):
        from django.db import connection
        row=self.row()
        with connection.cursor() as cursor:
            cursor.execute('SET LOCAL ROLE danasand_runtime')
            try:
                self.assertEqual(AIConnection.objects.filter(pk=row.pk).update(priority=99),0)
                self.assertEqual(AIConnection.objects.get(pk=row.pk).priority,10)
            finally:cursor.execute('RESET ROLE')
