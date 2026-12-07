import uuid
from datetime import timedelta
from django.utils import timezone
from django.conf import settings
from django.db import transaction
from app.core.models import Chunk, Document, Job
from app.documents.services import storage_path
from app.retrieval.text import chunk_text, normalize
from .extract import ExtractionError, extract
from .state import result_is_current, transition


def process_job(job_id):
    local = settings.LOCAL_PROCESSING_ENABLED and not settings.PRODUCTION
    if not local and not (settings.ANTIVIRUS_HOST and settings.CONVERTER_SPOOL_ROOT):
        return 'ISOLATED_PROCESSOR_REQUIRED'
    with transaction.atomic():
        job = Job.objects.select_for_update(of=('self',)).select_related('version__document__owner').get(pk=job_id)
        doc = Document.objects.select_for_update().get(pk=job.version.document_id)
        if job.status not in {'PENDING', 'FAILED'}:
            return job.status
        if not doc.organization.active or not doc.owner.is_active:
            return 'SUSPENDED'
        if doc.lifecycle != 'ACTIVE' or doc.revision != job.expected_revision:
            job.status = 'CANCELLED'
            job.save()
            return job.status
        from app.authorization.services import membership
        from django.http import Http404
        try:
            membership(doc.owner, doc.organization_id)
        except Http404:
            return 'SUSPENDED'
        is_pending = doc.pending_version_id == job.version_id
        if not is_pending:
            doc.processing = transition(doc.processing, 'VALIDATING')
            doc.save(update_fields=['processing'])
        job.status, job.fence = 'RUNNING', uuid.uuid4()
        job.attempts += 1
        job.lease_until = timezone.now() + timedelta(minutes=10)
        job.save()
        fence = job.fence
        # Explicit development bypass is recorded; never labelled virus-clean.
        job.version.scan_status = 'BYPASSED_DEVELOPMENT' if local else 'PENDING'
        job.version.save(update_fields=['scan_status'])
        if not is_pending:
            doc.processing = transition(doc.processing, 'EXTRACTING')
            doc.save(update_fields=['processing'])
    error = ''
    try:
        from app.documents.storage import local_file
        with local_file(job.version.storage_key) as path:
            if local:
                blocks = extract(path)
            else:
                from .isolation import isolated_extract, scan_file
                scan_file(path)
                job.version.scan_status = 'CLEAN'
                job.version.save(update_fields=['scan_status'])
                blocks = isolated_extract(path, job.id, fence)
        if sum(len(block[1]) for block in blocks) > 5_000_000:
            raise ExtractionError('TEXT_LIMIT')
        if not blocks or not any(block[1].strip() for block in blocks):
            raise ExtractionError('OCR_REQUIRED')
        prepared = []
        for block in blocks:
            locator, text = block[:2]
            kind = block[2] if len(block) >= 3 else 'original'
            for start, end, part in chunk_text(text):
                prepared.append(Chunk(version=job.version, ordinal=len(prepared), locator=locator,
                    text=part, normalized=normalize(part), start_offset=start, end_offset=end, source_kind=kind))
        if not prepared:
            raise ExtractionError('NO_TEXT')
    except ExtractionError as exc:
        error = str(exc)
    except Exception:
        error = 'PARSER_FAILED'
    with transaction.atomic():
        current = Job.objects.select_for_update().get(pk=job_id)
        doc = Document.objects.select_for_update().get(pk=job.version.document_id)
        if not result_is_current(doc.lifecycle, doc.revision, job.expected_revision, current.fence, fence):
            current.status = 'CANCELLED'
            current.save()
            return current.status
        # A worker may finish after an owner or organization is suspended.
        # Its result must not become a searchable generation.
        try:
            membership(doc.owner, doc.organization_id)
        except Http404:
            current.status, current.error_code = 'FAILED', 'SUSPENDED'
            current.save()
            if not is_pending:
                doc.processing = transition(doc.processing, 'FAILED')
                doc.save(update_fields=['processing'])
            return current.status
        if error:
            current.status = 'FAILED'
            current.error_code = error
            if not is_pending:
                doc.processing = transition(doc.processing, 'NEEDS_REVIEW' if error in {'OCR_REQUIRED', 'NO_TEXT', 'ISOLATED_DOC_CONVERTER_REQUIRED'} else 'FAILED')
        else:
            if not is_pending:
                doc.processing = transition(doc.processing, 'INDEXING')
            from app.core.models import Message,Report,GraphEdge
            Message.objects.filter(dependencies=job.version,status='DONE').update(status='STALE',answer='',citations=[])
            Report.objects.filter(dependencies=job.version).update(status='STALE')
            GraphEdge.objects.filter(evidence__version=job.version).update(status='STALE')
            Chunk.objects.filter(version=job.version).delete()
            Chunk.objects.bulk_create(prepared)
            from .quality import extraction_report
            job.version.extraction_stats=extraction_report(blocks, previous_stats=job.version.extraction_stats)
            job.version.save(update_fields=['extraction_stats'])
            if is_pending:
                doc.current_version = job.version
                doc.pending_version = None
                doc.publication = 'DRAFT'
                doc.revision += 1
                doc.processing = 'READY'
            else:
                doc.processing = transition(doc.processing, 'READY')
            current.status, current.error_code = 'DONE', ''
        doc.save(update_fields=['processing', 'current_version', 'pending_version', 'publication', 'revision'])
        current.save()
        return current.status
