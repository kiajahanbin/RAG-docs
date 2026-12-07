import hashlib
import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.core.mail import send_mail
from django.db import transaction, connection
from django.utils import timezone
from app.core.models import Invitation, Membership, Organization, Role
from app.tenancy.services import require_capability
from app.documents.services import audit
from app.tenancy.role_profiles import can_assign_role


@transaction.atomic
def invite(user, organization_id, email, role_id):
    actor = require_capability(user, organization_id, 'members.manage')
    email = email.strip().lower()
    validate_email(email)
    role = Role.objects.filter(pk=role_id, organization_id=organization_id).first()
    if not role or not can_assign_role(actor,role):
        raise ValidationError('نقش خارج از اختیار شماست.')
    token = secrets.token_urlsafe(32)
    Invitation.objects.create(organization_id=organization_id, email=email, role=role,
        digest=hashlib.sha256(token.encode()).hexdigest(), expires_at=timezone.now() + timedelta(days=3))
    url = f'{settings.APP_BASE_URL}/accounts/invitation/{token}/'
    if settings.MAIL_ENABLED:
        transaction.on_commit(lambda: send_mail('دعوت به داناسند', 'برای پذیرش دعوت، این پیوند سه‌روزه را باز کنید:\n' + url,
            settings.DEFAULT_FROM_EMAIL, [email], fail_silently=False))
    audit(organization_id, user, 'member.invited')
    return url


@transaction.atomic
def accept(token, username, password, current_user=None):
    digest=hashlib.sha256(token.encode()).hexdigest()
    if connection.vendor=='postgresql':
        from types import SimpleNamespace
        with connection.cursor() as cursor:
            cursor.execute('SELECT * FROM danasand_invitation_lookup(%s)',[digest])
            row=cursor.fetchone()
        invitation=SimpleNamespace(id=row[0],organization_id=row[1],role_id=row[2],email=row[3]) if row else None
    else:
        invitation=Invitation.objects.select_for_update().filter(digest=digest,accepted_at__isnull=True,expires_at__gt=timezone.now(),organization__active=True).first()
    if not invitation:
        raise ValidationError('دعوت‌نامه نامعتبر، منقضی یا مصرف‌شده است.')
    User = get_user_model()
    if User.objects.filter(email__iexact=invitation.email).exists():
        if not current_user or not current_user.is_authenticated or current_user.email.lower() != invitation.email or not current_user.is_active:
            raise ValidationError('برای پذیرش دعوت با حساب موجود، ابتدا وارد همان حساب شوید.')
        user = current_user
    else:
        user = User(username=username.strip(), email=invitation.email)
        user.full_clean(exclude=['password'])
        validate_password(password, user)
        user.set_password(password)
        user.save()
    if connection.vendor=='postgresql':
        from app.tenancy.context import database_context
        with database_context(invitation.organization_id,user.pk):
            with connection.cursor() as cursor:
                cursor.execute('SELECT danasand_invitation_accept(%s,%s)',[digest,user.pk])
                if not cursor.fetchone()[0]:
                    raise ValidationError('دعوت‌نامه دیگر معتبر نیست.')
    else:
        Membership.objects.get_or_create(organization_id=invitation.organization_id,user=user,defaults={'role_id':invitation.role_id})
        invitation.accepted_at=timezone.now();invitation.save(update_fields=['accepted_at'])
        audit(invitation.organization_id,user,'invitation.accepted')
    return user
