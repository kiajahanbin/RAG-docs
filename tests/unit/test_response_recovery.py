from types import SimpleNamespace as NS
from django.test import SimpleTestCase
from app.providers.response_recovery import empty_transient_response


class ResponseRecoveryTests(SimpleTestCase):
    def test_only_empty_transient_responses_are_eligible(self):
        for reason in (None, 'stop', 'error'):
            for content in (None, '', '  '):
                self.assertTrue(empty_transient_response(NS(choices=[NS(finish_reason=reason,message=NS(content=content))])))
        for reason in ('length', 'content_filter', 'tool_calls', 'function_call', 'unknown'):
            self.assertFalse(empty_transient_response(NS(choices=[NS(finish_reason=reason,message=NS(content=''))])))
        for field in ('refusal', 'tool_calls', 'function_call'):
            self.assertFalse(empty_transient_response(NS(choices=[NS(finish_reason='stop',message=NS(content='',**{field:'present'}))])))
        for content in ('partial JSON', '{}', 12):
            self.assertFalse(empty_transient_response(NS(choices=[NS(finish_reason='error',message=NS(content=content))])))
        self.assertFalse(empty_transient_response(NS(choices=[])))
