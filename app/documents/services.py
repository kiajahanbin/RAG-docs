import hashlib
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from app.authorization.policy import DOCUMENT_ACTIONS, QUERY_DEPENDENCIES
from app.authorization.services import can, membership, require_document
from app.core.models import AuditEvent, Document, DocumentLabel, Grant, Job, Membership, Organization, Version
from app.retrieval.text import normalize

FORMATS = {'.pdf': ('application/pdf', [b'%PDF-']),
           '.docx': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document', [b'PK\x03\x04']),
           '.doc': ('application/msword', [b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1']),
           '.png': ('image/png', [b'\x89PNG\r\n\x1a\n']),
           '.jpg': ('image/jpeg', [b'\xff\xd8\xff']),
           '.jpeg': ('image/jpeg', [b'\xff\xd8\xff']),
           '.tif': ('image/tiff', [b'II*\x00', b'MM\x00*']),
           '.tiff': ('image/tiff', [b'II*\x00', b'MM\x00*'])}


def audit(organization_id, user, action, resource_id=''):
    AuditEvent.objects.create(organization_id=organization_id,
                             actor_id=user.pk if user else None,
                             action=action, resource_id=str(resource_id))


def storage_path(key):
    root = settings.PRIVATE_ROOT.resolve()
    path = (root / key).resolve()
    if not path.is_relative_to(root):
        raise ValidationError('مسیر فایل نامعتبر است.')
    return path


def upload(user, organization_id, file, title, labels='', submission_token=None):
    member = membership(user, organization_id)
    if 'document.upload' not in member.role.capabilities:
        raise Http404
    document_id=None
    if submission_token:
        try:
            token=uuid.UUID(str(submission_token))
        except (ValueError,TypeError):
            raise ValidationError('شناسهٔ بارگذاری معتبر نیست؛ صفحه را تازه کنید.') from None
        document_id=uuid.uuid5(uuid.NAMESPACE_URL,f'danasand:upload:{organization_id}:{user.pk}:{token}')
    title = title.strip()
    if not title or len(title) > 250:
        raise ValidationError('عنوان باید بین ۱ تا ۲۵۰ نویسه باشد.')
    suffix = Path(file.name).suffix.lower()
    if suffix not in FORMATS or not 0 < file.size <= settings.UPLOAD_MAX_BYTES:
        raise ValidationError('قالب فایل مجاز نیست یا حجم آن بیشتر از ۵۰ مگابایت است.')
    media_type, signatures = FORMATS[suffix]
    header = file.read(16)
    file.seek(0)
    if not any(header.startswith(signature) for signature in signatures):
        raise ValidationError('محتوای فایل با پسوند آن سازگار نیست.')
    label_names = list(dict.fromkeys(x.strip() for x in labels.replace('،', ',').split(',') if x.strip()))
    if len(label_names) > 20 or any(len(x) > 80 for x in label_names):
        raise ValidationError('حداکثر ۲۰ برچسب، هر کدام تا ۸۰ نویسه مجاز است.')
    key = f'{organization_id}/{uuid.uuid4()}{suffix}'
    path = storage_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with transaction.atomic():
            org = Organization.objects.select_for_update().get(pk=organization_id, active=True)
            membership(user, organization_id)
            if document_id:
                existing=Document.objects.filter(pk=document_id,organization_id=organization_id,owner=user).first()
                if existing:
                    if existing.lifecycle != 'ACTIVE' or not can(user,existing,'document.view_metadata'):
                        raise ValidationError('این بارگذاری قبلاً ثبت شده و اکنون در دسترس نیست؛ کتابخانه را بررسی کنید.')
                    return existing
            if org.storage_used + file.size > org.storage_limit:
                raise ValidationError('سهمیهٔ فضای سازمان کافی نیست.')
            digest = hashlib.sha256()
            size = 0
            with path.open('xb') as target:
                for part in file.chunks():
                    size += len(part)
                    if size > settings.UPLOAD_MAX_BYTES or size > file.size:
                        raise ValidationError('حجم فایل از حد مجاز عبور کرد.')
                    digest.update(part)
                    target.write(part)
            if size != file.size:
                raise ValidationError('دریافت فایل ناقص است.')
            doc = Document.objects.create(organization=org, owner=user, title=title,
                **({'id':document_id} if document_id else {}))
            version = Version.objects.create(document=doc, storage_key=key,
                original_name=Path(file.name).name[:250], sha256=digest.hexdigest(), size=size, media_type=media_type)
            doc.current_version = version
            doc.save(update_fields=['current_version'])
            for name in label_names:
                DocumentLabel.objects.get_or_create(document=doc, normalized=normalize(name), defaults={'name': name})
            Job.objects.create(version=version, expected_revision=doc.revision)
            org.storage_used += size
            org.save(update_fields=['storage_used'])
            from .storage import publish
            publish(key,path)
            audit(org.id, user, 'document.upload', doc.id)
            return doc
    except Exception:
        path.unlink(missing_ok=True)
        raise


@transaction.atomic
def change_grant(user, organization_id, document_id, target_user_id, actions, effect='allow', revoke=False):
    Organization.objects.select_for_update().get(pk=organization_id)
    doc = require_document(user, organization_id, document_id, 'document.share')
    target = Membership.objects.filter(organization_id=organization_id, user_id=target_user_id, active=True, user__is_active=True).first()
    if not target or effect not in {'allow', 'deny'}:
        raise ValidationError('عضو یا نوع دسترسی نامعتبر است.')
    actions = set(actions)
    if 'document.query' in actions:
        actions.update(QUERY_DEPENDENCIES)
    if not actions or not actions <= DOCUMENT_ACTIONS - {'document.upload'}:
        raise ValidationError('مجوز نامعتبر است.')
    if not revoke and (not all(can(user, doc, action) for action in actions)
                       or not actions <= set(target.role.capabilities)):
        raise ValidationError('اعطای مجوز فراتر از اختیار شما یا نقش گیرنده مجاز نیست.')
    for action in actions:
        if revoke:
            Grant.objects.filter(document=doc, user_id=target_user_id, action=action, effect=effect).delete()
        else:
            Grant.objects.get_or_create(document=doc, user_id=target_user_id, action=action, effect=effect)
    org = doc.organization
    org.policy_revision += 1
    org.save(update_fields=['policy_revision'])
    audit(org.id, user, 'grant.revoke' if revoke else 'grant.create', doc.id)


@transaction.atomic
def change_grants_bulk(user, organization_id, document_id, target_ids, actions, effect='allow', revoke=False):
    try:
        identifiers=list(dict.fromkeys(int(value) for value in target_ids))
    except (TypeError,ValueError):
        raise ValidationError('اعضای انتخاب‌شده معتبر نیستند.') from None
    if not identifiers or len(identifiers)>100:
        raise ValidationError('بین یک تا صد عضو انتخاب کنید.')
    for identifier in identifiers:
        change_grant(user,organization_id,document_id,identifier,actions,effect,revoke)
    return len(identifiers)


@transaction.atomic
def trash(user, organization_id, document_id):
    Organization.objects.select_for_update().get(pk=organization_id)
    doc = require_document(user, organization_id, document_id, 'document.delete')
    doc = Document.objects.select_for_update().get(pk=doc.pk)
    doc.lifecycle, doc.trashed_at = 'TRASHED', timezone.now()
    doc.revision += 1
    doc.save(update_fields=['lifecycle', 'trashed_at', 'revision'])
    Job.objects.filter(version__document=doc).exclude(status='DONE').update(status='CANCELLED')
    org = doc.organization
    org.policy_revision += 1
    org.save(update_fields=['policy_revision'])
    audit(org.id, user, 'document.trash', doc.id)


@transaction.atomic
def restore(user, organization_id, document_id):
    Organization.objects.select_for_update().get(pk=organization_id)
    doc = require_document(user, organization_id, document_id, 'document.restore')
    doc = Document.objects.select_for_update().get(pk=doc.pk)
    if not doc.trashed_at or timezone.now() - doc.trashed_at >= timedelta(days=30):
        raise ValidationError('مهلت بازیابی به پایان رسیده است.')
    from .storage import exists
    if not doc.current_version or not exists(doc.current_version.storage_key):
        raise ValidationError('اصل فایل برای بازیابی در دسترس نیست.')
    doc.lifecycle, doc.publication, doc.processing = 'ACTIVE', 'DRAFT', 'QUARANTINED'
    doc.trashed_at = None
    doc.revision += 1
    doc.save()
    doc.grants.all().delete()
    Job.objects.create(version=doc.current_version, expected_revision=doc.revision)
    org = doc.organization
    org.policy_revision += 1
    org.save(update_fields=['policy_revision'])
    audit(org.id, user, 'document.restore', doc.id)
