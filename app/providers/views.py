import json
import uuid
from django.conf import settings
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import render,redirect,get_object_or_404
from django.views.decorators.http import require_http_methods,require_POST
from django.views.decorators.debug import sensitive_post_parameters
from django.utils import timezone
from app.core.management_views import supervisor_required
from app.core.lifecycle import authorize,record
from app.tenancy.context import database_context
from .models import AIConnection,AIConnectionState
from .forms import MultiConnectionForm,PRESETS
from .security import encrypt_key
from .routing import raw_call,health


@supervisor_required
@sensitive_post_parameters('api_key')
@require_http_methods(['GET','POST'])
def manage(request,identifier=None):
    with database_context(None,request.user.pk,platform=True):
        target=get_object_or_404(AIConnection,pk=identifier) if identifier else None
        siblings=list(AIConnection.objects.filter(credential_group=target.credential_group).order_by('operation')) if target and target.credential_group else ([target] if target else [])
        old_revisions={row.pk:row.revision for row in siblings}
        form=MultiConnectionForm(request.POST or None,rows=siblings)
        if request.method=='POST' and form.is_valid():
            try:
                with transaction.atomic():
                    authorize(request.user,form.cleaned_data['reason'])
                    if target:
                        current=list(AIConnection.objects.select_for_update().filter(pk__in=old_revisions))
                        if {row.pk:row.revision for row in current}!=old_revisions:raise ValidationError('اتصال هم‌زمان تغییر کرده است؛ صفحه را تازه کنید.')
                    group=target.credential_group if target and target.credential_group else uuid.uuid4()
                    selected=form.cleaned_data['operations']
                    saved=[]
                    for child in form.validated:
                        row=child.save(commit=False)
                        if form.cleaned_data.get('api_key'):row.encrypted_key=encrypt_key(form.cleaned_data['api_key'].strip())
                        row.credential_group=group;row.selected=True
                        saved.append(row)
                    for row in siblings:
                        if row.operation not in selected:
                            for field in ['name','provider','base_url','encrypted_key','priority','enabled','local_endpoint','timeout_seconds']:
                                setattr(row,field,getattr(saved[0],field))
                            row.credential_group=group;row.selected=False
                            saved.append(row)
                    for row in saved:
                        row.revision=uuid.uuid4();row.save()
                        AIConnectionState.objects.update_or_create(connection=row,defaults={'revision':row.revision,'verified':False,
                            'status':'untested','checked_at':None,'cooldown_until':None,'error_code':''})
                        record(request.user,'ai_connection.save',row.pk,form.cleaned_data['reason'])
                messages.success(request,'اتصال ذخیره شد. آزمون اتصال را اجرا کنید تا وارد مسیر خودکار شود.')
                return redirect('ai-connections')
            except ValidationError as exc:form.add_error(None,exc)
        rows=list(AIConnection.objects.select_related('state').filter(selected=True))
    return render(request,'management/ai_connections.html',{'form':form,'connections':rows,'editing':bool(target),
        'presets':{key:value[1] for key,value in PRESETS.items()},'chat_model':settings.CHAT_MODEL,
        'embedding_model':settings.EMBEDDING_MODEL,'rerank_model':settings.RERANK_MODEL})


@supervisor_required
@require_POST
def probe(request,identifier):
    with database_context(None,request.user.pk,platform=True):
        authorize(request.user,'آزمون اتصال با دادهٔ مصنوعی')
        row=get_object_or_404(AIConnection,pk=identifier)
        record(request.user,'ai_connection.probe',row.pk,'آزمون اتصال با دادهٔ مصنوعی؛ ممکن است هزینهٔ ارائه‌دهنده داشته باشد')
    # Probe runs outside DB transactions and never receives customer content.
    success=False;code='PROBE_FAILED'
    try:
        if row.operation=='chat':
            from app.chat.output_contract import constrain_output
            from app.chat.response_validation import validate_answer
            payload={'model':row.remote_model,'max_tokens':512,'messages':[{'role':'user','content':
                'Return only JSON: {"answer":"Connection test OK", "citations":[], "insufficient_evidence":true}'}]}
            result=raw_call(row,constrain_output(payload,[]))
            validate_answer(result,[])
        elif row.operation=='embedding':
            import math
            result=raw_call(row,{'input':['connection test']})
            if len(result.data)!=1 or not result.data[0].embedding or not all(math.isfinite(v) for v in result.data[0].embedding):
                raise ValueError()
        else:
            result=raw_call(row,{'query':'test','documents':['test','other']})
            if row.rerank_mode=='chat':
                from .chat_rerank import parse_ranking
                result=parse_ranking(result,2).order
            if sorted(result)!=[0,1]:raise ValueError()
        success=True;code=''
    except Exception as exc:
        # Provider bodies, submitted keys and endpoint secrets never enter UI/logs.
        status=getattr(exc,'status_code',None)
        code=f'HTTP_{status}' if isinstance(status,int) else 'PROBE_FAILED'
    with database_context(None,request.user.pk,platform=True):
        if not AIConnection.objects.filter(pk=row.pk,revision=row.revision).exists():
            messages.warning(request,'اتصال هنگام آزمون تغییر کرد؛ نسخهٔ جدید را دوباره آزمایش کنید.')
            return redirect('ai-connections')
        health(row,success,code,verified=success)
        if success:AIConnectionState.objects.filter(connection=row,revision=row.revision).update(cooldown_until=None)
    messages.success(request,'آزمون مدل موفق بود؛ اتصال آماده است.') if success else messages.error(request,'آزمون اتصال ناموفق بود؛ آدرس، کلید، مدل و دسترسی شبکه را بررسی کنید. '+code)
    return redirect('ai-connections')
