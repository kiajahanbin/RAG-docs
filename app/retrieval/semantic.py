"""Permission-aware dense retrieval with explicit provider/model configuration."""
import hashlib
import math
import logging
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection
from app.tenancy.context import database_context
from app.core.models import Chunk,ChunkEmbedding
from app.authorization.services import visible_documents,can,membership


class EmbeddingUnavailable(ValidationError):
    """Transient transport/capacity failure; never a policy or budget rejection."""


def vectors(texts, user=None, organization_id=None, guard=None):
    from openai import OpenAI
    if not settings.SEMANTIC_SEARCH_ENABLED or settings.EMBEDDING_MODEL not in settings.EMBEDDING_MODEL_ALLOWLIST:
        raise ValidationError('مدل embedding فعال و مجاز نیست.')
    from openai import APIError
    try:
        from app.billing.metering import metered_call
        from app.providers.routing import embedding_call
        result=embedding_call(user,organization_id,texts,guard=guard)
    except APIError as exc:
        # Never log provider bodies, credentials, or submitted document text.
        logging.getLogger(__name__).warning('Embedding request failed: type=%s status=%s',
            type(exc).__name__, getattr(exc, 'status_code', None))
        from openai import APIConnectionError
        transient = isinstance(exc, APIConnectionError) or getattr(exc, 'status_code', None) in {408, 429, 500, 502, 503, 504}
        error = EmbeddingUnavailable if transient else ValidationError
        raise error('سرویس embedding پاسخ نداد؛ تنظیمات مدل و اتصال را بررسی کنید.') from None
    rows=sorted(result.data,key=lambda item:item.index)
    if len(rows)!=len(texts) or [r.index for r in rows]!=list(range(len(texts))):
        raise ValidationError('پاسخ embedding ناقص است.')
    output=[]
    for row in rows:
        vector=row.embedding
        if not isinstance(vector,list) or not 1<=len(vector)<=8192 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in vector):
            raise ValidationError('بردار embedding معتبر نیست.')
        norm=math.sqrt(sum(v*v for v in vector))
        if not norm:
            raise ValidationError('بردار صفر مجاز نیست.')
        output.append([v/norm for v in vector])
    if len({len(v) for v in output})!=1:
        raise ValidationError('ابعاد embedding سازگار نیست.')
    return output


def index_version(user,organization_id,version_id):
    if connection.in_atomic_block:
        raise ValidationError('نمایه‌سازی باید بیرون تراکنش پایگاه داده آغاز شود.')
    with database_context(organization_id,user.pk,'document.query'):
        chunks=_indexable_chunks(user,organization_id,version_id)
    count=0
    for start in range(0,len(chunks),32):
        batch=chunks[start:start+32]
        # Recheck each batch before sending, not only the first batch.
        with database_context(organization_id,user.pk,'document.query'):
            current={str(c.pk):c for c in _indexable_chunks(user,organization_id,version_id)}
            if any(str(c.pk) not in current or current[str(c.pk)].text!=c.text for c in batch):
                raise ValidationError('منبع هنگام نمایه‌سازی تغییر کرده است.')
        def guard():
            with database_context(organization_id,user.pk,'document.query'):
                current={str(c.pk):c for c in _indexable_chunks(user,organization_id,version_id)}
                if any(str(c.pk) not in current or current[str(c.pk)].text!=c.text for c in batch):
                    raise ValidationError('Source changed before provider retry.')
        embeddings=vectors([c.text for c in batch],user=user,organization_id=organization_id,guard=guard)
        with database_context(organization_id,user.pk,'document.query'):
            # Serialize authorization with organization policy mutations.
            from app.core.models import Organization
            Organization.objects.select_for_update().get(pk=organization_id)
            current={str(c.pk):c for c in _indexable_chunks(user,organization_id,version_id)}
            for chunk,vector in zip(batch,embeddings):
                fresh=current.get(str(chunk.pk))
                if not fresh or fresh.text!=chunk.text:
                    raise ValidationError('منبع هنگام نمایه‌سازی تغییر کرده است.')
                ChunkEmbedding.objects.update_or_create(chunk=fresh,model=settings.EMBEDDING_MODEL,
                    defaults={'vector':vector,'content_hash':hashlib.sha256(fresh.text.encode()).hexdigest()})
                count+=1
    return count


def _indexable_chunks(user,organization_id,version_id):
    chunks=list(Chunk.objects.filter(version_id=version_id,version__document__organization_id=organization_id).select_related('version__document').order_by('ordinal'))
    if not chunks:
        return []
    member=membership(user,organization_id)
    doc=chunks[0].version.document
    if not can(user,doc,'document.query') or doc.current_version_id!=version_id or doc.classification not in member.organization.external_ai_classifications:
        raise ValidationError('دسترسی یا سیاست ارسال این سند اجازهٔ نمایه‌سازی نمی‌دهد.')
    return chunks


def search(user,organization_id,question,document_ids=None,limit=8):
    member=membership(user,organization_id)
    docs=[d for d in visible_documents(user,organization_id,'document.query')
        if d.processing=='READY' and d.publication!='ARCHIVED'
        and (document_ids is None or str(d.pk) in document_ids)]
    if not docs:
        return []
    if any(d.classification not in member.organization.external_ai_classifications for d in docs):
        raise ValidationError('سیاست سازمان اجازهٔ جست‌وجوی معنایی خارجی در این محدوده را نمی‌دهد.')
    indexed=ChunkEmbedding.objects.filter(model=settings.EMBEDDING_MODEL,chunk__version_id__in=[d.current_version_id for d in docs]).select_related('chunk__version__document')
    if not indexed.exists():
        return []
    from .transactions import query_vector
    from django.db.models import F,Func,Value,CharField,FloatField
    from django.db.models.expressions import RawSQL
    import json
    query=query_vector(question)
    if query is None:
        return []
    # Exact SQL top-k: dimensions and content freshness are checked before LIMIT.
    digest=Func(Func(Func(F('chunk__text'),Value('UTF8'),function='convert_to'),
        function='sha256'),Value('hex'),function='encode',output_field=CharField())
    distance=RawSQL(
        'CASE WHEN vector_dims("core_chunkembedding"."vector") = %s '
        'THEN "core_chunkembedding"."vector" <=> %s::vector ELSE NULL END',
        [len(query),json.dumps(query)],output_field=FloatField())
    ranked=indexed.filter(content_hash=digest).annotate(distance=distance).filter(
        distance__isnull=False).order_by('distance','chunk_id').defer('vector')[:limit]
    member=membership(user,organization_id)
    return [item.chunk for item in ranked if can(user,item.chunk.version.document,'document.query')
        and item.chunk.version.document.classification in member.organization.external_ai_classifications]



def hybrid(user,organization_id,question,document_ids,lexical,limit):
    dense=search(user,organization_id,question,document_ids,limit*3)
    scores={};chunks={}
    for results in [lexical,dense]:
        for rank,chunk in enumerate(results,1):
            key=str(chunk.pk);chunks[key]=chunk
            scores[key]=scores.get(key,0)+1/(60+rank)
    return [chunks[key] for key in sorted(scores,key=lambda key:(-scores[key],key))[:limit]]
