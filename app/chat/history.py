"""Owner-scoped conversation content erasure; preserve usage accounting."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from app.core.models import Conversation, Organization, AIRequestAttempt
from app.authorization.services import membership
from app.documents.services import audit

@transaction.atomic
def delete_conversation(user, organization_id, conversation_id):
    membership(user, organization_id)
    Organization.objects.select_for_update().get(pk=organization_id)
    thread=get_object_or_404(Conversation.objects.select_for_update(),
        pk=conversation_id,organization_id=organization_id,owner=user)
    thread.messages.update(question='',answer='',citations=[],status='DELETED',queue_payload={},queue_state='STOPPED')
    if not thread.messages.exists():
        thread.messages.create(question='',answer='',citations=[],status='DELETED')
    AIRequestAttempt.objects.filter(message__conversation=thread,status='PENDING').update(status='FAILED',error_code='QUEUE_CANCELLED')
    thread.title=''
    thread.archived=True
    thread.save(update_fields=['title','archived'])
    audit(organization_id,user,'conversation.content_deleted',thread.pk)


@transaction.atomic
def cancel_request(user, organization_id, message_id):
    from app.core.models import Message
    membership(user,organization_id)
    Organization.objects.select_for_update().get(pk=organization_id)
    message=get_object_or_404(Message.objects.select_for_update(),pk=message_id,
        conversation__organization_id=organization_id,conversation__owner=user,
        conversation__archived=False)
    if message.status=='PENDING' or message.queue_state=='PAUSED':
        message.status='CANCELLED'
        message.queue_payload={}
        message.queue_state='STOPPED'
        message.save(update_fields=['status','queue_payload','queue_state'])
        AIRequestAttempt.objects.filter(message=message,status='PENDING').update(status='FAILED',error_code='QUEUE_CANCELLED')
        audit(organization_id,user,'conversation.request_cancelled',message.pk)
    return message.conversation_id
