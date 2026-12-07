from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from app.core.models import Document, Folder, Grant, Membership, ScopedGrant
from .policy import PolicyContext, decide


def membership(user, organization_id):
    if not user.is_authenticated or not user.is_active:
        raise Http404
    member = Membership.objects.select_related('organization', 'role').filter(
        organization_id=organization_id, user=user, user__is_active=True,
        active=True, organization__active=True).first()
    if member is None or member.role.organization_id != member.organization_id:
        raise Http404
    return member


def can(user, document, action):
    # A caller may retain an object loaded before the current RLS context.
    # Denied documents also hide their grants: never interpret those hidden
    # deny rows as permission to access the retained object.
    if not Document.objects.filter(pk=document.pk, organization_id=document.organization_id).exists():
        return False
    try:
        member = membership(user, document.organization_id)
    except Http404:
        return False
    grants = Grant.objects.filter(document=document, user=user).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))
    allows, denies = set(), set()
    for grant in grants:
        (allows if grant.effect == 'allow' else denies).add(grant.action)
    ancestors, folder_id = set(), document.folder_id
    while folder_id and folder_id not in ancestors:
        folder = Folder.objects.filter(pk=folder_id, organization_id=document.organization_id).first()
        if not folder:
            return False
        ancestors.add(folder_id)
        folder_id = folder.parent_id
    inherited = ScopedGrant.objects.filter(organization_id=document.organization_id).filter(
        Q(document=document) | Q(folder_id__in=ancestors)).filter(
        Q(user=user) | Q(team__users=user, team__organization_id=document.organization_id)).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).distinct()
    for grant in inherited:
        (allows if grant.effect == 'allow' else denies).add(grant.action)
    if member.role.organization_documents:
        allows.update(member.role.capabilities)
    return decide(PolicyContext(True, True, frozenset(member.role.capabilities),
                               document.owner_id == user.pk, frozenset(allows),
                               frozenset(denies), member.clearance, document.classification,
                               document.lifecycle), action)


def require_document(user, organization_id, document_id, action):
    membership(user, organization_id)
    document = Document.objects.select_related('current_version').filter(
        pk=document_id, organization_id=organization_id).first()
    if document is None or not can(user, document, action):
        raise Http404
    return document


def visible_documents(user, organization_id, action='document.view_metadata'):
    member = membership(user, organization_id)
    # Request-local batch only: no permission cache survives revocation or an
    # RLS context switch. Documents are fetched under the current RLS scope.
    documents = list(Document.objects.filter(organization_id=organization_id)
                     .select_related('current_version').order_by('-created_at'))
    if not documents:
        return []
    now = timezone.now()
    direct = {}
    for grant in Grant.objects.filter(document__organization_id=organization_id,user=user).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=now)):
        direct.setdefault(grant.document_id,[]).append(grant)
    scoped_documents, scoped_folders = {}, {}
    inherited = ScopedGrant.objects.filter(organization_id=organization_id).filter(
        Q(user=user) | Q(team__users=user,team__organization_id=organization_id)).filter(
        Q(expires_at__isnull=True) | Q(expires_at__gt=now)).distinct()
    for grant in inherited:
        if grant.document_id:
            scoped_documents.setdefault(grant.document_id,[]).append(grant)
        if grant.folder_id:
            scoped_folders.setdefault(grant.folder_id,[]).append(grant)
    folders = dict(Folder.objects.filter(organization_id=organization_id).values_list('pk','parent_id')) if any(d.folder_id for d in documents) else {}
    capabilities = frozenset(member.role.capabilities)
    visible = []
    for document in documents:
        grants = direct.get(document.pk,[]) + scoped_documents.get(document.pk,[])
        ancestors, folder_id, missing = set(), document.folder_id, False
        while folder_id and folder_id not in ancestors:
            if folder_id not in folders:
                missing = True
                break
            ancestors.add(folder_id)
            grants += scoped_folders.get(folder_id,[])
            folder_id = folders[folder_id]
        if missing:
            continue
        allows = set(capabilities) if member.role.organization_documents else set()
        denies = set()
        for grant in grants:
            (allows if grant.effect == 'allow' else denies).add(grant.action)
        if decide(PolicyContext(True,True,capabilities,document.owner_id==user.pk,
                  frozenset(allows),frozenset(denies),member.clearance,
                  document.classification,document.lifecycle),action):
            visible.append(document)
    return visible
