from django.db.models.signals import post_save
from django.dispatch import receiver
from app.core.models import Job, Outbox


@receiver(post_save, sender=Job)
def enqueue_committed_job(sender, instance, created, **kwargs):
    if created:
        Outbox.objects.get_or_create(job=instance)
