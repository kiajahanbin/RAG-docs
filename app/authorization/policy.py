"""Dependency-free policy kernel; shared by views, retrieval and workers."""
from dataclasses import dataclass

DOCUMENT_ACTIONS = frozenset({
    'document.view_metadata', 'document.read', 'document.query', 'document.view_evidence',
    'document.download', 'document.update_metadata', 'document.share',
    'document.delete', 'document.restore', 'document.upload',
    'document.add_version', 'document.correct_extraction', 'document.approve',
    'document.purge', 'document.archive',
})
PERMISSIONS = DOCUMENT_ACTIONS | {'graph.view', 'graph.edit', 'graph.approve', 'graph.export',
    'audit.view', 'organization.manage', 'members.manage', 'roles.manage', 'folder.create',
    'folder.update', 'folder.delete', 'workflow.manage', 'report.view', 'report.create',
    'report.export', 'report.schedule', 'billing.manage', 'support.manage'}
QUERY_DEPENDENCIES = ('document.query', 'document.view_metadata', 'document.view_evidence')


@dataclass(frozen=True)
class PolicyContext:
    active: bool
    same_tenant: bool
    capabilities: frozenset
    owner: bool
    allows: frozenset
    denies: frozenset
    clearance: int
    classification: int
    lifecycle: str = 'ACTIVE'


def decide(context, action):
    if action not in PERMISSIONS or not context.active or not context.same_tenant:
        return False
    if context.clearance < context.classification:
        return False
    if context.lifecycle != 'ACTIVE' and not (action in {'document.restore', 'document.purge'} and context.lifecycle == 'TRASHED'):
        return False
    required = QUERY_DEPENDENCIES if action == 'document.query' else (action,)
    return all(a in context.capabilities and a not in context.denies
               and (context.owner or a in context.allows) for a in required)
