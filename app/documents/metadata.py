from django.core.exceptions import ValidationError
from django.db import transaction
from app.authorization.services import require_document,membership,can
from app.core.models import Organization,Folder,DocumentLabel,Document
from app.documents.services import audit
from app.retrieval.text import normalize


@transaction.atomic
def update_metadata(user,organization_id,document_id,data):
    org=Organization.objects.select_for_update().get(pk=organization_id)
    doc=require_document(user,organization_id,document_id,'document.update_metadata')
    if int(data.get('revision',0))!=doc.metadata_revision:
        raise ValidationError('مشخصات سند تغییر کرده است؛ صفحه را تازه کنید.')
    title=data.get('title','').strip()
    description=data.get('description','').strip()
    if not 1<=len(title)<=250 or len(description)>2000:
        raise ValidationError('عنوان یا شرح معتبر نیست.')
    member=membership(user,org.pk)
    classification=int(data.get('classification',doc.classification))
    if classification not in {0,1,2} or classification>member.clearance or (classification<doc.classification and not member.is_owner):
        raise ValidationError('تغییر طبقه‌بندی مجاز نیست.')
    folder_id=data.get('folder') or None
    folder=Folder.objects.filter(pk=folder_id,organization=org).first() if folder_id else None
    if folder_id and (not folder or (folder.owner_id!=user.pk and not member.is_owner)):
        raise ValidationError('پوشه مجاز نیست.')
    if (folder.pk if folder else None)!=doc.folder_id and not can(user,doc,'document.share'):
        raise ValidationError('تغییر پوشه به مجوز اشتراک نیاز دارد.')
    names=list(dict.fromkeys(x.strip() for x in data.get('labels','').replace('،',',').split(',') if x.strip()))
    if len(names)>20 or any(len(x)>80 for x in names):
        raise ValidationError('حداکثر ۲۰ برچسب تا ۸۰ نویسه مجاز است.')
    doc.title=title;doc.description=description;doc.classification=classification;doc.folder=folder
    doc.metadata_revision+=1
    doc.save(update_fields=['title','description','classification','folder','metadata_revision'])
    doc.labels.all().delete()
    for name in names:
        DocumentLabel.objects.get_or_create(document=doc,normalized=normalize(name),defaults={'name':name})
    org.policy_revision+=1;org.save(update_fields=['policy_revision'])
    audit(org.pk,user,'document.metadata',doc.pk)
    return doc
