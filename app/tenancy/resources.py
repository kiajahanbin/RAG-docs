"""Tenant-owned resource mutations with explicit permission and dependency checks."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from app.core.models import Organization,Role,Team,Folder,Membership,ScopedGrant,Document,Invitation
from app.authorization.policy import PERMISSIONS
from app.tenancy.services import require_capability,bump_policy
from app.documents.services import audit
from .role_profiles import can_assign_role


@transaction.atomic
def save_resource(user,organization_id,kind,data,identifier=None,delete=False):
    models={'role':Role,'team':Team,'folder':Folder}
    if kind not in models:
        raise Http404
    org=Organization.objects.select_for_update().get(pk=organization_id)
    permission={'role':'roles.manage','team':'members.manage','folder':'folder.delete' if delete else 'folder.update' if identifier else 'folder.create'}[kind]
    actor=require_capability(user,organization_id,permission)
    model=models[kind]
    target=model.objects.filter(pk=identifier,organization=org).first() if identifier else model(organization=org)
    if not target:
        raise Http404
    if kind=='role' and identifier:
        if not can_assign_role(actor,target) or Membership.objects.filter(role=target,is_owner=True).exists():
            raise ValidationError('ویرایش یا حذف نقش مالک یا نقش خارج از اختیار مجاز نیست.')
    if kind=='folder' and identifier and target.owner_id!=user.pk and not actor.is_owner:
        raise Http404
    if delete:
        dependencies=(Membership.objects.filter(role=target).exists() or Invitation.objects.filter(role=target).exists()) if kind=='role' else ScopedGrant.objects.filter(team=target).exists() if kind=='team' else (Document.objects.filter(folder=target).exists() or Folder.objects.filter(parent=target).exists() or ScopedGrant.objects.filter(folder=target).exists())
        if dependencies:
            raise ValidationError('ابتدا منابع، اعضا یا مجوزهای وابسته را تعیین تکلیف کنید.')
        key=target.pk
        target.delete()
    else:
        target.name=data.get('name','').strip()
        if not target.name:
            raise ValidationError('نام لازم است.')
        if kind=='role':
            capabilities=set(data.get('capabilities',[]))
            if not capabilities<=PERMISSIONS or not capabilities<=set(actor.role.capabilities):
                raise ValidationError('مجوز فراتر از اختیار مجاز نیست.')
            target.capabilities=sorted(capabilities)
        elif kind=='team':
            ids={int(x) for x in data.get('members',[])}
            members=list(Membership.objects.filter(organization=org,pk__in=ids,active=True,user__is_active=True))
            if len(members)!=len(ids):
                raise ValidationError('عضو انتخابی مجاز نیست.')
            if identifier and ScopedGrant.objects.filter(team=target).exists() and set(target.users.values_list('pk',flat=True))!={m.user_id for m in members}:
                raise ValidationError('ابتدا مجوزهای منابع تیم را بازبینی و لغو کنید؛ تغییر اعضا دسترسی منابع را تغییر می‌دهد.')
        elif kind=='folder':
            parent_id=data.get('parent') or None
            parent=Folder.objects.filter(pk=parent_id,organization=org).first() if parent_id else None
            if parent_id and (not parent or (parent.owner_id!=user.pk and not actor.is_owner)):
                raise ValidationError('والد مجاز نیست.')
            cursor=parent;seen={target.pk}
            while cursor:
                if cursor.pk in seen:
                    raise ValidationError('ساختار پوشه نباید دور داشته باشد.')
                seen.add(cursor.pk);cursor=cursor.parent
            if identifier and target.parent_id!=(parent.pk if parent else None):
                if Document.objects.filter(folder=target).exists() or Folder.objects.filter(parent=target).exists() or ScopedGrant.objects.filter(folder=target).exists():
                    raise ValidationError('انتقال پوشهٔ دارای منابع نیازمند بازبینی مجوزهاست؛ ابتدا وابستگی‌ها را تعیین تکلیف کنید.')
            target.parent=parent
            if not identifier:
                target.owner=user
        target.full_clean();target.save();key=target.pk
        if kind=='team':
            target.users.set([m.user_id for m in members])
    bump_policy(org)
    audit(org.pk,user,kind+('.delete' if delete else '.save'),key)
    return target
