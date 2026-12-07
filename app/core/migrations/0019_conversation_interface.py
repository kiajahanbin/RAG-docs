from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('core','0018_organization_document_roles')]
    operations=[
        migrations.AddField(model_name='conversation',name='title',field=models.CharField(max_length=160,blank=True)),
        migrations.AddField(model_name='conversation',name='archived',field=models.BooleanField(default=False)),
    ]
