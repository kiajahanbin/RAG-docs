from django.db import migrations

class Migration(migrations.Migration):
    dependencies=[('core','0026_pgvector')]
    operations=[migrations.RunSQL(
        """DO $$ BEGIN
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='danasand_runtime') THEN
          GRANT SELECT,INSERT,UPDATE ON core_budget TO danasand_runtime;
          GRANT SELECT ON core_ledgerentry TO danasand_runtime;
          GRANT USAGE ON SEQUENCE core_budget_id_seq TO danasand_runtime;
        END IF;
        END $$;""",
        """DO $$ BEGIN
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='danasand_runtime') THEN
          REVOKE SELECT,INSERT,UPDATE ON core_budget FROM danasand_runtime;
          REVOKE SELECT ON core_ledgerentry FROM danasand_runtime;
          REVOKE USAGE ON SEQUENCE core_budget_id_seq FROM danasand_runtime;
        END IF;
        END $$;""")]
