from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0027_supervisor_budget_grants')]
    operations = [migrations.AddField(model_name='reservation',name='pricing_snapshot',
        field=models.JSONField(default=dict)), migrations.RunSQL(
        """DO $$ BEGIN
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='danasand_runtime') THEN
          GRANT SELECT,INSERT,UPDATE ON core_reservation TO danasand_runtime;
          GRANT INSERT ON core_ledgerentry TO danasand_runtime;
          GRANT USAGE ON SEQUENCE core_ledgerentry_id_seq TO danasand_runtime;
        END IF;
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='danasand_worker') THEN
          GRANT SELECT,UPDATE ON core_budget TO danasand_worker;
          GRANT SELECT,INSERT,UPDATE ON core_reservation TO danasand_worker;
          GRANT SELECT,INSERT ON core_ledgerentry TO danasand_worker;
          GRANT USAGE ON SEQUENCE core_ledgerentry_id_seq TO danasand_worker;
        END IF;
        END $$;""",
        """DO $$ BEGIN
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='danasand_runtime') THEN
          REVOKE SELECT,INSERT,UPDATE ON core_reservation FROM danasand_runtime;
          REVOKE INSERT ON core_ledgerentry FROM danasand_runtime;
          REVOKE USAGE ON SEQUENCE core_ledgerentry_id_seq FROM danasand_runtime;
        END IF;
        IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname='danasand_worker') THEN
          REVOKE SELECT,UPDATE ON core_budget FROM danasand_worker;
          REVOKE SELECT,INSERT,UPDATE ON core_reservation FROM danasand_worker;
          REVOKE SELECT,INSERT ON core_ledgerentry FROM danasand_worker;
          REVOKE USAGE ON SEQUENCE core_ledgerentry_id_seq FROM danasand_worker;
        END IF;
        END $$;""")]
