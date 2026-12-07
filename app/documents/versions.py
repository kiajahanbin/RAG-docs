from django.core.exceptions import ValidationError
from django.db import transaction
from app.authorization.services import require_document
from app.core.models import Chunk, Document, ExtractionRevision, GraphEdge, Job, Organization, Outbox
from app.retrieval.text import chunk_text, normalize
from .services import audit, upload


def invalidate_source_messages(version):
    """Call inside the source mutation's organization-locked transaction."""
    from app.core.models import AIRequestAttempt, Message
    affected=Message.objects.filter(dependencies=version).exclude(status__in=['DELETED','CANCELLED'])
    AIRequestAttempt.objects.filter(message__in=affected,status='PENDING').update(status='FAILED',error_code='SOURCE_CHANGED')
    affected.update(status='STALE',answer='',citations=[],queue_payload={},queue_state='STOPPED')


@transaction.atomic
def add_version(user, organization_id, document_id, file):
    Organization.objects.select_for_update().get(pk=organization_id)
    original = require_document(user, organization_id, document_id, 'document.add_version')
    if original.pending_version_id:
        raise ValidationError('ابتدا پردازش نسخهٔ در انتظار را تمام یا لغو کنید.')
    # Reuse the exact upload validation/quota path, then bind its immutable bytes
    # to the existing document before transaction commit.
    temporary = upload(user, organization_id, file, original.title)
    version = temporary.current_version
    Job.objects.filter(version=version).delete()
    temporary.current_version = None
    temporary.save(update_fields=['current_version'])
    version.document = original
    last = original.versions.order_by('-number').first()
    version.number = last.number + 1 if last else 1
    version.save(update_fields=['document', 'number'])
    temporary.lifecycle='PURGED';temporary.title='نسخهٔ موقت حذف‌شده';temporary.description=''
    temporary.save(update_fields=['lifecycle','title','description'])
    original.pending_version = version
    original.save(update_fields=['pending_version'])
    Job.objects.create(version=version, expected_revision=original.revision)
    audit(organization_id, user, 'document.version_added', original.id)
    return version


@transaction.atomic
def reprocess_document(user,organization_id,document_id):
    Organization.objects.select_for_update().get(pk=organization_id)
    doc=require_document(user,organization_id,document_id,'document.correct_extraction')
    doc=Document.objects.select_for_update().get(pk=doc.pk)
    if not doc.current_version or doc.pending_version_id or doc.processing not in {'READY','NEEDS_REVIEW','FAILED'}:
        raise ValidationError('سند در حال پردازش است یا نسخهٔ قابل بازپردازش ندارد.')
    previous=list(doc.current_version.chunks.values('locator','text','ordinal','source_kind'))
    ExtractionRevision.objects.create(version=doc.current_version,author=user,previous_chunks=previous)
    Job.objects.filter(version__document=doc,status__in=['PENDING','RUNNING','FAILED']).update(status='CANCELLED')
    invalidate_source_messages(doc.current_version)
    doc.revision+=1;doc.processing='QUARANTINED'
    doc.save(update_fields=['revision','processing'])
    job=Job.objects.create(version=doc.current_version,expected_revision=doc.revision)
    audit(organization_id,user,'document.reprocess',doc.pk)
    return job


@transaction.atomic
def correct_extraction(user, organization_id, document_id, text, expected_revision):
    Organization.objects.select_for_update().get(pk=organization_id)
    doc = require_document(user, organization_id, document_id, 'document.correct_extraction')
    if doc.revision != expected_revision or not doc.current_version or not text.strip() or len(text) > 500000:
        raise ValidationError('نسخه یا متن اصلاحی معتبر نیست.')
    previous = list(doc.current_version.chunks.values('locator', 'text', 'ordinal', 'source_kind'))
    ExtractionRevision.objects.create(version=doc.current_version, author=user, previous_chunks=previous)
    GraphEdge.objects.filter(evidence__version=doc.current_version).update(status='STALE')
    from app.core.models import Report
    invalidate_source_messages(doc.current_version)
    Report.objects.filter(dependencies=doc.current_version).update(status='STALE')
    doc.current_version.chunks.all().delete()
    for ordinal, (start, end, part) in enumerate(chunk_text(text)):
        Chunk.objects.create(version=doc.current_version, ordinal=ordinal, locator='متن بازبینی‌شده',
            text=part, normalized=normalize(part), start_offset=start, end_offset=end, source_kind='corrected')
    doc.revision += 1
    from app.ingestion.quality import extraction_report
    doc.current_version.extraction_stats=extraction_report([('متن بازبینی‌شده',text,'corrected')], previous_stats=doc.current_version.extraction_stats)
    doc.current_version.save(update_fields=['extraction_stats'])
    doc.processing, doc.publication = 'READY', 'DRAFT'
    doc.save(update_fields=['revision', 'processing', 'publication'])
    audit(organization_id, user, 'document.extraction_corrected', doc.id)


@transaction.atomic
def correct_chunk(user, organization_id, document_id, chunk_id, text, expected_revision):
    """Correct one reviewed passage without dropping page locators elsewhere."""
    Organization.objects.select_for_update().get(pk=organization_id)
    doc = require_document(user, organization_id, document_id, 'document.correct_extraction')
    doc = Document.objects.select_for_update().get(pk=doc.pk)
    if (doc.revision != expected_revision or doc.processing != 'READY'
            or doc.pending_version_id or not text.strip() or len(text) > 20000):
        raise ValidationError('??? ????? ???? ?? ??? ????? ????? ???? ?? ?????? ??? ????.')
    chunk = Chunk.objects.filter(pk=chunk_id, version_id=doc.current_version_id).first()
    if not chunk:
        raise ValidationError('???? ????? ?? ????? ???? ????.')
    if chunk.text == text:
        return
    previous = list(doc.current_version.chunks.order_by('ordinal').values(
        'locator', 'text', 'ordinal', 'source_kind', 'start_offset', 'end_offset'))
    ExtractionRevision.objects.create(version=doc.current_version, author=user, previous_chunks=previous)
    from app.core.models import Report, ChunkEmbedding
    GraphEdge.objects.filter(evidence__version=doc.current_version).update(status='STALE')
    invalidate_source_messages(doc.current_version)
    Report.objects.filter(dependencies=doc.current_version).update(status='STALE')
    ChunkEmbedding.objects.filter(chunk=chunk).delete()
    chunk.text, chunk.normalized, chunk.source_kind = text, normalize(text), 'corrected'
    chunk.end_offset = chunk.start_offset + len(text)
    chunk.save(update_fields=['text', 'normalized', 'source_kind', 'end_offset'])
    stats = dict(doc.current_version.extraction_stats)
    stats['corrected_passages'] = doc.current_version.chunks.filter(source_kind='corrected').count()
    # Reviewing one passage never certifies numbers in the entire document.
    doc.current_version.extraction_stats = stats
    doc.current_version.save(update_fields=['extraction_stats'])
    doc.revision += 1
    doc.publication = 'DRAFT'
    doc.save(update_fields=['revision', 'publication'])
    audit(organization_id, user, 'document.passage_corrected', doc.pk)
