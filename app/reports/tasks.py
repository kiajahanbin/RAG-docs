"""Durable asynchronous report generation, with lease fencing and fresh ACL checks."""
import uuid
from datetime import timedelta
from celery import shared_task
from django.db import transaction
from django.utils import timezone
from app.core.models import Report
from app.documents.services import storage_path
from .services import export_bytes,report_accessible


def dispatch_reports(limit=20):
    now=timezone.now()
    with transaction.atomic():
        expired=Report.objects.select_for_update(skip_locked=True).filter(async_requested=True,status__in=['RUNNING','QUEUED'],lease_until__lt=now)
        for report in expired:
            report.status='PENDING' if report.attempts<3 else 'FAILED'
            report.save(update_fields=['status'])
    for identifier in Report.objects.filter(async_requested=True,status='PENDING').values_list('id',flat=True)[:limit]:
        with transaction.atomic():
            report=Report.objects.select_for_update().get(pk=identifier)
            if report.status!='PENDING':
                continue
            report.status='QUEUED';report.lease_until=now+timedelta(minutes=2)
            report.attempts+=1;report.save()
            generate_report.delay(str(report.pk))


@shared_task
def generate_report(identifier):
    with transaction.atomic():
        report=Report.objects.select_for_update(of=('self',)).select_related('owner').get(pk=identifier)
        if report.status!='QUEUED':
            return
        report.status='RUNNING';report.fence=uuid.uuid4();report.lease_until=timezone.now()+timedelta(minutes=10)
        report.save()
        fence=report.fence
    key=f'{report.organization_id}/reports/{report.pk}-{fence}.{report.format}'
    path=storage_path(key)
    try:
        if not report_accessible(report.owner,report):
            raise ValueError('Access revoked')
        versions=list(report.dependencies.select_related('document'))
        if len(versions)>10000:
            raise ValueError('Report row limit')
        rows=[{c:getattr(v.document,c) for c in report.columns} for v in versions]
        content=export_bytes(rows,report.columns,report.format)
        if len(content)>50*1024*1024:
            raise ValueError('Report byte limit')
        path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
        from app.documents.storage import publish
        publish(key,path)
        with transaction.atomic():
            current=Report.objects.select_for_update().get(pk=identifier)
            if current.fence!=fence or current.status!='RUNNING' or not report_accessible(report.owner,current):
                raise ValueError('Stale report')
            current.storage_key=key;current.status='READY';current.save(update_fields=['storage_key','status'])
    except Exception:
        path.unlink(missing_ok=True)
        Report.objects.filter(pk=identifier,fence=fence,status='RUNNING').update(status='FAILED')
