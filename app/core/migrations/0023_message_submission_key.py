from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0022_ai_retry_after')]
    operations = [migrations.AddField(model_name='message', name='submission_key',
                                     field=models.UUIDField(null=True, blank=True, unique=True))]
