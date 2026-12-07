from app.retrieval.fields import VectorField
"""Persistent contracts for the remaining product modules."""
import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class MFADevice(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    encrypted_secret = models.TextField()
    confirmed = models.BooleanField(default=False)
    last_counter = models.BigIntegerField(default=-1)


class ExternalIdentity(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    issuer = models.URLField(max_length=500)
    subject = models.CharField(max_length=255)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['issuer', 'subject'], name='external_identity_unique')]


class RecoveryCode(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    digest = models.CharField(max_length=64, unique=True)
    used_at = models.DateTimeField(null=True)


class AccountSession(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    session_key = models.CharField(max_length=40, unique=True)
    device = models.CharField(max_length=200)
    created_at = models.DateTimeField(default=timezone.now)
    last_seen = models.DateTimeField(default=timezone.now)
    revoked_at = models.DateTimeField(null=True)


class Challenge(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session_digest = models.CharField(max_length=64, db_index=True)
    image = models.BinaryField(default=bytes)
    audio = models.BinaryField(default=bytes)
    action = models.CharField(max_length=40)
    answer_digest = models.CharField(max_length=64)
    expires_at = models.DateTimeField(db_index=True)
    consumed_at = models.DateTimeField(null=True)


class Invitation(models.Model):
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    email = models.EmailField()
    role = models.ForeignKey('core.Role', on_delete=models.PROTECT)
    digest = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    accepted_at = models.DateTimeField(null=True)


class Team(models.Model):
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    name = models.CharField(max_length=120)
    users = models.ManyToManyField(settings.AUTH_USER_MODEL)


class Folder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    name = models.CharField(max_length=160)
    parent = models.ForeignKey('self', null=True, blank=True, on_delete=models.PROTECT)


class ScopedGrant(models.Model):
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    document = models.ForeignKey('core.Document', null=True, on_delete=models.CASCADE)
    folder = models.ForeignKey(Folder, null=True, on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.CASCADE)
    team = models.ForeignKey(Team, null=True, on_delete=models.CASCADE)
    action = models.CharField(max_length=80)
    effect = models.CharField(max_length=5, choices=[('allow', 'allow'), ('deny', 'deny')])
    expires_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=(models.Q(document__isnull=False, folder__isnull=True) | models.Q(document__isnull=True, folder__isnull=False)), name='grant_one_resource'),
            models.CheckConstraint(condition=(models.Q(user__isnull=False, team__isnull=True) | models.Q(user__isnull=True, team__isnull=False)), name='grant_one_subject'),
        ]


class WorkflowDefinition(models.Model):
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    name = models.CharField(max_length=120)
    version = models.PositiveIntegerField()
    definition = models.JSONField()
    published = models.BooleanField(default=False)
    retired = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'name', 'version'], name='workflow_version_unique')]


class WorkflowInstance(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    definition = models.ForeignKey(WorkflowDefinition, on_delete=models.PROTECT)
    document = models.ForeignKey('core.Document', on_delete=models.PROTECT)
    state = models.CharField(max_length=40)
    revision = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)


class WorkflowTransition(models.Model):
    instance = models.ForeignKey(WorkflowInstance, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    from_state = models.CharField(max_length=40)
    to_state = models.CharField(max_length=40)
    reason = models.CharField(max_length=1000)
    values = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)


class GraphEntity(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    kind = models.CharField(max_length=40)


class EntityFact(models.Model):
    entity = models.ForeignKey(GraphEntity, on_delete=models.CASCADE, related_name='facts')
    source = models.ForeignKey('core.Chunk', on_delete=models.CASCADE)
    key = models.CharField(max_length=80)
    value = models.CharField(max_length=1000)


class GraphEdge(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    source_document = models.ForeignKey('core.Document', on_delete=models.CASCADE, related_name='outgoing_edges')
    target_document = models.ForeignKey('core.Document', on_delete=models.CASCADE, related_name='incoming_edges')
    evidence = models.ManyToManyField('core.Chunk')
    kind = models.CharField(max_length=40)
    status = models.CharField(max_length=20, default='PROPOSED')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)


class Plan(models.Model):
    name = models.CharField(max_length=120)
    currency = models.CharField(max_length=3)
    monthly_minor = models.PositiveBigIntegerField()
    entitlements = models.JSONField(default=dict)
    active = models.BooleanField(default=False)


class Subscription(models.Model):
    organization = models.OneToOneField('core.Organization', on_delete=models.PROTECT)
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT)
    expires_at = models.DateTimeField()
    active = models.BooleanField(default=True)


class Budget(models.Model):
    organization = models.OneToOneField('core.Organization', on_delete=models.PROTECT)
    limit_minor = models.PositiveBigIntegerField(default=0)
    reserved_minor = models.PositiveBigIntegerField(default=0)
    spent_minor = models.PositiveBigIntegerField(default=0)
    currency = models.CharField(max_length=3, default='IRR')
    period_start = models.DateField(null=True, blank=True)


