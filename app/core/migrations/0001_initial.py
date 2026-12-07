# Initial snapshot; verify with Django makemigrations --check before deployment.
import uuid
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models
from django.utils import timezone

class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.CreateModel(
            name='Organization',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('name', models.CharField(max_length=160)),
                ('active', models.BooleanField(default=True)),
                ('policy_revision', models.PositiveBigIntegerField(default=1)),
                ('external_ai_classifications', models.JSONField(default=list)),
                ('storage_limit', models.PositiveBigIntegerField(default=1024 * 1024 * 1024)),
                ('storage_used', models.PositiveBigIntegerField(default=0)),
            ],
        ),
        migrations.CreateModel(
            name='Role',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('organization', models.ForeignKey('core.organization', on_delete=models.CASCADE)),
                ('name', models.CharField(max_length=80)),
                ('capabilities', models.JSONField(default=list)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=['organization', 'name'], name='unique_org_role')]},
        ),
        migrations.CreateModel(
            name='Membership',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('organization', models.ForeignKey('core.organization', on_delete=models.CASCADE)),
                ('user', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)),
                ('role', models.ForeignKey('core.role', on_delete=models.PROTECT)),
                ('active', models.BooleanField(default=True)),
                ('is_owner', models.BooleanField(default=False)),
                ('clearance', models.PositiveSmallIntegerField(default=0)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=['organization', 'user'], name='unique_org_member')]},
        ),
        migrations.CreateModel(
            name='Document',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('organization', models.ForeignKey('core.organization', on_delete=models.PROTECT)),
                ('owner', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)),
                ('title', models.CharField(max_length=250)),
                ('description', models.TextField(blank=True, max_length=2000)),
                ('classification', models.PositiveSmallIntegerField(default=0)),
                ('lifecycle', models.CharField(max_length=20, default='ACTIVE')),
                ('publication', models.CharField(max_length=20, default='DRAFT')),
                ('processing', models.CharField(max_length=24, default='QUARANTINED')),
                ('revision', models.PositiveBigIntegerField(default=1)),
                ('trashed_at', models.DateTimeField(null=True, blank=True)),
                ('retention_hold', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(default=timezone.now)),
            ],
        ),
        migrations.CreateModel(
            name='Version',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('document', models.ForeignKey('core.document', on_delete=models.CASCADE, related_name='versions')),
                ('number', models.PositiveIntegerField(default=1)),
                ('original_name', models.CharField(max_length=250)),
                ('storage_key', models.CharField(max_length=300, unique=True)),
                ('sha256', models.CharField(max_length=64)),
                ('size', models.PositiveBigIntegerField()),
                ('media_type', models.CharField(max_length=120)),
                ('scan_status', models.CharField(max_length=30, default='PENDING')),
                ('created_at', models.DateTimeField(default=timezone.now)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=['document', 'number'], name='unique_document_version')]},
        ),
        migrations.CreateModel(
            name='Grant',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('document', models.ForeignKey('core.document', on_delete=models.CASCADE, related_name='grants')),
                ('user', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)),
                ('action', models.CharField(max_length=80)),
                ('effect', models.CharField(max_length=5, choices=[('allow', 'allow'), ('deny', 'deny')])),
                ('expires_at', models.DateTimeField(null=True, blank=True)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=['document', 'user', 'action', 'effect'], name='unique_object_grant')]},
        ),
        migrations.CreateModel(
            name='Chunk',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('version', models.ForeignKey('core.version', on_delete=models.CASCADE, related_name='chunks')),
                ('ordinal', models.PositiveIntegerField()),
                ('locator', models.CharField(max_length=100)),
                ('text', models.TextField()),
                ('normalized', models.TextField()),
                ('source_kind', models.CharField(max_length=20, default='original')),
                ('start_offset', models.PositiveIntegerField(default=0)),
                ('end_offset', models.PositiveIntegerField(default=0)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=['version', 'ordinal'], name='unique_version_chunk')]},
        ),
        migrations.CreateModel(
            name='DocumentLabel',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('document', models.ForeignKey('core.document', on_delete=models.CASCADE, related_name='labels')),
                ('name', models.CharField(max_length=80)),
                ('normalized', models.CharField(max_length=80)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=['document', 'normalized'], name='unique_document_label')]},
        ),
        migrations.CreateModel(
            name='Job',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('version', models.ForeignKey('core.version', on_delete=models.CASCADE)),
                ('expected_revision', models.PositiveBigIntegerField()),
                ('status', models.CharField(max_length=24, default='PENDING')),
                ('error_code', models.CharField(max_length=60, blank=True)),
                ('attempts', models.PositiveIntegerField(default=0)),
                ('fence', models.UUIDField(default=uuid.uuid4)),
                ('created_at', models.DateTimeField(default=timezone.now)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=['version', 'expected_revision'], name='unique_version_job_revision')]},
        ),
        migrations.CreateModel(
            name='Conversation',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('organization', models.ForeignKey('core.organization', on_delete=models.CASCADE)),
                ('owner', models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)),
                ('created_at', models.DateTimeField(default=timezone.now)),
            ],
        ),
        migrations.CreateModel(
            name='Message',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('conversation', models.ForeignKey('core.conversation', on_delete=models.CASCADE, related_name='messages')),
                ('question', models.TextField()),
                ('answer', models.TextField(blank=True)),
                ('status', models.CharField(max_length=24, default='PENDING')),
                ('dependencies', models.ManyToManyField('core.version')),
                ('citations', models.JSONField(default=list)),
                ('created_at', models.DateTimeField(default=timezone.now)),
            ],
        ),
        migrations.CreateModel(
            name='AIRequestAttempt',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('message', models.ForeignKey('core.message', on_delete=models.CASCADE, null=True)),
                ('model', models.CharField(max_length=160)),
                ('status', models.CharField(max_length=24, default='PENDING')),
                ('usage', models.JSONField(default=dict)),
                ('provider_request_id', models.CharField(max_length=200, blank=True)),
                ('error_code', models.CharField(max_length=60, blank=True)),
                ('created_at', models.DateTimeField(default=timezone.now)),
            ],
        ),
        migrations.CreateModel(
            name='ProviderCapability',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('model', models.CharField(max_length=160)),
                ('role', models.CharField(max_length=30)),
                ('verified_at', models.DateTimeField(default=timezone.now)),
                ('details', models.JSONField(default=dict)),
            ],
            options={'constraints': [models.UniqueConstraint(fields=['model', 'role'], name='unique_model_role')]},
        ),
        migrations.CreateModel(
            name='AuditEvent',
            fields=[
                ('id', models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
                ('organization', models.ForeignKey('core.organization', on_delete=models.PROTECT)),
                ('actor_id', models.PositiveBigIntegerField(null=True)),
                ('action', models.CharField(max_length=100)),
                ('resource_id', models.CharField(max_length=80, blank=True)),
                ('created_at', models.DateTimeField(default=timezone.now)),
            ],
        ),
        migrations.CreateModel(
            name='LoginThrottle',
            fields=[
                ('key', models.CharField(max_length=64, primary_key=True, serialize=False)),
                ('failures', models.PositiveIntegerField(default=0)),
                ('window_start', models.DateTimeField(default=timezone.now)),
            ],
        ),
        migrations.AddField(model_name='document', name='current_version', field=models.ForeignKey('core.version', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')),
    ]
