"""Balanced multi-document evidence with explicit, measurable coverage."""
import re
from collections import defaultdict
from django.db.models import Count,Sum
from django.db.models.functions import Length
from app.authorization.services import visible_documents
from app.core.models import Chunk
from app.retrieval.text import normalize

def comparison_requested(question):
    return any(word in normalize(question) for word in ['مقایسه','مغایرت','مشابه','تعارض','اشتراک','تفاوت','تطبیق','compare','contradiction'])

def comparison_chunks(user,organization_id,question,document_ids,max_chars=60000):
    from app.chat.services import ChatError
    if not document_ids or not 2<=len(set(document_ids))<=12:
        raise ChatError('برای مقایسه، بین دو تا دوازده سند را انتخاب کنید.')
    docs=[d for d in visible_documents(user,organization_id,'document.query')
        if str(d.pk) in document_ids and d.processing=='READY' and d.publication!='ARCHIVED']
    if len(docs)!=len(set(document_ids)):
        raise ChatError('یکی از اسناد انتخابی دیگر آماده یا مجاز نیست.')
    qs=Chunk.objects.filter(version_id__in=[d.current_version_id for d in docs])
    stats={r['version_id']:r for r in qs.values('version_id').annotate(size=Sum(Length('text')),count=Count('id'))}
    if len(stats)!=len(docs):
        raise ChatError('متن یکی از اسناد استخراج نشده است؛ ابتدا پردازش آن را بررسی کنید.')
    # Fill small documents completely, then distribute remaining space fairly.
    budgets={};remaining=max_chars
    ordered=sorted(docs,key=lambda d:stats[d.current_version_id]['size'])
    for index,doc in enumerate(ordered):
        budget=min(stats[doc.current_version_id]['size'],remaining//(len(docs)-index))
        budgets[doc.current_version_id]=budget;remaining-=budget
    tokens=set(re.findall(r'\w+',normalize(question)))-{'در','از','به','و','را','با','چه','است','این','آن'}
    output=[]
    for doc in ordered:
        version=doc.current_version_id;budget=budgets[version]
        # At most 5 MB of text per document has already been enforced at ingestion.
        rows=list(qs.filter(version_id=version).select_related('version__document').order_by('ordinal'))
        if stats[version]['size']<=budget:
            output.extend(rows);continue
        scored=sorted(rows,key=lambda c:(-sum(normalize(c.text).count(token) for token in tokens),c.ordinal))
        # Include page/section coverage as well as lexical matches.
        spread=[rows[round(i*(len(rows)-1)/7)] for i in range(8)] if len(rows)>1 else rows
        priorities=[]
        for index in range(max(len(scored),len(spread))):
            if index<len(scored): priorities.append(scored[index])
            if index<len(spread): priorities.append(spread[index])
        selected={};used=0
        for chunk in priorities:
            if chunk.pk not in selected and used+len(chunk.text)<=budget:
                selected[chunk.pk]=chunk;used+=len(chunk.text)
        if not selected:
            raise ChatError('متن اسناد برای مقایسه در یک درخواست بسیار بزرگ است؛ اسناد کمتری انتخاب کنید.')
        output.extend(sorted(selected.values(),key=lambda c:c.ordinal))
    return output

def evidence_coverage(chunks):
    grouped=defaultdict(list)
    for chunk in chunks:
        grouped[chunk.version_id].append(chunk)
    indexed=defaultdict(list)
    for row in Chunk.objects.filter(version_id__in=grouped).order_by('ordinal').values('id','version_id','locator'):
        indexed[row['version_id']].append(row)
    output=[]
    for version,rows in grouped.items():
        selected={row.pk for row in rows}
        locations={}
        for row in indexed[version]:
            counts=locations.setdefault(row['locator'],[0,0])
            counts[0]+=1
            counts[1]+=int(row['id'] in selected)
        complete=[name for name,(total,provided) in locations.items() if total==provided]
        partial=[name for name,(total,provided) in locations.items() if 0<provided<total]
        omitted=[name for name,(total,provided) in locations.items() if provided==0]
        output.append({'document':rows[0].version.document.title,'document_id':str(rows[0].version.document_id),
            'indexed_chunks':len(indexed[version]),'provided_chunks':len(selected),
            'indexed_locations':len(locations),'provided_locations':len(complete)+len(partial),
            'complete_locations':len(complete),'partial_locations':len(partial),
            'omitted_locations':len(omitted),
            'partial_location_labels':partial[:30],'omitted_location_labels':omitted[:30],
            'location_labels_truncated':len(partial)>30 or len(omitted)>30,
            'all_indexed_text_included':len(selected)==len(indexed[version])})
    return output
