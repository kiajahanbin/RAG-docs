"""Versioned, session-authenticated document API; CSRF applies to mutations."""
import json
from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse,Http404
from django.views.decorators.http import require_http_methods,require_GET
from app.authorization.services import visible_documents,require_document,membership
from app.documents.services import upload,trash
from app.documents.metadata import update_metadata
from app.core.models import Organization


def errors(view):
    @wraps(view)
    def wrapped(*args,**kwargs):
        try:
            return view(*args,**kwargs)
        except Http404:
            return JsonResponse({'error':{'code':'not_found','message':'منبع در دسترس نیست.'}},status=404)
        except (ValidationError,ValueError,TypeError,KeyError) as exc:
            return JsonResponse({'error':{'code':'invalid_request','message':'؛ '.join(exc.messages) if isinstance(exc,ValidationError) else 'درخواست معتبر نیست.'}},status=400)
    return wrapped


def serialize(doc):
    return {'id':str(doc.pk),'title':doc.title,'description':doc.description,'classification':doc.classification,
        'folder':str(doc.folder_id) if doc.folder_id else None,'processing':doc.processing,'revision':doc.metadata_revision}


@login_required
@errors
@require_http_methods(['GET','POST'])
def documents(request,organization_id):
    membership(request.user,organization_id)
    if request.method=='POST':
        file=request.FILES.get('file')
        if not file:
            raise ValidationError('فایل لازم است.')
        doc=upload(request.user,organization_id,file,request.POST.get('title',''),request.POST.get('labels',''))
        return JsonResponse(serialize(doc),status=201)
    from django.core.paginator import Paginator
    docs=visible_documents(request.user,organization_id)
    q=request.GET.get('q','').strip()[:250]
    if q:
        docs=[doc for doc in docs if q.casefold() in doc.title.casefold()]
    page=Paginator(docs,min(max(int(request.GET.get('page_size',20)),1),100)).get_page(request.GET.get('page'))
    return JsonResponse({'results':[serialize(d) for d in page],'count':page.paginator.count,'page':page.number,'pages':page.paginator.num_pages})


@login_required
@errors
@require_http_methods(['GET','PATCH','DELETE'])
def document(request,organization_id,document_id):
    if request.method=='DELETE':
        trash(request.user,organization_id,document_id)
        return JsonResponse({'status':'trashed'})
    if request.method=='PATCH':
        data=json.loads(request.body)
        if not isinstance(data,dict):
            raise ValidationError('بدنه باید یک شیء JSON باشد.')
        doc=update_metadata(request.user,organization_id,document_id,data)
    else:
        doc=require_document(request.user,organization_id,document_id,'document.view_metadata')
    return JsonResponse(serialize(doc))


@login_required
@errors
@require_http_methods(['POST'])
def bulk_trash(request,organization_id):
    data=json.loads(request.body)
    ids=data.get('document_ids',[]) if isinstance(data,dict) else []
    if not isinstance(ids,list) or not 1<=len(ids)<=100 or not all(isinstance(x,str) for x in ids):
        raise ValidationError('بین ۱ تا ۱۰۰ شناسهٔ سند وارد کنید.')
    with transaction.atomic():
        Organization.objects.select_for_update().get(pk=organization_id)
        for identifier in set(ids):
            require_document(request.user,organization_id,identifier,'document.delete')
        for identifier in set(ids):
            trash(request.user,organization_id,identifier)
    return JsonResponse({'status':'trashed','count':len(set(ids))})


@login_required
@require_GET
def schema(request):
    return JsonResponse({
        'openapi':'3.1.0','info':{'title':'Danasand document API','version':'1.0.0'},
        'paths':{
            '/api/v1/o/{organization_id}/documents/':{
                'parameters':[{'name':'organization_id','in':'path','required':True,'schema':{'type':'string','format':'uuid'}}],
                'get':{'summary':'List authorized documents; page, page_size and q query parameters','responses':{'200':{'description':'Paginated documents'}}},
                'post':{'summary':'Upload one document using multipart file, title and labels','responses':{'201':{'description':'Quarantined document'},'400':{'description':'Invalid input'}}}},
            '/api/v1/o/{organization_id}/documents/{document_id}/':{
                'parameters':[{'name':name,'in':'path','required':True,'schema':{'type':'string','format':'uuid'}} for name in ['organization_id','document_id']],
                'get':{'responses':{'200':{'description':'Document metadata'}}},
                'patch':{'summary':'Update metadata with revision; requires CSRF','responses':{'200':{'description':'Updated'},'400':{'description':'Validation or revision conflict'}}},
                'delete':{'summary':'Move to trash; requires CSRF','responses':{'200':{'description':'Trashed'}}}}},
        'components':{'securitySchemes':{'session':{'type':'apiKey','in':'cookie','name':'sessionid'}}},
        'security':[{'session':[]}]
    })
