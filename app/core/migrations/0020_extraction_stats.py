from django.db import migrations,models

class Migration(migrations.Migration):
    dependencies=[('core','0019_conversation_interface')]
    operations=[migrations.AddField(model_name='version',name='extraction_stats',field=models.JSONField(default=dict,blank=True))]
