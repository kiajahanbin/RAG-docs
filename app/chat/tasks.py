from celery import shared_task
from .queue import process_request


@shared_task(acks_late=True, reject_on_worker_lost=True)
def answer_request(message_id):
    return process_request(message_id)
