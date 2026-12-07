import re
from django.db.models import Q,Value,IntegerField,ExpressionWrapper
from django.db.models.functions import Length,Replace
from app.authorization.services import visible_documents
from app.core.models import Chunk
from .text import normalize


def lexical_search(user, organization_id, question, document_ids=None, limit=8):
    import math
    from django.db.models import Case, When, Count, FloatField
    from .query import query_groups
    documents = [d for d in visible_documents(user, organization_id, 'document.query')
                 if d.processing == 'READY' and d.publication != 'ARCHIVED'
                 and (document_ids is None or str(d.id) in document_ids)]
    groups = query_groups(question)
    if not groups or not documents:
        return []
    candidates = Chunk.objects.filter(version_id__in=[d.current_version_id for d in documents])
    conditions = []
    for terms in groups:
        match = Q()
        for term in terms:
            match |= Q(normalized__contains=term)
        conditions.append(match)
    # One aggregate query; repeated headers/common words must not win merely
    # by occurring many times in a chunk. Aliases count as a single concept.
    stats = candidates.aggregate(total=Count('pk'), **{
        'term_' + str(i): Count('pk', filter=condition)
        for i, condition in enumerate(conditions)})
    condition = Q()
    score = Value(0.0, output_field=FloatField())
    for i, match in enumerate(conditions):
        condition |= match
        frequency = stats['term_' + str(i)]
        weight = 1.0 + math.log((stats['total'] + 1) / (frequency + 1))
        score += Case(When(match, then=Value(weight)), default=Value(0.0), output_field=FloatField())
    return list(candidates.filter(condition).annotate(relevance=score)
        .select_related('version__document').order_by('-relevance','ordinal','id')[:limit])


def summary_chunks(user,organization_id,document_ids,max_chars=384000):
    if not document_ids:
        return []
    documents=[d for d in visible_documents(user,organization_id,'document.query')
        if str(d.pk) in document_ids and d.processing=='READY' and d.publication!='ARCHIVED']
    if len(documents)!=len(set(document_ids)):
        return []
    result=[];size=0
    for chunk in Chunk.objects.filter(version_id__in=[d.current_version_id for d in documents]).select_related('version__document').order_by('version_id','ordinal').iterator():
        size+=len(chunk.text)
        if size>max_chars:
            from app.chat.services import ChatError
            raise ChatError('متن انتخابی برای خلاصهٔ کامل بیش از ظرفیت این درخواست است؛ اسناد کمتری انتخاب کنید یا سؤال مشخص بپرسید.')
        result.append(chunk)
    return result


def search(user,organization_id,question,document_ids=None,limit=8):
    from django.conf import settings
    candidate_limit=min(24,limit*3) if settings.RERANK_ENABLED else limit
    lexical=lexical_search(user,organization_id,question,document_ids,candidate_limit*3 if settings.SEMANTIC_SEARCH_ENABLED else candidate_limit)
    results = lexical
    if settings.SEMANTIC_SEARCH_ENABLED:
        from .semantic import hybrid
        results = hybrid(user,organization_id,question,document_ids,lexical,candidate_limit)
    from .rerank import rank
    results=rank(user,organization_id,question,results,limit)
    if settings.REFERENCE_RETRIEVAL_ENABLED:
        from .multihop import expand_references
        # Keep the initial ranking intact; reference traversal needs its own
        # bounded budget even when the baseline fills every retrieval slot.
        results = expand_references(user,organization_id,results,limit + 4)
    return results
