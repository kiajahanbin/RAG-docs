from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0024_chat_queue')]
    operations = [migrations.AddField(model_name='airequestattempt', name='diagnostics', field=models.JSONField(default=dict))]
