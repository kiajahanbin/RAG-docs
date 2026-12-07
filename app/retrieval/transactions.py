"""Short RLS contexts around read-only retrieval preparation.

The callback may be evaluated twice; it must not perform external side effects.
The first transaction is rolled back when a query vector is needed.
"""
from contextvars import ContextVar
from django.db import connection
from django.conf import settings
from django.core.exceptions import ValidationError
from app.tenancy.context import database_context

_query_vector = ContextVar('retrieval_query_vector', default=None)


def retrieval_degraded():
    cached = _query_vector.get()
    return cached is not None and cached[1] is None


class QueryVectorRequired(Exception):
    def __init__(self, question):
        self.question = question


def query_vector(question):
    cached = _query_vector.get()
    if cached is not None and cached[0] == question:
        return cached[1]
    if connection.in_atomic_block:
        raise QueryVectorRequired(question)
    from app.retrieval.semantic import vectors
    return vectors([question])[0]


def retrieval_transaction(user, organization_id, callback):
    if connection.in_atomic_block and any(not getattr(block, '_from_testcase', False)
                                         for block in connection.atomic_blocks):
        raise ValidationError('بازیابی باید بیرون تراکنش پایگاه داده آغاز شود.')
    from .rerank import RerankRequired,fetch,_cache
    vector_token = _query_vector.set(None)
    rank_token = _cache.set(None)
    try:
        for step in range(3):
            try:
                with database_context(organization_id,user.pk,'document.query'):
                    result = callback()
                    cached = _query_vector.get()
                    if isinstance(result, dict) and cached is not None and cached[1] is None:
                        result['retrieval_degraded'] = 'embedding_unavailable'
                    return result
            except QueryVectorRequired as needed:
                if _query_vector.get() is not None:
                    raise ValidationError('زمینهٔ پرسش تغییر کرده است؛ دوباره تلاش کنید.') from None
                from .semantic import vectors
                from .semantic import EmbeddingUnavailable
                try:
                    vector = vectors([needed.question],user=user,organization_id=organization_id)[0]
                except EmbeddingUnavailable:
                    # Accounting may hold UNKNOWN funds: do not initiate another paid call.
                    if settings.AI_BUDGET_ENFORCEMENT:
                        raise
                    import logging
                    logging.getLogger(__name__).warning('embedding_unavailable_using_lexical')
                    vector = None
                _query_vector.set((needed.question,vector))
            except RerankRequired as needed:
                _cache.set((needed.key,fetch(needed,user=user,organization_id=organization_id)))
        raise ValidationError('بازیابی تکمیل نشد؛ دوباره تلاش کنید.')
    finally:
        _query_vector.reset(vector_token)
        _cache.reset(rank_token)
