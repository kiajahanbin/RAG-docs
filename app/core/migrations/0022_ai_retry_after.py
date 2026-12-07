from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0021_trash_transition_rls')]
    operations = [migrations.AddField(model_name='airequestattempt', name='retry_after',
                                     field=models.DateTimeField(null=True, blank=True))]
