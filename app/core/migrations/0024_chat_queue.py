from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0023_message_submission_key')]
    operations = [
        migrations.AddField(model_name='message', name='queue_state', field=models.CharField(max_length=16, blank=True, db_index=True)),
        migrations.AddField(model_name='message', name='queue_payload', field=models.JSONField(default=dict)),
        migrations.AddField(model_name='message', name='queue_started_at', field=models.DateTimeField(null=True, blank=True)),
    ]
