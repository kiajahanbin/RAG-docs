from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import path

from app.core.request_tracking import RequestTrackingMiddleware, server_error


def failing_view(request):
    raise RuntimeError('private-provider-key')


urlpatterns = [path('failure/', failing_view)]
handler500 = server_error


class RequestTrackingTests(SimpleTestCase):
    def test_client_reference_is_replaced(self):
        request = RequestFactory().get('/', HTTP_X_REQUEST_ID='untrusted')
        response = RequestTrackingMiddleware(lambda req: HttpResponse())(request)
        self.assertRegex(response['X-Request-ID'], r'^[a-f0-9]{32}$')
        self.assertEqual(response['X-Request-ID'], request.correlation_id)

    @override_settings(DEBUG=False, ROOT_URLCONF=__name__,
                       MIDDLEWARE=['app.core.request_tracking.RequestTrackingMiddleware'])
    def test_failure_reference_matches_page_header_and_safe_log(self):
        self.client.raise_request_exception = False
        with self.assertLogs('danasand.requests', level='ERROR') as logs:
            response = self.client.get('/failure/?secret=do-not-log')
        reference = response['X-Request-ID']
        self.assertContains(response, reference, status_code=500)
        self.assertIn(reference, logs.output[0])
        self.assertNotIn('private-provider-key', response.content.decode())
        self.assertNotIn('do-not-log', str(logs.output))
        self.assertEqual(response['Cache-Control'], 'no-store')
