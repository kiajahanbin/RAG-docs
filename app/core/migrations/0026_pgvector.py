from django.db import migrations
from app.retrieval.fields import VectorField

class Migration(migrations.Migration):
    dependencies=[('core','0025_attempt_diagnostics')]
    operations=[
        migrations.RunSQL('CREATE EXTENSION IF NOT EXISTS vector',migrations.RunSQL.noop),
        migrations.SeparateDatabaseAndState(
            database_operations=[migrations.RunSQL(
                'ALTER TABLE core_chunkembedding ALTER COLUMN vector TYPE vector USING vector::text::vector',
                'ALTER TABLE core_chunkembedding ALTER COLUMN vector TYPE jsonb USING vector::text::jsonb')],
            state_operations=[migrations.AlterField(model_name='chunkembedding',name='vector',field=VectorField())]),
    ]

