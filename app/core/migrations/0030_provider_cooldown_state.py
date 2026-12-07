import uuid
from django.db import migrations, models
import django.db.models.deletion


def secure(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
        ALTER TABLE core_providercooldownstate ENABLE ROW LEVEL SECURITY;
        ALTER TABLE core_providercooldownstate FORCE ROW LEVEL SECURITY;
        CREATE POLICY tenant_isolation ON core_providercooldownstate
        USING (current_user='danasand_worker' OR danasand_scope(organization_id))
        WITH CHECK (current_user='danasand_worker' OR danasand_scope(organization_id));
        DO $$ BEGIN
          IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='danasand_runtime') THEN
            GRANT SELECT,INSERT,UPDATE ON core_providercooldownstate TO danasand_runtime;
          END IF;
          IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='danasand_worker') THEN
            GRANT SELECT,INSERT,UPDATE ON core_providercooldownstate TO danasand_worker;
          END IF;
        END $$;
    """)


class Migration(migrations.Migration):
    dependencies = [('core','0029_monthly_budget_periods')]
    operations = [
        migrations.CreateModel(name='ProviderCooldownState', fields=[
            ('id',models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False,serialize=False)),
            ('model',models.CharField(max_length=160)),
            ('retry_after',models.DateTimeField()),
            ('organization',models.ForeignKey(to='core.organization',on_delete=django.db.models.deletion.CASCADE)),
        ], options={'constraints':[models.UniqueConstraint(fields=('organization','model'),name='unique_org_model_cooldown')]}),
        migrations.RunPython(secure,migrations.RunPython.noop),
    ]
