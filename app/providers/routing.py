"""Bounded failover; each attempt is separately metered, secrets stay server-side."""
from datetime import timedelta
import httpx
from django.conf import settings
from django.utils import timezone
from django.core.exceptions import ValidationError
from openai import APIConnectionError, APIStatusError
from cryptography.fernet import InvalidToken
from .models import AIConnection, AIConnectionState
from .security import validate_endpoint, decrypt_key


def connections(operation,model):
    return AIConnection.objects.filter(operation=operation,logical_model=model)


def managed_ready(operation,model):
    rows=connections(operation,model)
    if not rows.exists():
        return None
    from django.db.models import F
    return rows.filter(enabled=True,selected=True,state__verified=True,state__revision=F('revision')).exists()


def unavailable():
    return APIConnectionError(message='هیچ اتصال AI آزموده و در دسترسی باقی نمانده است؛ پنل اتصال‌ها را بررسی کنید.',request=httpx.Request('POST','https://ai.invalid/'))


def raw_call(row,request):
    from openai import OpenAI
    try:
        validate_endpoint(row.base_url,row.local_endpoint,resolve=True)
    except ValidationError:
        raise unavailable() from None
    key=decrypt_key(row.encrypted_key)
    payload={**request,'model':row.remote_model}
    chat_rerank=row.operation=='rerank' and row.rerank_mode=='chat'
    if row.operation=='rerank' and not chat_rerank:
        from app.retrieval.rerank import provider_order
        return provider_order(payload['query'],payload['documents'],base_url=row.base_url,api_key=key,model=row.remote_model,timeout=row.timeout_seconds)
    if chat_rerank:
        from .chat_rerank import ranking_request
        payload=ranking_request(row.remote_model,request['query'],request['documents'])
    # No redirects: never send Authorization to a redirected endpoint.
    with httpx.Client(timeout=row.timeout_seconds,follow_redirects=False,trust_env=False) as transport:
        with OpenAI(base_url=row.base_url,api_key=key,timeout=row.timeout_seconds,max_retries=0,http_client=transport) as client:
            if chat_rerank:
                # Parse after metering so malformed but billed replies retain real usage.
                return client.chat.completions.create(**payload)
            return (client.chat.completions.create(**payload) if row.operation=='chat'
                    else client.embeddings.create(**payload))


def health(row,success,code='',until=None,verified=None):
    values={'status':'healthy' if success else 'failed','error_code':code,'checked_at':timezone.now()}
    if verified is not None:values['verified']=verified
    # Compare revision so an old in-flight request cannot bless a rotated key.
    query=AIConnectionState.objects.filter(connection_id=row.pk,revision=row.revision)
    if success:
        # Do not cancel a concurrent longer cooldown.
        query.update(**values)
    else:
        query.update(**values)
        if until:
            from django.db.models import Q
            query.filter(Q(cooldown_until__isnull=True)|Q(cooldown_until__lt=until)).update(cooldown_until=until)


def dispatch(user,org,operation,model,request,legacy,usage=lambda r:r.usage,guard=None):
    from app.billing.metering import metered_call
    rows=connections(operation,model)
    if not rows.exists():
        return metered_call(user,org,operation,model,legacy,usage=usage)
    from django.db.models import F,Q
    candidates=list(rows.filter(enabled=True,selected=True,state__verified=True,state__revision=F('revision'))
        .filter(Q(state__cooldown_until__isnull=True)|Q(state__cooldown_until__lte=timezone.now()))[:5])
    for row in candidates:
        # Refresh before each attempt: an administrator may revoke a route.
        row=connections(operation,model).filter(pk=row.pk,enabled=True,selected=True,revision=row.revision).first()
        if row is None:continue
        if guard:guard()
        chat_rerank=operation=='rerank' and row.rerank_mode=='chat'
        try:
            result=metered_call(user,org,'chat' if chat_rerank else operation,row.remote_model,lambda:raw_call(row,request),
                usage=(lambda r:r.usage) if chat_rerank else usage,configured_tariff=row.tariff,provider_id=row.pk)
        except (APIConnectionError,APIStatusError,httpx.HTTPError,InvalidToken) as exc:
            status=getattr(exc,'status_code',None)
            if isinstance(exc,httpx.HTTPStatusError):status=exc.response.status_code
            eligible=status in {401,403,404,408,429} or (status is not None and status>=500) or isinstance(exc,(APIConnectionError,httpx.TransportError,InvalidToken))
            health(row,False,f'HTTP_{status}' if status else 'CONNECTION_ERROR',timezone.now()+timedelta(seconds=60))
            if not eligible:raise
            if status==429 and getattr(exc,'response',None) is not None:
                from app.chat.capacity import retry_deadline
                health(row,False,'HTTP_429',retry_deadline(exc.response))
            continue
        if chat_rerank:
            from .chat_rerank import parse_ranking
            try:result=parse_ranking(result,len(request['documents'])).order
            except ValueError:
                health(row,False,'INVALID_RANKING',timezone.now()+timedelta(seconds=60))
                raise
        health(row,True)
        return result
    raise unavailable()


def chat_call(user,org,request,prepared=None,attempt_id=None):
    def legacy():
        from openai import OpenAI
        client=OpenAI(base_url=settings.AVALAI_BASE_URL,api_key=settings.AVALAI_API_KEY,timeout=settings.AI_TIMEOUT_SECONDS,max_retries=0)
        try:return client.chat.completions.create(**request)
        finally:client.close()
    def guard():
        if prepared is not None:
            from app.tenancy.context import database_context
            from app.chat.long_summary import check_sources
            with database_context(org,user.pk,'document.query'):
                check_sources(user,org,prepared)
    # Guard the legacy route too. Each retry is a new metered call with a new
    # budget reservation; transport failures are never retried here.
    guard()
    result=dispatch(user,org,'chat',request['model'],request,legacy,guard=guard)
    from .response_recovery import empty_transient_response,recovery_details
    if not empty_transient_response(result):
        return result
    def record(values):
        if prepared is None:return
        from app.core.models import AIRequestAttempt
        from app.tenancy.context import database_context
        with database_context(org,user.pk,'document.query'):
            attempt=AIRequestAttempt.objects.select_for_update().get(pk=attempt_id or prepared['attempt'])
            attempt.diagnostics={**attempt.diagnostics,'empty_response_recovery':values}
            attempt.save(update_fields=['diagnostics'])
    details={'limit':1,'first_response':recovery_details(result),'state':'pending'}
    record(details)
    try:
        guard()
        result=dispatch(user,org,'chat',request['model'],request,legacy,guard=guard)
    except Exception:
        record({**details,'state':'failed'})
        raise
    record({**details,'state':'received','second_response_empty':empty_transient_response(result)})
    return result


def embedding_call(user,org,texts,guard=None):
    request={'model':settings.EMBEDDING_MODEL,'input':texts}
    def legacy():
        from openai import OpenAI
        client=OpenAI(base_url=settings.EMBEDDING_BASE_URL,api_key=settings.EMBEDDING_API_KEY or 'local',timeout=30,max_retries=0)
        try:return client.embeddings.create(**request)
        finally:client.close()
    return dispatch(user,org,'embedding',settings.EMBEDDING_MODEL,request,legacy,guard=guard)
