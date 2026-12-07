from django.core.exceptions import ValidationError
from django.db import transaction
from app.authorization.services import can, require_document
from app.core.models import Chunk, GraphEdge
from app.documents.services import audit
from app.tenancy.services import require_capability

KINDS = {'REFERENCES', 'MENTIONS', 'SIMILAR_TO', 'RELATED_TO'}


def edge_visible(user, edge):
    if not can(user, edge.source_document, 'document.view_metadata') or not can(user, edge.target_document, 'document.view_metadata'):
        return False
    evidence = list(edge.evidence.select_related('version__document'))
    return bool(evidence) and all(can(user, c.version.document, 'document.query')
        and c.version.document.current_version_id == c.version_id
        and c.version.document.processing == 'READY' for c in evidence)


@transaction.atomic
def propose(user, organization_id, source_id, target_id, kind, evidence_ids):
    require_capability(user, organization_id, 'graph.edit')
    source = require_document(user, organization_id, source_id, 'document.view_metadata')
    target = require_document(user, organization_id, target_id, 'document.view_metadata')
    chunks = list(Chunk.objects.filter(pk__in=evidence_ids, version__document__organization_id=organization_id).select_related('version__document'))
    if kind not in KINDS or source == target or not chunks or len(chunks) != len(set(evidence_ids)):
        raise ValidationError('نوع رابطه یا شواهد نامعتبر است.')
    if any(not can(user, c.version.document, 'document.query') or c.version.document.current_version_id != c.version_id for c in chunks):
        raise ValidationError('شاهد مجاز نیست.')
    edge = GraphEdge.objects.create(organization_id=organization_id, source_document=source,
        target_document=target, kind=kind, created_by=user)
    edge.evidence.set(chunks)
    audit(organization_id, user, 'graph.propose', edge.id)
    return edge


@transaction.atomic
def review(user, organization_id, edge_id, approve):
    require_capability(user, organization_id, 'graph.approve')
    edge = GraphEdge.objects.select_for_update().get(pk=edge_id, organization_id=organization_id)
    if not edge_visible(user, edge) or edge.status == 'STALE':
        raise ValidationError('شواهد رابطه معتبر نیستند؛ پیشنهاد تازه لازم است.')
    edge.status = 'APPROVED' if approve else 'REJECTED'
    edge.save(update_fields=['status'])
    audit(organization_id, user, 'graph.review', edge.id)
