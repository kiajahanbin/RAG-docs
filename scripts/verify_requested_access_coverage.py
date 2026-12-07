"""Read-only runtime-role verification of the reported local access and coverage."""
import json
from smoke_docker import django, ROOT

result=django('''
import json,hashlib
from django.db import transaction,connection
from app.core.models import Membership,Document
from app.authorization.services import can,visible_documents
from app.tenancy.context import database_context
from app.retrieval.comparison import comparison_chunks,evidence_coverage
from app.documents.services import storage_path
member=Membership.objects.select_related('user','organization','role').get(user__username='kia2',organization__name='mefa')
with transaction.atomic():
    with connection.cursor() as cursor: cursor.execute('SET LOCAL ROLE danasand_runtime')
    with database_context(member.organization_id,member.user_id,'document.query'):
        docs=visible_documents(member.user,member.organization_id,'document.query')
        assert len(docs)>=2
        assert all(can(member.user,d,'document.query') for d in docs)
        assert not any(can(member.user,d,a) for d in docs for a in ['document.delete','document.upload','document.share','document.update_metadata'])
        chunks=comparison_chunks(member.user,member.organization_id,'مقایسه و مغایرت', [str(d.pk) for d in docs])
        coverage=evidence_coverage(chunks)
    with connection.cursor() as cursor: cursor.execute('RESET ROLE')
law=Document.objects.select_related('current_version').get(pk='7a991643-a196-4ec7-9ff8-1861137c8476')
assert law.processing=='READY'
assert law.current_version.chunks.values('locator').distinct().count()==19
assert hashlib.sha256(storage_path(law.current_version.storage_key).read_bytes()).hexdigest()==law.current_version.sha256
print(json.dumps({'kia2_query':True,'kia2_mutation':False,'visible_documents':len(docs),'comparison':coverage,
    'original_checksum_verified':True,'law_processing':law.processing,'law_extraction':law.current_version.extraction_stats}))
''')
path=ROOT/'var/verification/access-and-coverage.json'
path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=True,indent=2))
