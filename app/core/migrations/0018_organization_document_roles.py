from django.db import migrations,models

OLD="owner_id <> danasand_user() AND NOT EXISTS ("
NEW="""owner_id <> danasand_user() AND NOT EXISTS (
 SELECT 1 FROM core_membership sm JOIN core_role sr ON sr.id=sm.role_id
 WHERE sm.user_id=danasand_user() AND sm.organization_id=tenant
 AND sr.organization_id=tenant AND sm.active AND sr.organization_documents
 ) AND NOT EXISTS ("""

def change_function(schema_editor,old,new):
    if schema_editor.connection.vendor!='postgresql':
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_functiondef('danasand_document_access(uuid,uuid,bigint,integer,text,uuid,text)'::regprocedure)")
        definition=cursor.fetchone()[0]
    if definition.count(old)!=1:
        raise RuntimeError('Unexpected document policy function; refusing to alter it.')
    schema_editor.execute(definition.replace(old,new),params=None)

def forward(apps,schema_editor):
    change_function(schema_editor,OLD,NEW)
    Role=apps.get_model('core','Role')
    Organization=apps.get_model('core','Organization')
    query=['document.view_metadata','document.query','document.view_evidence']
    manager=query+['document.read','document.download','document.update_metadata','document.share',
        'document.delete','document.restore','document.upload','document.add_version','document.correct_extraction',
        'document.approve','document.archive','graph.view','graph.edit','graph.approve','graph.export',
        'audit.view','organization.manage','members.manage','roles.manage','folder.create','folder.update',
        'folder.delete','workflow.manage','report.view','report.create','report.export','report.schedule','support.manage']
    for org in Organization.objects.all().iterator():
        for name,caps in [('پرسش‌گر سازمان',query),('مدیر سازمان',manager)]:
            Role.objects.get_or_create(organization=org,name=name,defaults={'capabilities':sorted(caps),'organization_documents':True})

def backward(apps,schema_editor):
    change_function(schema_editor,NEW,OLD)

class Migration(migrations.Migration):
    dependencies=[('core','0017_dependency_visibility')]
    operations=[migrations.AddField(model_name='role',name='organization_documents',field=models.BooleanField(default=False)),
        migrations.RunPython(forward,backward)]
