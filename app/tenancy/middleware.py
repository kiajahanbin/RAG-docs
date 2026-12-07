from django.urls import resolve, Resolver404
from .context import database_context

ACTION_BY_VIEW = {
    'chat': 'document.query', 'api-search': 'document.query',
    'evidence': 'document.view_evidence', 'download': 'document.download',
    'share': 'document.share', 'trash': 'document.delete', 'restore': 'document.restore',
    'trash-list': 'document.restore', 'document-action': 'document.update_metadata',
    'purge': 'document.purge',
}


class TenantDatabaseContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            match = resolve(request.path_info)
        except Resolver404:
            return self.get_response(request)
        tenant = match.kwargs.get('organization_id')
        # Chat owns short, explicit contexts around preparation and rendering;
        # the model call must not inherit a request-wide transaction.
        if match.url_name in {'chat','api-search','ai-connections','ai-connection-edit','ai-connection-probe'}:
            return self.get_response(request)
        if request.user.is_authenticated:
            action = ACTION_BY_VIEW.get(match.url_name, 'document.view_metadata')
            if match.url_name == 'document-action' and request.method == 'POST':
                action = {'version': 'document.add_version', 'correct': 'document.correct_extraction', 'correct_chunk': 'document.correct_extraction',
                          'retry': 'document.correct_extraction','reprocess':'document.correct_extraction'}.get(request.POST.get('action'), action)
            if match.url_name in {'v1-document','v1-bulk-trash'}:
                action='document.delete' if request.method=='DELETE' or match.url_name=='v1-bulk-trash' else 'document.update_metadata' if request.method=='PATCH' else action
            with database_context(tenant, request.user.pk, action, platform=request.path.startswith('/supervisor/')):
                return self.get_response(request)
        return self.get_response(request)
