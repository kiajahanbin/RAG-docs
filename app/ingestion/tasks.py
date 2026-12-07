from celery import shared_task
from .services import process_job


@shared_task
def process_document(job_id):
    result=process_job(job_id)
    from django.conf import settings
    if result=='DONE' and settings.SEMANTIC_SEARCH_ENABLED:
        index_document_embeddings.delay(job_id)
    return result


@shared_task(expires=60)
def heartbeat():
    from app.core.health import beat
    beat('worker')


@shared_task
def index_document_embeddings(job_id):
    from app.core.models import Job
    from app.retrieval.semantic import index_version
    job=Job.objects.select_related('version__document__owner').get(pk=job_id)
    doc=job.version.document
    index_version(doc.owner,doc.organization_id,job.version_id)