class BudgetPeriod(models.Model):
    """Immutable closing snapshot; charges belong to their settlement month."""
    organization = models.ForeignKey('core.Organization', on_delete=models.PROTECT)
    period_start = models.DateField()
    limit_minor = models.PositiveBigIntegerField()
    spent_minor = models.PositiveBigIntegerField()
    reserved_minor = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3)
    closed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'period_start'], name='unique_budget_month')]


class Reservation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.PROTECT)
    key = models.CharField(max_length=160)
    amount_minor = models.PositiveBigIntegerField()
    status = models.CharField(max_length=20, default='RESERVED')
    pricing_snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'key'], name='reservation_idempotency')]


class LedgerEntry(models.Model):
    organization = models.ForeignKey('core.Organization', on_delete=models.PROTECT)
    key = models.CharField(max_length=160)
    kind = models.CharField(max_length=30)
    amount_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    reference = models.CharField(max_length=160)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['organization', 'key'], name='ledger_idempotency')]


class Invoice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.PROTECT)
    amount_minor = models.PositiveBigIntegerField()
    currency = models.CharField(max_length=3)
    description = models.CharField(max_length=500)
    status = models.CharField(max_length=20, default='ISSUED')
    created_at = models.DateTimeField(default=timezone.now)


class Report(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    name = models.CharField(max_length=150)
    format = models.CharField(max_length=10)
    columns = models.JSONField(default=list)
    status = models.CharField(max_length=20, default='PENDING')
    async_requested = models.BooleanField(default=False)
    attempts = models.PositiveIntegerField(default=0)
    fence = models.UUIDField(default=uuid.uuid4)
    lease_until = models.DateTimeField(null=True)
    storage_key = models.CharField(max_length=300, blank=True)
    dependencies = models.ManyToManyField('core.Version')
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(default=timezone.now)


class ReportSchedule(models.Model):
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    name = models.CharField(max_length=150)
    format = models.CharField(max_length=10)
    columns = models.JSONField(default=list)
    interval_hours = models.PositiveIntegerField(default=24)
    next_run = models.DateTimeField()
    active = models.BooleanField(default=True)


class Comment(models.Model):
    document = models.ForeignKey('core.Document', on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    text = models.CharField(max_length=4000)
    created_at = models.DateTimeField(default=timezone.now)


class Favorite(models.Model):
    document = models.ForeignKey('core.Document', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['document', 'user'], name='favorite_unique')]


class Notification(models.Model):
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    document = models.ForeignKey('core.Document', null=True, on_delete=models.CASCADE)
    text = models.CharField(max_length=500)
    read_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(default=timezone.now)


class Ticket(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey('core.Organization', on_delete=models.CASCADE)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    subject = models.CharField(max_length=150)
    body = models.TextField(max_length=5000)
    status = models.CharField(max_length=20, default='OPEN')
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name='assigned_tickets')
    due_at = models.DateTimeField(null=True,blank=True)
    updated_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(default=timezone.now)


class Outbox(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.OneToOneField('core.Job', on_delete=models.CASCADE)
    delivered_at = models.DateTimeField(null=True)
    attempts = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(default=timezone.now)


class DeletionRecord(models.Model):
    document_id = models.UUIDField(primary_key=True)
    organization = models.ForeignKey('core.Organization', on_delete=models.PROTECT)
    keys = models.JSONField(default=list)
    completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=timezone.now)


class ExtractionRevision(models.Model):
    version = models.ForeignKey('core.Version', on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    previous_chunks = models.JSONField()
    created_at = models.DateTimeField(default=timezone.now)
class PlatformSupervisor(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    active = models.BooleanField(default=True)
    granted_at = models.DateTimeField(default=timezone.now)


class PlatformAuditEvent(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=80)
    target = models.CharField(max_length=100)
    reason = models.CharField(max_length=300)
    created_at = models.DateTimeField(default=timezone.now)



class UserTombstone(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    deleted_at = models.DateTimeField(default=timezone.now)


class ServiceHeartbeat(models.Model):
    name = models.CharField(max_length=40, primary_key=True)
    last_seen = models.DateTimeField(default=timezone.now)


class TicketReply(models.Model):
    ticket = models.ForeignKey(Ticket, on_delete=models.CASCADE, related_name="replies")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    text = models.TextField(max_length=5000)
    created_at = models.DateTimeField(default=timezone.now)


class ChunkEmbedding(models.Model):
    chunk = models.ForeignKey('core.Chunk',on_delete=models.CASCADE,related_name='embeddings')
    model = models.CharField(max_length=160,db_index=True)
    vector = VectorField()
    content_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(default=timezone.now)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['chunk','model'],name='unique_chunk_embedding_model')]
