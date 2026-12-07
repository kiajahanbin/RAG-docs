import uuid
from app.providers.models import AIConnection, AIConnectionState
from django.conf import settings
from django.db import models
from django.utils import timezone


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    active = models.BooleanField(default=True)
    policy_revision = models.PositiveBigIntegerField(default=1)
    external_ai_classifications = models.JSONField(default=list, blank=True)
    storage_limit = models.PositiveBigIntegerField(default=1024 * 1024 * 1024)
    storage_used = models.PositiveBigIntegerField(default=0)
    contact_email = models.EmailField(blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    ai_monthly_limit = models.PositiveIntegerField(default=1000)


class Role(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    name = models.CharField(max_length=80)
    capabilities = models.JSONField(default=list, blank=True)
    organization_documents = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'name'], name='unique_org_role')]


class Membership(models.Model):
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    role = models.ForeignKey(Role, on_delete=models.PROTECT)
    active = models.BooleanField(default=True)
    is_owner = models.BooleanField(default=False)
    clearance = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'user'], name='unique_org_member')]


class Document(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    title = models.CharField(max_length=250)
    description = models.TextField(blank=True, max_length=2000)
    classification = models.PositiveSmallIntegerField(default=0)
    lifecycle = models.CharField(max_length=20, default='ACTIVE')
    publication = models.CharField(max_length=20, default='DRAFT')
    processing = models.CharField(max_length=24, default='QUARANTINED')
    revision = models.PositiveBigIntegerField(default=1)
    metadata_revision = models.PositiveBigIntegerField(default=1)
    folder = models.ForeignKey('core.Folder', null=True, blank=True, on_delete=models.PROTECT)
    pending_version = models.ForeignKey('Version', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    current_version = models.ForeignKey('Version', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    trashed_at = models.DateTimeField(null=True, blank=True)
    retention_hold = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)


class Version(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='versions')
    number = models.PositiveIntegerField(default=1)
    original_name = models.CharField(max_length=250)
    storage_key = models.CharField(max_length=300, unique=True)
    sha256 = models.CharField(max_length=64)
    size = models.PositiveBigIntegerField()
    media_type = models.CharField(max_length=120)
    scan_status = models.CharField(max_length=30, default='PENDING')
    extraction_stats = models.JSONField(default=dict,blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['document', 'number'], name='unique_document_version')]


class Grant(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='grants')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    action = models.CharField(max_length=80)
    effect = models.CharField(max_length=5, choices=[('allow', 'allow'), ('deny', 'deny')])
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['document', 'user', 'action', 'effect'], name='unique_object_grant')]


class Chunk(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(Version, on_delete=models.CASCADE, related_name='chunks')
    ordinal = models.PositiveIntegerField()
    locator = models.CharField(max_length=100)
    text = models.TextField()
    normalized = models.TextField()
    source_kind = models.CharField(max_length=20, default='original')
    start_offset = models.PositiveIntegerField(default=0)
    end_offset = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['version', 'ordinal'], name='unique_version_chunk')]


class DocumentLabel(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='labels')
    name = models.CharField(max_length=80)
    normalized = models.CharField(max_length=80)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['document', 'normalized'], name='unique_document_label')]


class Job(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(Version, on_delete=models.CASCADE)
    expected_revision = models.PositiveBigIntegerField()
    status = models.CharField(max_length=24, default='PENDING')
    error_code = models.CharField(max_length=60, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    lease_until = models.DateTimeField(null=True)
    fence = models.UUIDField(default=uuid.uuid4)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['version', 'expected_revision'], name='unique_version_job_revision')]


class Conversation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=160,blank=True)
    archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)


class Message(models.Model):
    queue_state = models.CharField(max_length=16, blank=True, db_index=True)
    queue_payload = models.JSONField(default=dict)
    queue_started_at = models.DateTimeField(null=True, blank=True)
    submission_key = models.UUIDField(null=True, blank=True, unique=True)
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
    question = models.TextField()
    answer = models.TextField(blank=True)
    status = models.CharField(max_length=24, default='PENDING')
    dependencies = models.ManyToManyField(Version)
    citations = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now)


class AIRequestAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    message = models.ForeignKey(Message, on_delete=models.CASCADE, null=True)
    model = models.CharField(max_length=160)
    status = models.CharField(max_length=24, default='PENDING')
    usage = models.JSONField(default=dict)
    diagnostics = models.JSONField(default=dict)
    provider_request_id = models.CharField(max_length=200, blank=True)
    error_code = models.CharField(max_length=60, blank=True)
    retry_after = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)


class ProviderCooldownState(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    model = models.CharField(max_length=160)
    retry_after = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'model'], name='unique_org_model_cooldown')]


class ProviderCapability(models.Model):
    model = models.CharField(max_length=160)
    role = models.CharField(max_length=30)
    verified_at = models.DateTimeField(default=timezone.now)
    details = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['model', 'role'], name='unique_model_role')]


class AuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT)
    actor_id = models.PositiveBigIntegerField(null=True)
    action = models.CharField(max_length=100)
    resource_id = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(default=timezone.now)


class LoginThrottle(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    failures = models.PositiveIntegerField(default=0)
    window_start = models.DateTimeField(default=timezone.now)


from .extended_models import *  # noqa: E402,F403 — register models in the same Django app
