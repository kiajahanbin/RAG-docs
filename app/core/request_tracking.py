"""Server-generated references without recording request contents or credentials."""
import logging
from uuid import uuid4

from django.http import HttpResponseServerError
from django.template.loader import render_to_string

logger = logging.getLogger('danasand.requests')


class RequestTrackingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Never trust a client-supplied reference in operator logs.
        request.correlation_id = uuid4().hex
        response = self.get_response(request)
        response['X-Request-ID'] = request.correlation_id
        if response.status_code >= 500:
            logger.error('request_failed reference=%s status=%s',
                         request.correlation_id, response.status_code)
        return response


def server_error(request):
    # No request context processors: this page must work when the DB is down.
    reference = getattr(request, 'correlation_id', uuid4().hex)
    response = HttpResponseServerError(render_to_string(
        '500.html', {'reference': reference}))
    response['Cache-Control'] = 'no-store'
    response['X-Request-ID'] = reference
    return response
