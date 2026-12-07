from django.db import migrations

SQL = """
CREATE FUNCTION danasand_dependency_count(kind text, resource uuid) RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public,pg_temp AS $$
 SELECT CASE
 WHEN kind='message' AND EXISTS(
 SELECT 1 FROM core_message m JOIN core_conversation c ON c.id=m.conversation_id
 WHERE m.id=resource AND c.owner_id=danasand_user() AND c.organization_id=danasand_tenant()
 AND danasand_scope(c.organization_id))
 THEN (SELECT count(*) FROM core_message_dependencies WHERE message_id=resource)
 WHEN kind='report' AND EXISTS(
 SELECT 1 FROM core_report r WHERE r.id=resource AND r.owner_id=danasand_user()
 AND r.organization_id=danasand_tenant() AND danasand_scope(r.organization_id))
 THEN (SELECT count(*) FROM core_report_dependencies WHERE report_id=resource)
 ELSE -1 END
$$;
REVOKE ALL ON FUNCTION danasand_dependency_count(text,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION danasand_dependency_count(text,uuid) TO danasand_runtime,danasand_worker;
"""
def install(apps,schema_editor):
    if schema_editor.connection.vendor=='postgresql':
        schema_editor.execute(SQL)
class Migration(migrations.Migration):
    dependencies=[('core','0016_invitation_rls_bridge')]
    operations=[migrations.RunPython(install,migrations.RunPython.noop)]
