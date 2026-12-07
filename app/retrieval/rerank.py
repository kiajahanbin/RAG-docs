"""Bounded reranking; only fresh authorized candidates may leave the process."""
from contextvars import ContextVar
import hashlib
import logging
import math
import httpx
from openai import APIError
from django.conf import settings
from app.authorization.services import membership,can

_cache=ContextVar('rerank_result',default=None)

class RerankRequired(Exception):
    def __init__(self,key,question,texts,guard=None):
        self.key,self.question,self.texts=key,question,texts
        self.guard=guard

def provider_order(question,texts,base_url=None,api_key=None,model=None,timeout=20):
    if model is None and settings.RERANK_MODEL not in settings.RERANK_MODEL_ALLOWLIST:
        raise ValueError('Rerank model is not allowed')
    with httpx.Client(timeout=timeout,follow_redirects=False,trust_env=False) as client:
        response=client.post((base_url or settings.RERANK_BASE_URL).rstrip('/')+'/rerank',
            headers={'Authorization':'Bearer '+(api_key if api_key is not None else settings.RERANK_API_KEY)},
            json={'model':model or settings.RERANK_MODEL,'query':question,'documents':texts,'top_n':len(texts)})
        response.raise_for_status()
        rows=response.json()['results']
    if not isinstance(rows,list) or len(rows)!=len(texts):
        raise ValueError('Incomplete ranking')
    order=[]
    for row in rows:
        index=row['index'];score=row['relevance_score']
        if type(index) is not int or not 0<=index<len(texts) or index in order:
            raise ValueError('Invalid index')
        if type(score) not in (float,int) or not math.isfinite(score) or not 0<=score<=1:
            raise ValueError('Invalid score')
        order.append(index)
    return order

def rank(user,organization_id,question,chunks,limit):
    baseline=chunks[:limit]
    if not settings.RERANK_ENABLED or len(chunks)<2:
        return baseline
    candidates=chunks[:24]
    member=membership(user,organization_id)
    if any(not can(user,c.version.document,'document.query') or
           c.version.document.classification not in member.organization.external_ai_classifications
           for c in candidates):
        return baseline
    texts=[c.text for c in candidates]
    if sum(map(len,texts))>60000:
        return baseline
    key=hashlib.sha256(repr((str(user.pk),str(organization_id),question,settings.RERANK_MODEL,
        [(str(c.pk),c.version.document.revision,c.text) for c in candidates])).encode()).hexdigest()
    cached=_cache.get()
    if cached is None:
        def guard():
            from app.tenancy.context import database_context
            from app.core.models import Chunk
            from django.core.exceptions import ValidationError
            with database_context(organization_id,user.pk,'document.query'):
                member=membership(user,organization_id)
                fresh={str(c.pk):c for c in Chunk.objects.filter(pk__in=[c.pk for c in candidates]).select_related('version__document')}
                for old in candidates:
                    c=fresh.get(str(old.pk))
                    if (c is None or c.text!=old.text or c.version.document.current_version_id!=c.version_id
                        or not can(user,c.version.document,'document.query')
                        or c.version.document.classification not in member.organization.external_ai_classifications):
                        raise ValidationError('Source changed before provider retry.')
        raise RerankRequired(key,question,texts,guard)
    # Mutation while provider was running: discard its ranking, never send again automatically.
    if cached[0]!=key or cached[1] is None:
        return baseline
    return [candidates[index] for index in cached[1]][:limit]

def fetch(needed,user=None,organization_id=None):
    try:
        from app.billing.metering import metered_call
        from app.providers.routing import dispatch
        return dispatch(user,organization_id,'rerank',settings.RERANK_MODEL,
            {'query':needed.question,'documents':needed.texts},
            lambda: provider_order(needed.question,needed.texts),usage=lambda result:None,guard=needed.guard)
    except (APIError,httpx.HTTPError,ValueError,KeyError,TypeError):
        logging.getLogger(__name__).warning('rerank_unavailable_using_baseline')
        return None
