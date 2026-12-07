from django.core.exceptions import ValidationError
from django.db import transaction
from app.authorization.policy import PERMISSIONS
from app.authorization.services import require_document
from app.core.models import WorkflowDefinition, WorkflowInstance, WorkflowTransition
from app.documents.services import audit
from app.tenancy.services import require_capability


def validate_definition(data):
    if not isinstance(data, dict) or set(data) != {'states', 'initial', 'transitions'}:
        raise ValidationError('تعریف فرایند نامعتبر است.')
    states = data['states']
    if not isinstance(states, list) or not 2 <= len(states) <= 30 or len(set(states)) != len(states):
        raise ValidationError('وضعیت‌های فرایند نامعتبرند.')
    if any(not isinstance(x, str) or not 1 <= len(x) <= 40 for x in states) or data['initial'] not in states:
        raise ValidationError('وضعیت آغازین نامعتبر است.')
    if not isinstance(data['transitions'], list) or len(data['transitions']) > 100:
        raise ValidationError('تعداد گذارها نامعتبر است.')
    seen = set()
    for item in data['transitions']:
        if (not isinstance(item, dict) or set(item) != {'from', 'to', 'permission'}
            or item['from'] not in states or item['to'] not in states
            or item['permission'] not in PERMISSIONS or (item['from'], item['to']) in seen):
            raise ValidationError('گذار یا مجوز فرایند نامعتبر است.')
        seen.add((item['from'], item['to']))


@transaction.atomic
def publish_definition(user, organization_id, name, data):
    from app.core.models import Organization
    Organization.objects.select_for_update().get(pk=organization_id)
    actor = require_capability(user, organization_id, 'workflow.manage')
    validate_definition(data)
    if not name.strip() or len(name) > 120:
        raise ValidationError('نام فرایند معتبر نیست.')
    if any(t['permission'] not in actor.role.capabilities for t in data['transitions']):
        raise ValidationError('مجوز گذار فراتر از اختیارات شماست.')
    latest = WorkflowDefinition.objects.filter(organization_id=organization_id, name=name).order_by('-version').first()
    definition = WorkflowDefinition.objects.create(organization_id=organization_id, name=name,
        version=latest.version + 1 if latest else 1, definition=data, published=True)
    audit(organization_id, user, 'workflow.publish', definition.pk)
    return definition


def start(user, organization_id, definition_id, document_id):
    document = require_document(user, organization_id, document_id, 'document.update_metadata')
    definition = WorkflowDefinition.objects.filter(pk=definition_id, organization_id=organization_id, published=True, retired=False).first()
    if not definition:
        raise ValidationError('فرایند فعال یافت نشد.')
    return WorkflowInstance.objects.create(definition=definition, document=document,
        state=definition.definition['initial'], created_by=user)


@transaction.atomic
def advance(user, organization_id, instance_id, target, expected_revision, reason):
    instance = WorkflowInstance.objects.select_for_update().select_related('definition', 'document').filter(
        pk=instance_id, definition__organization_id=organization_id).first()
    if not instance:
        raise ValidationError('فرایند یافت نشد.')
    require_document(user, organization_id, instance.document_id, 'document.view_metadata')
    transition = next((x for x in instance.definition.definition['transitions'] if x['from'] == instance.state and x['to'] == target), None)
    if not transition or instance.revision != expected_revision or not reason.strip() or len(reason) > 1000:
        raise ValidationError('گذار، نسخه یا علت معتبر نیست؛ صفحه را تازه کنید.')
    action = transition['permission']
    if action.startswith('document.'):
        require_document(user, organization_id, instance.document_id, action)
    else:
        require_capability(user, organization_id, action)
    WorkflowTransition.objects.create(instance=instance, actor=user, from_state=instance.state,
        to_state=target, reason=reason, values={})
    instance.state = target
    instance.revision += 1
    instance.save(update_fields=['state', 'revision'])
    audit(organization_id, user, 'workflow.transition', instance.pk)
    return instance
