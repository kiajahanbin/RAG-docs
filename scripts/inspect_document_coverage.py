"""Read-only local document coverage diagnostics; prints no document text or secrets."""
import json
from smoke_docker import django

print(json.dumps(django('''
import json
from django.db.models import Count,Sum
from django.db.models.functions import Length
from app.core.models import Document
rows=[]
for doc in Document.objects.filter(lifecycle='ACTIVE').select_related('organization','current_version'):
    version=doc.current_version
    rows.append({'id':str(doc.pk),'title':doc.title,'organization':doc.organization.name,
        'processing':doc.processing,'pages':list(version.chunks.values('locator').annotate(chunks=Count('id'),characters=Sum(Length('text')))) if version else []})
print(json.dumps(rows,ensure_ascii=False))
'''), ensure_ascii=False, indent=2))
