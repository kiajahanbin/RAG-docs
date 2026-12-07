from django.db import migrations


def install(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute("""
    CREATE FUNCTION danasand_tenant() RETURNS uuid LANGUAGE sql STABLE AS $$
      SELECT nullif(current_setting('app.tenant_id', true), '')::uuid
    $$;
    CREATE FUNCTION danasand_user() RETURNS bigint LANGUAGE sql STABLE AS $$
      SELECT nullif(current_setting('app.user_id', true), '')::bigint
    $$;
    CREATE FUNCTION danasand_document_access(doc uuid, tenant uuid, owner_id bigint,
        classification integer, lifecycle text, folder uuid, action text)
      RETURNS boolean LANGUAGE sql STABLE AS $$
      WITH RECURSIVE folders AS (
        SELECT id, parent_id FROM core_folder WHERE id=folder AND organization_id=tenant
        UNION
        SELECT f.id, f.parent_id FROM core_folder f JOIN folders p ON p.parent_id=f.id
          WHERE f.organization_id=tenant
      ), applicable AS (
        SELECT g.action, g.effect FROM core_grant g
          WHERE g.document_id=doc AND g.user_id=danasand_user()
          AND (g.expires_at IS NULL OR g.expires_at > now())
        UNION ALL
        SELECT g.action,g.effect FROM core_scopedgrant g
          WHERE g.organization_id=tenant
          AND (g.document_id=doc OR g.folder_id IN (SELECT id FROM folders))
          AND (g.user_id=danasand_user() OR g.team_id IN (
            SELECT tu.team_id FROM core_team_users tu JOIN core_team t ON tu.team_id=t.id
              WHERE tu.user_id=danasand_user() AND t.organization_id=tenant))
          AND (g.expires_at IS NULL OR g.expires_at > now())
      ), required AS (
        SELECT unnest(CASE WHEN action='document.query'
          THEN ARRAY['document.query','document.view_metadata','document.view_evidence']
          ELSE ARRAY[action] END) AS permission
      )
      SELECT tenant=danasand_tenant()
        AND (lifecycle='ACTIVE' OR (lifecycle='TRASHED' AND action IN ('document.restore','document.purge')))
        AND EXISTS (SELECT 1 FROM core_membership m JOIN auth_user u ON u.id=m.user_id
          JOIN core_organization o ON o.id=m.organization_id JOIN core_role r ON r.id=m.role_id
          WHERE m.user_id=danasand_user() AND m.organization_id=tenant AND r.organization_id=tenant
            AND m.active AND u.is_active AND o.active AND m.clearance >= classification
            AND NOT EXISTS (SELECT 1 FROM required WHERE NOT r.capabilities ? required.permission))
        AND NOT EXISTS (SELECT 1 FROM required r WHERE
          EXISTS (SELECT 1 FROM applicable a WHERE a.action=r.permission AND a.effect='deny')
          OR (owner_id <> danasand_user() AND NOT EXISTS (
            SELECT 1 FROM applicable a WHERE a.action=r.permission AND a.effect='allow')))
    $$;
    """)
    schema_editor.execute("""
    ALTER TABLE core_document ENABLE ROW LEVEL SECURITY;
    ALTER TABLE core_document FORCE ROW LEVEL SECURITY;
    CREATE POLICY document_read ON core_document FOR SELECT USING (
      danasand_document_access(id,organization_id,owner_id,classification,lifecycle,folder_id,
        coalesce(nullif(current_setting('app.action',true),''),'document.view_metadata')));
    CREATE POLICY document_insert ON core_document FOR INSERT WITH CHECK (
      organization_id=danasand_tenant() AND owner_id=danasand_user()
      AND EXISTS (SELECT 1 FROM core_membership m JOIN core_role r ON r.id=m.role_id
        JOIN auth_user u ON u.id=m.user_id JOIN core_organization o ON o.id=m.organization_id
        WHERE m.user_id=danasand_user() AND m.organization_id=core_document.organization_id
        AND r.organization_id=m.organization_id AND m.active AND u.is_active AND o.active
        AND r.capabilities ? 'document.upload'));
    CREATE POLICY document_update ON core_document FOR UPDATE USING (
      danasand_document_access(id,organization_id,owner_id,classification,lifecycle,folder_id,
        coalesce(nullif(current_setting('app.action',true),''),'document.update_metadata')))
      WITH CHECK (organization_id=danasand_tenant());
    CREATE POLICY document_delete ON core_document FOR DELETE USING (
      danasand_document_access(id,organization_id,owner_id,classification,lifecycle,folder_id,'document.purge'));
    """)
    # Table-local tenant guards avoid recursive policy evaluation for ACL lookups.
    for model in ('role', 'team', 'folder', 'scopedgrant', 'workflowdefinition', 'graphentity',
                  'graphedge', 'subscription', 'budget', 'reservation', 'ledgerentry', 'invoice',
                  'report', 'reportschedule', 'notification', 'ticket', 'invitation', 'deletionrecord', 'auditevent'):
        table = 'core_' + model
        schema_editor.execute(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        schema_editor.execute(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        schema_editor.execute(f'CREATE POLICY tenant_isolation ON {table} USING (organization_id=danasand_tenant()) WITH CHECK (organization_id=danasand_tenant())')
    schema_editor.execute("""
    ALTER TABLE core_version ENABLE ROW LEVEL SECURITY;
    ALTER TABLE core_version FORCE ROW LEVEL SECURITY;
    CREATE POLICY version_isolation ON core_version USING (
      EXISTS (SELECT 1 FROM core_document d WHERE d.id=core_version.document_id));
    ALTER TABLE core_chunk ENABLE ROW LEVEL SECURITY;
    ALTER TABLE core_chunk FORCE ROW LEVEL SECURITY;
    CREATE POLICY chunk_isolation ON core_chunk USING (
      EXISTS (SELECT 1 FROM core_version v JOIN core_document d ON d.id=v.document_id
       WHERE v.id=core_chunk.version_id AND danasand_document_access(d.id,d.organization_id,
         d.owner_id,d.classification,d.lifecycle,d.folder_id,
         CASE WHEN current_setting('app.action',true) IN ('document.query','document.view_evidence','document.read')
           THEN current_setting('app.action',true) ELSE 'document.read' END)));
    """)


def uninstall(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute('DROP FUNCTION IF EXISTS danasand_document_access(uuid,uuid,bigint,integer,text,uuid,text) CASCADE')
    schema_editor.execute('DROP FUNCTION IF EXISTS danasand_tenant() CASCADE')
    schema_editor.execute('DROP FUNCTION IF EXISTS danasand_user() CASCADE')
    for table in ('document', 'version', 'chunk', 'role', 'team', 'folder', 'scopedgrant',
                  'workflowdefinition', 'graphentity', 'graphedge', 'subscription', 'budget',
                  'reservation', 'ledgerentry', 'invoice', 'report', 'reportschedule',
                  'notification', 'ticket', 'invitation', 'deletionrecord', 'auditevent'):
        schema_editor.execute(f'ALTER TABLE core_{table} DISABLE ROW LEVEL SECURITY')


class Migration(migrations.Migration):
    dependencies = [('core', '0002_challenge_plan_document_pending_version_and_more')]
    operations = [migrations.RunPython(install, uninstall)]
