import uuid
from django.db import models


class AIConnection(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    name=models.CharField(max_length=100)
    credential_group=models.UUIDField(null=True,editable=False,db_index=True)
    selected=models.BooleanField(default=True)
    provider=models.CharField(max_length=30,default='compatible')
    operation=models.CharField(max_length=12,choices=[('chat','گفتگو'),('embedding','بردارسازی'),('rerank','رتبه‌بندی')])
    rerank_mode=models.CharField(max_length=12,default='native',choices=[('native','API اختصاصی رتبه‌بندی'),('chat','رتبه‌بندی با مدل گفتگو')])
    logical_model=models.CharField(max_length=160)
    remote_model=models.CharField(max_length=160)
    base_url=models.URLField(max_length=400)
    encrypted_key=models.TextField()
    priority=models.PositiveSmallIntegerField(default=10)
    enabled=models.BooleanField(default=True)
    local_endpoint=models.BooleanField(default=False)
    timeout_seconds=models.PositiveSmallIntegerField(default=30)
    tariff=models.JSONField(default=dict,blank=True)
    revision=models.UUIDField(default=uuid.uuid4,editable=False)
    updated_at=models.DateTimeField(auto_now=True)

    class Meta:
        app_label='core'
        ordering=['priority','name','id']


class AIConnectionState(models.Model):
    connection=models.OneToOneField(AIConnection,primary_key=True,on_delete=models.CASCADE,related_name='state')
    revision=models.UUIDField()
    verified=models.BooleanField(default=False)
    status=models.CharField(max_length=12,default='untested')
    error_code=models.CharField(max_length=50,blank=True)
    checked_at=models.DateTimeField(null=True)
    cooldown_until=models.DateTimeField(null=True)

    class Meta:
        app_label='core'
