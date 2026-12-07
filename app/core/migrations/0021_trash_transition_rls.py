from django.db import migrations

OLD = "lifecycle='TRASHED' AND action IN ('document.restore','document.purge')"
NEW = "lifecycle='TRASHED' AND action IN ('document.delete','document.restore','document.purge')"


def replace(schema_editor, old, new):
    if schema_editor.connection.vendor != 'postgresql':
        return
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SELECT pg_get_functiondef('danasand_document_access(uuid,uuid,bigint,integer,text,uuid,text)'::regprocedure)")
        definition = cursor.fetchone()[0]
    if definition.count(old) != 1:
        raise RuntimeError('Unexpected document policy definition')
    # UPDATE must also satisfy SELECT on the resulting row. All existing
    # membership, capability, classification and deny checks remain in place.
    schema_editor.execute(definition.replace(old, new), params=None)


def forward(apps, schema_editor):
    replace(schema_editor, OLD, NEW)


def backward(apps, schema_editor):
    replace(schema_editor, NEW, OLD)


class Migration(migrations.Migration):
    dependencies = [('core', '0020_extraction_stats')]
    operations = [migrations.RunPython(forward, backward)]
