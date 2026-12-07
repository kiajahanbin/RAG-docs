from django.db import migrations


def install(apps,schema_editor):
    if schema_editor.connection.vendor!='postgresql':
        return
    run=schema_editor.execute
    run("""CREATE OR REPLACE FUNCTION danasand_platform() RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public,pg_temp AS $$
      SELECT EXISTS(SELECT 1 FROM core_platformsupervisor p JOIN auth_user u ON u.id=p.user_id
      WHERE p.user_id=danasand_user() AND p.active AND u.is_active
        AND current_setting('app.platform',true)='1')
    $$;
    CREATE OR REPLACE FUNCTION danasand_scope(org uuid) RETURNS boolean
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path=public,pg_temp AS $$
      SELECT danasand_platform() OR (org=danasand_tenant() AND EXISTS(
      SELECT 1 FROM core_membership m JOIN auth_user u ON u.id=m.user_id
      JOIN core_organization o ON o.id=m.organization_id
      WHERE m.organization_id=org AND m.user_id=danasand_user() AND m.active AND u.is_active AND o.active))
    $$;
    ALTER FUNCTION danasand_document_access(uuid,uuid,bigint,integer,text,uuid,text) SECURITY DEFINER;
    ALTER FUNCTION danasand_document_access(uuid,uuid,bigint,integer,text,uuid,text) SET search_path=public,pg_temp;
    """)
    # Worker is a separately authenticated trusted pipeline, never a role granted to web.
    worker="current_user='danasand_worker'"
    direct=['role','team','folder','scopedgrant','workflowdefinition','graphentity','graphedge',
        'subscription','budget','reservation','ledgerentry','invoice','report','reportschedule',
        'notification','ticket','invitation','deletionrecord','auditevent','conversation']
    for name in direct:
        table='core_'+name
        run(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        run(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        run(f'DROP POLICY IF EXISTS tenant_isolation ON {table}')
        scope='danasand_scope(organization_id)'
        if name in {'conversation','report','reportschedule','ticket','notification'}:
            # Operational support may see tickets, but platform never reads tenant conversations.
            if name=='conversation':
                scope="organization_id=danasand_tenant() AND owner_id=danasand_user() AND danasand_scope(organization_id)"
        run(f'CREATE POLICY tenant_isolation ON {table} USING ({worker} OR ({scope})) WITH CHECK ({worker} OR ({scope}))')
    extra={
      'organization':"danasand_platform() OR id IN (SELECT organization_id FROM core_membership WHERE user_id=danasand_user())",
      'membership':"user_id=danasand_user() OR danasand_scope(organization_id)",
      'documentlabel':"EXISTS(SELECT 1 FROM core_document d WHERE d.id=document_id)",
      'grant':"EXISTS(SELECT 1 FROM core_document d WHERE d.id=document_id)",
      'job':"EXISTS(SELECT 1 FROM core_version v WHERE v.id=version_id)",
      'outbox':"EXISTS(SELECT 1 FROM core_job j WHERE j.id=job_id)",
      'message':"EXISTS(SELECT 1 FROM core_conversation c WHERE c.id=conversation_id)",
      'airequestattempt':"EXISTS(SELECT 1 FROM core_message m WHERE m.id=message_id) OR danasand_platform()",
      'entityfact':"EXISTS(SELECT 1 FROM core_chunk c WHERE c.id=source_id)",
      'workflowinstance':"EXISTS(SELECT 1 FROM core_document d WHERE d.id=document_id)",
      'workflowtransition':"EXISTS(SELECT 1 FROM core_workflowinstance w WHERE w.id=instance_id)",
      'comment':"EXISTS(SELECT 1 FROM core_document d WHERE d.id=document_id)",
      'favorite':"user_id=danasand_user() AND EXISTS(SELECT 1 FROM core_document d WHERE d.id=document_id)",
      'extractionrevision':"EXISTS(SELECT 1 FROM core_version v WHERE v.id=version_id)",
      'ticketreply':"EXISTS(SELECT 1 FROM core_ticket t WHERE t.id=ticket_id)",
      'team_users':"EXISTS(SELECT 1 FROM core_team t WHERE t.id=team_id)",
      'message_dependencies':"EXISTS(SELECT 1 FROM core_message m WHERE m.id=message_id) AND EXISTS(SELECT 1 FROM core_version v WHERE v.id=version_id)",
      'report_dependencies':"EXISTS(SELECT 1 FROM core_report r WHERE r.id=report_id) AND EXISTS(SELECT 1 FROM core_version v WHERE v.id=version_id)",
      'graphedge_evidence':"EXISTS(SELECT 1 FROM core_graphedge g WHERE g.id=graphedge_id) AND EXISTS(SELECT 1 FROM core_chunk c WHERE c.id=chunk_id)",
    }
    for name,predicate in extra.items():
        table='core_'+name
        run(f'ALTER TABLE {table} ENABLE ROW LEVEL SECURITY')
        run(f'ALTER TABLE {table} FORCE ROW LEVEL SECURITY')
        run(f'CREATE POLICY scoped_rows ON {table} USING ({worker} OR ({predicate})) WITH CHECK ({worker} OR ({predicate}))')
    for table in ['document','version','chunk']:
        run(f"CREATE POLICY worker_pipeline ON core_{table} USING ({worker}) WITH CHECK ({worker})")
    run("CREATE POLICY platform_document_metadata ON core_document USING (danasand_platform()) WITH CHECK (danasand_platform())")
    # Operational account management may move files/metadata; no blanket policy on chunks.
    run("CREATE POLICY platform_versions ON core_version USING (danasand_platform()) WITH CHECK (danasand_platform())")


class Migration(migrations.Migration):
    dependencies=[('core','0013_challenge_audio')]
    operations=[migrations.RunPython(install,migrations.RunPython.noop)]
