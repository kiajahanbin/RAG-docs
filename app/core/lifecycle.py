"""Explicit platform lifecycle operations; never confer access to tenant content."""
import uuid
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from app.authorization.policy import PERMISSIONS
from app.core.models import (PlatformSupervisor, PlatformAuditEvent, Organization, Membership,
    Role, Document, Folder, AccountSession, MFADevice, RecoveryCode, ExternalIdentity,
    Grant, ScopedGrant, Team, Invitation, UserTombstone)


def authorize(actor, reason):
    # The web role can update accounts, but must never modify supervisor grants.
    # Provisioning/revocation also locks the account, so this lock serializes access
    # without requiring UPDATE privileges on core_platformsupervisor.
    active_actor=get_user_model().objects.select_for_update(of=('self',)).filter(pk=actor.pk,is_active=True).first()
    if not active_actor or not PlatformSupervisor.objects.filter(user_id=active_actor.pk,active=True).exists():
        raise Http404
    if not 3 <= len(reason.strip()) <= 300:
        raise ValidationError('علت عملیات باید بین ۳ تا ۳۰۰ نویسه باشد.')


def record(actor, action, target, reason):
    PlatformAuditEvent.objects.create(actor=actor,action=action,target=str(target),reason=reason.strip())


def revoke_sessions(user):
    records = AccountSession.objects.filter(user=user)
    Session.objects.filter(session_key__in=records.values('session_key')).delete()
    records.update(revoked_at=timezone.now())


@transaction.atomic
def save_user(actor, data, reason, identifier=None):
    authorize(actor,reason)
    User=get_user_model()
    target=User.objects.select_for_update().get(pk=identifier) if identifier else User()
    if identifier and UserTombstone.objects.filter(user=target).exists():
        raise ValidationError('حساب حذف‌شده قابل ویرایش نیست.')
    if identifier and (target.pk==actor.pk or PlatformSupervisor.objects.filter(user=target,active=True).exists()):
        raise ValidationError('ویرایش حساب supervisor از این مسیر مجاز نیست.')
    target.username=data['username'].strip()
    email=data['email'].strip().lower()
    if User.objects.exclude(pk=target.pk).filter(email__iexact=email).exists():
        raise ValidationError('این ایمیل قبلاً استفاده شده است.')
    # Email changes must be verified by the account owner; never silently change a recovery address.
    if identifier and email != target.email.lower():
        raise ValidationError('تغییر ایمیل باید از امنیت حساب و با تأیید نشانی جدید انجام شود.')
    target.email=email
    target.first_name=data.get('first_name','').strip()
    target.last_name=data.get('last_name','').strip()
    target.full_clean(exclude=['password'])
    if not identifier:
        password=data.get('password','')
        validate_password(password,target)
        target.set_password(password)
    target.save()
    record(actor,'user.update' if identifier else 'user.create',target.pk,reason)
    return target


@transaction.atomic
def save_organization(actor,data,reason,identifier=None):
    authorize(actor,reason)
    org=Organization.objects.select_for_update().get(pk=identifier) if identifier else Organization()
    if org.deleted_at:
        raise ValidationError('سازمان حذف‌شده قابل ویرایش نیست.')
    org.name=data['name'].strip()
    org.contact_email=data.get('contact_email','').strip().lower()
    org.storage_limit=int(data.get('storage_limit',1073741824))
    org.ai_monthly_limit=int(data.get('ai_monthly_limit',1000))
    if not org.name or org.storage_limit < org.storage_used or org.ai_monthly_limit < 0:
        raise ValidationError('نام، سهمیهٔ فضا یا سقف درخواست معتبر نیست.')
    org.full_clean()
    org.policy_revision += 1
    org.save()
    if not identifier:
        owner=get_user_model().objects.filter(pk=data.get('owner'),is_active=True).first()
        if not owner:
            raise ValidationError('مالک اولیه باید یک کاربر فعال باشد.')
        role=Role.objects.create(organization=org,name='مالک',capabilities=sorted(PERMISSIONS))
        Membership.objects.create(organization=org,user=owner,role=role,is_owner=True,clearance=2)
        from app.tenancy.role_profiles import ensure_roles
        ensure_roles(org)
    if data.get('budget_amount') is not None:
        from .platform_budget import save_budget
        save_budget(actor,org,data['budget_amount'],data.get('budget_currency','USD'),reason)
    record(actor,'organization.update' if identifier else 'organization.create',org.pk,reason)
    return org


