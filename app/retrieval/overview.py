"""Coverage-oriented overview, distinct from keyword retrieval or full summary."""
from app.authorization.services import visible_documents
from app.core.models import Chunk
from django.core.exceptions import ValidationError

def overview_chunks(user, organization_id, document_ids, max_chars=30000):
    if not document_ids or len(set(document_ids)) > 12:
        raise ValidationError('برای مرور نکات اصلی، یک تا دوازده سند انتخاب کنید.')
    documents = [d for d in visible_documents(user, organization_id, 'document.query')
                 if str(d.pk) in document_ids and d.processing == 'READY' and d.publication != 'ARCHIVED']
    if len(documents) != len(set(document_ids)):
        raise ValidationError('یکی از اسناد انتخاب‌شده دیگر آماده یا مجاز نیست.')
    output = []
    budget = max_chars // len(documents)
    for doc in documents:
        rows = list(Chunk.objects.filter(version_id=doc.current_version_id)
                    .select_related('version__document').order_by('ordinal'))
        if not rows:
            raise ValidationError('متن یکی از اسناد هنوز آماده نیست.')
        if sum(len(row.text) for row in rows) <= budget:
            output.extend(rows)
            continue
        from .sampling import spread_within_budget
        selected = spread_within_budget(rows, budget)
        if not selected:
            raise ValidationError('هیچ قطعه‌ای در ظرفیت مرور جا نمی‌گیرد؛ متن را به بخش‌های کوچک‌تر اصلاح کنید.')
        output.extend(selected)
    return output
