from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from app.authorization.services import require_document
from app.core.models import DeletionRecord, Document, GraphEdge, Job, Message, Organization, Report
from .services import audit, storage_path


@transaction.atomic
def request_purge(user, organization_id, document_id):
    Organization.objects.select_for_update().get(pk=organization_id)
    doc = require_document(user, organization_id, document_id, 'document.purge')
    if doc.retention_hold:
        raise ValidationError('سند مشمول نگهداری اجباری است.')
    if doc.lifecycle != 'TRASHED':
        raise ValidationError('ابتدا سند را به سطل بازیافت منتقل کنید.')
    report_keys = list(Report.objects.filter(dependencies__document=doc).exclude(storage_key='').values_list('storage_key', flat=True))
    record, _ = DeletionRecord.objects.get_or_create(document_id=doc.id, defaults={
        'organization_id': organization_id,
        'keys': list(doc.versions.values_list('storage_key', flat=True)) + report_keys})
    doc.lifecycle = 'PURGE_PENDING'
    doc.revision += 1
    doc.save(update_fields=['lifecycle', 'revision'])
    Job.objects.filter(version__document=doc).update(status='CANCELLED')
    audit(organization_id, user, 'document.purge_requested', doc.id)
    return record


def execute_purge(document_id):
    """Idempotent maintenance operation; no customer-content return value."""
    record = DeletionRecord.objects.get(document_id=document_id)
    if record.completed:
        return
    document = Document.objects.get(pk=document_id)
    if document.lifecycle != 'PURGE_PENDING' or document.retention_hold:
        raise ValidationError('حذف قطعی در وضعیت فعلی مجاز نیست.')
    with transaction.atomic():
        org = Organization.objects.select_for_update().get(pk=record.organization_id)
        record = DeletionRecord.objects.select_for_update().get(document_id=document_id)
        doc = Document.objects.select_for_update().get(pk=document_id)
        if record.completed:
            return
        if doc.retention_hold:
            raise ValidationError('سیاست نگهداری تغییر کرده است.')
        from pathlib import Path
        from django.conf import settings
        if settings.CONVERTER_SPOOL_ROOT:
            root = Path(settings.CONVERTER_SPOOL_ROOT).resolve()
            for job_id in Job.objects.filter(version__document=doc).values_list('id', flat=True):
                for directory in root.glob(f'{job_id}-*'):
                    if directory.resolve().is_relative_to(root):
                        (directory / 'cancelled').touch()
                        for folder in ('input', 'output'):
                            target = (directory / folder).resolve()
                            if target.is_relative_to(root) and target.is_dir():
                                for artifact in target.iterdir():
                                    if artifact.is_file() and not artifact.is_symlink():
                                        artifact.unlink(missing_ok=True)
        for key in record.keys:
            from .storage import delete
            delete(key)
        bytes_removed = sum(doc.versions.values_list('size', flat=True))
        Message.objects.filter(dependencies__document=doc).update(question='', answer='', citations=[], status='PURGED')
        Report.objects.filter(dependencies__document=doc).update(status='PURGED', storage_key='', name='حذف‌شده')
        GraphEdge.objects.filter(evidence__version__document=doc).update(status='STALE')
        GraphEdge.objects.filter(source_document=doc).delete()
        GraphEdge.objects.filter(target_document=doc).delete()
        doc.current_version = doc.pending_version = None
        doc.lifecycle, doc.title, doc.description = 'PURGED', 'حذف‌شده', ''
        doc.folder = None
        doc.save()
        doc.labels.all().delete()
        doc.grants.all().delete()
        from app.core.models import Comment, Favorite, Notification, ScopedGrant
        for model in (Comment, Favorite, Notification, ScopedGrant):
            model.objects.filter(document=doc).delete()
        doc.versions.all().delete()
        org.storage_used = max(0, org.storage_used - bytes_removed)
        org.policy_revision += 1
        org.save(update_fields=['storage_used', 'policy_revision'])
        record.completed = True
        record.save(update_fields=['completed'])
        audit(org.id, None, 'document.purged', doc.id)