@transaction.atomic
def archive_organization(actor,identifier,reason,restore=False):
    authorize(actor,reason)
    org=Organization.objects.select_for_update().get(pk=identifier)
    if org.deleted_at:
        raise ValidationError('سازمان حذف‌شده قابل بازیابی نیست.')
    org.archived_at=None if restore else timezone.now()
    org.active=restore
    org.policy_revision += 1
    org.save()
    record(actor,'organization.restore' if restore else 'organization.archive',org.pk,reason)


@transaction.atomic
def delete_organization(actor,identifier,reason,confirmation):
    authorize(actor,reason)
    org=Organization.objects.select_for_update().get(pk=identifier)
    if confirmation != org.name or not org.archived_at:
        raise ValidationError('ابتدا سازمان را بایگانی و سپس نام دقیق آن را تأیید کنید.')
    # Documents must pass their own retention/hold and purge workflow first.
    if Document.objects.filter(organization=org).exclude(lifecycle='PURGED').exists():
        raise ValidationError('ابتدا اسناد را طبق سیاست نگهداری پاک‌سازی کنید؛ حذف سازمان، نگهداری قانونی را دور نمی‌زند.')
    if org.deleted_at:
        raise ValidationError('این سازمان قبلاً حذف شده است.')
    org.deleted_at=timezone.now()
    org.active=False
    org.name='سازمان حذف‌شده '+str(org.pk)[:8]
    org.contact_email=''
    org.external_ai_classifications=[]
    org.policy_revision += 1
    org.save()
    Membership.objects.filter(organization=org).update(active=False)
    Invitation.objects.filter(organization=org,accepted_at__isnull=True).update(expires_at=timezone.now())
    record(actor,'organization.delete',org.pk,reason)


@transaction.atomic
def delete_user(actor,identifier,reason,successors,confirmation):
    authorize(actor,reason)
    target=get_user_model().objects.select_for_update().get(pk=identifier)
    if target.pk==actor.pk or PlatformSupervisor.objects.filter(user=target,active=True).exists():
        raise ValidationError('حذف supervisor مجاز نیست.')
    if confirmation != target.username or UserTombstone.objects.filter(user=target).exists():
        raise ValidationError('نام کاربری را دقیق تأیید کنید.')
    memberships=list(Membership.objects.filter(user=target).select_related('organization','role').order_by('organization_id'))
    for member in memberships:
        org=Organization.objects.select_for_update().get(pk=member.organization_id)
        docs=Document.objects.filter(organization=org,owner=target)
        folders=Folder.objects.filter(organization=org,owner=target)
        if member.is_owner or docs.exists() or folders.exists():
            successor=Membership.objects.select_for_update().filter(
                pk=successors.get(str(org.pk)),organization=org,active=True,user__is_active=True).exclude(user=target).first()
            if not successor:
                raise ValidationError('برای هر سازمان دارای مالکیت، عضو فعال جایگزین انتخاب کنید.')
            docs.update(owner=successor.user)
            folders.update(owner=successor.user)
            if member.is_owner:
                successor.is_owner=True
                successor.role=member.role
                successor.clearance=max(successor.clearance,member.clearance)
                successor.save()
        member.active=False
        member.is_owner=False
        member.save()
        org.policy_revision+=1
        org.save(update_fields=['policy_revision'])
    # Inconsistent legacy ownership must never silently remain orphaned.
    if Document.objects.filter(owner=target).exists() or Folder.objects.filter(owner=target).exists():
        raise ValidationError('مالکیت خارج از عضویت معتبر وجود دارد؛ ابتدا آن را اصلاح کنید.')
    if target.email:
        Invitation.objects.filter(email__iexact=target.email,accepted_at__isnull=True).update(expires_at=timezone.now())
    revoke_sessions(target)
    MFADevice.objects.filter(user=target).delete()
    RecoveryCode.objects.filter(user=target).delete()
    ExternalIdentity.objects.filter(user=target).delete()
    Grant.objects.filter(user=target).delete()
    ScopedGrant.objects.filter(user=target).delete()
    Team.users.through.objects.filter(user_id=target.pk).delete()
    target.username='deleted-'+uuid.uuid4().hex
    target.email=target.first_name=target.last_name=''
    target.is_active=False
    target.set_unusable_password()
    target.save()
    UserTombstone.objects.create(user=target)
    record(actor,'user.delete',target.pk,reason)
