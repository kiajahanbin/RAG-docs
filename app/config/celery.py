import os
from celery import Celery
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'app.config.settings')
app = Celery('danasand')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks(['app.ingestion', 'app.reports', 'app.chat'])
