from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from app.authorization.policy import PERMISSIONS
from app.authorization.services import membership
from app.core.models import Document, Folder, Membership, Organization, Role, ScopedGrant, Team
from app.documents.services import audit
from .role_profiles import can_assign_role


def require_capability(user, organization_id, action):
    member = membership(user, organization_id)
    if action not in member.role.capabilities:
        raise Http404
    return member


def bump_policy(org):
    org.policy_revision += 1
    org.save(update_fields=['policy_revision'])


@transaction.atomic
def create_role(user, organization_id, name, capabilities):
    org = Organization.objects.select_for_update().get(pk=organization_id)
    actor = require_capability(user, organization_id, 'roles.manage')
    capabilities = set(capabilities)
    if not name.strip() or len(name) > 80 or not capabilities <= PERMISSIONS or not capabilities <= set(actor.role.capabilities):
        raise ValidationError('نام یا مجوزهای نقش معتبر نیست یا از اختیار شما بیشتر است.')
    if Role.objects.filter(organization=org, name=name.strip()).exists():
        raise ValidationError('نام نقش تکراری است.')
    role = Role.objects.create(organization=org, name=name.strip(), capabilities=sorted(capabilities))
    audit(org.id, user, 'role.create', role.id)
    return role


@transaction.atomic
def change_member(user, organization_id, member_id, role_id, active=True, successor_id=None):
    org = Organization.objects.select_for_update().get(pk=organization_id)
    actor = require_capability(user, organization_id, 'members.manage')
    target = Membership.objects.select_for_update().filter(pk=member_id, organization=org).first()
    role = Role.objects.filter(pk=role_id, organization=org).first()
    if not target or not role or not can_assign_role(actor,role):
        raise ValidationError('عضو یا نقش خارج از اختیار شماست.')
    if target.is_owner and (not active or target.role_id != role.pk):
        raise ValidationError('ابتدا مالکیت سازمان را منتقل کنید.')
    if not active:
        resources = Document.objects.filter(organization=org, owner=target.user).exclude(lifecycle='PURGED')
        if resources.exists() or Folder.objects.filter(organization=org,owner=target.user).exists():
            successor = Membership.objects.filter(pk=successor_id, organization=org, active=True, user__is_active=True).exclude(pk=target.pk).first()
            if not successor:
                raise ValidationError('برای خروج عضو، مالک فعال جایگزین اسناد را انتخاب کنید.')
            resources.update(owner=successor.user)
            Folder.objects.filter(organization=org, owner=target.user).update(owner=successor.user)
    target.role, target.active = role, active
    target.save(update_fields=['role', 'active'])
    bump_policy(org)
    audit(org.id, user, 'member.change', target.pk)


@transaction.atomic
def transfer_ownership(user, organization_id, successor_id):
    org = Organization.objects.select_for_update().get(pk=organization_id)
    actor = membership(user, org.id)
    successor = Membership.objects.select_for_update().filter(pk=successor_id, organization=org, active=True, user__is_active=True).first()
    if not actor.is_owner or not successor or successor.pk == actor.pk:
        raise ValidationError('انتقال مالکیت مجاز نیست.')
    # Transfer the owner's role and clearance as an explicit ownership operation.
    successor.is_owner, successor.role, successor.clearance = True, actor.role, actor.clearance
    successor.save(update_fields=['is_owner', 'role', 'clearance'])
    actor.is_owner = False
    actor.save(update_fields=['is_owner'])
    bump_policy(org)
    audit(org.id, user, 'organization.transfer', successor.pk)


@transaction.atomic
def create_team(user, organization_id, name, member_ids):
    require_capability(user, organization_id, 'members.manage')
    members = list(Membership.objects.filter(organization_id=organization_id, pk__in=member_ids, active=True, user__is_active=True))
    if not name.strip() or len(name) > 120 or len(members) != len(set(member_ids)):
        raise ValidationError('نام تیم یا فهرست اعضا نامعتبر است.')
    team = Team.objects.create(organization_id=organization_id, name=name.strip())
    team.users.set([m.user_id for m in members])
    audit(organization_id, user, 'team.create', team.pk)
    return team


@transaction.atomic
def set_external_policy(user, organization_id, classifications, reason):
    org = Organization.objects.select_for_update().get(pk=organization_id)
    actor = require_capability(user, org.id, 'organization.manage')
    if not actor.is_owner or not reason.strip() or not set(classifications) <= {0, 1, 2}:
        raise ValidationError('سیاست، علت یا اختیار معتبر نیست.')
    org.external_ai_classifications = sorted(set(classifications))
    org.save(update_fields=['external_ai_classifications'])
    bump_policy(org)
    audit(org.id, user, 'external_policy.change', org.id)
