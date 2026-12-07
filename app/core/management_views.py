from functools import wraps
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError,transaction
from django.http import Http404
from django.shortcuts import get_object_or_404,redirect,render
from django.urls import reverse
from django.views.decorators.http import require_http_methods
from app.accounts.security import recent_mfa
from app.core.models import Organization,Membership,Document,Folder,MFADevice
from .supervisor import is_supervisor
from .management_forms import UserForm,OrganizationForm
from . import lifecycle


def supervisor_required(view):
    @wraps(view)
    def wrapped(request,*args,**kwargs):
        if not is_supervisor(request.user):
            raise Http404
        if not recent_mfa(request) or not MFADevice.objects.filter(user=request.user,confirmed=True).exists():
            request.session['security_next']=request.path
            return redirect('security')
        return view(request,*args,**kwargs)
    return wrapped


@supervisor_required
@require_http_methods(['GET','POST'])
def edit(request,kind,identifier=None):
    if kind not in {'user','organization'}:
        raise Http404
    model=get_user_model() if kind=='user' else Organization
    target=get_object_or_404(model,pk=identifier) if identifier else None
    form_class=UserForm if kind=='user' else OrganizationForm
    initial={key:getattr(target,key) for key in ['username','email','first_name','last_name']} if target and kind=='user' else {}
    kwargs={'editing':bool(target)}
    if kind=='organization':
        kwargs['instance']=target
    form=form_class(request.POST or None,initial=initial,**kwargs)
    if request.method=='POST' and form.is_valid():
        try:
            data=dict(form.cleaned_data)
            if kind=='organization' and data.get('owner'):
                data['owner']=data['owner'].pk
            handler=lifecycle.save_user if kind=='user' else lifecycle.save_organization
            with transaction.atomic():
                saved=handler(request.user,data,data['reason'],identifier)
                if kind=='user' and not identifier and data.get('organization'):
                    from app.tenancy.role_profiles import profile_role
                    from app.core.platform_memberships import save_membership
                    role=profile_role(data['organization'],data['role_profile'])
                    save_membership(request.user,saved.pk,data['organization'].pk,role.pk,True,data['clearance'],data['reason'])
            messages.success(request,'اطلاعات ذخیره شد.')
            if kind=='user' and not identifier:
                return redirect('platform-memberships',user_id=saved.pk)
            return redirect('supervisor')
        except (ValidationError,IntegrityError,ValueError) as error:
            form.add_error(None,'؛ '.join(error.messages) if isinstance(error,ValidationError) else 'اطلاعات تکراری یا نامعتبر است.')
    return render(request,'management/edit.html',{'form':form,'kind':kind,'editing':bool(target)})


@supervisor_required
@require_http_methods(['GET','POST'])
def remove(request,kind,identifier):
    if kind not in {'user','organization'}:
        raise Http404
    target=get_object_or_404(get_user_model() if kind=='user' else Organization,pk=identifier)
    error=''
    rows=[]
    if kind=='user':
        for member in Membership.objects.filter(user=target).select_related('organization'):
            rows.append({'organization':member.organization,'owner':member.is_owner,
                'documents':Document.objects.filter(owner=target,organization=member.organization).count(),
                'folders':Folder.objects.filter(owner=target,organization=member.organization).count(),
                'successors':Membership.objects.filter(organization=member.organization,active=True,user__is_active=True).exclude(user=target).select_related('user')})
    if request.method=='POST':
        try:
            reason=request.POST.get('reason','')
            if kind=='user':
                successors={str(row['organization'].pk):request.POST.get('successor_'+str(row['organization'].pk)) for row in rows}
                lifecycle.delete_user(request.user,identifier,reason,successors,request.POST.get('confirmation',''))
            elif request.POST.get('action') in {'archive','restore'}:
                lifecycle.archive_organization(request.user,identifier,reason,request.POST['action']=='restore')
            else:
                lifecycle.delete_organization(request.user,identifier,reason,request.POST.get('confirmation',''))
            messages.success(request,'عملیات ثبت شد.')
            return redirect('supervisor')
        except ValidationError as exc:
            error='؛ '.join(exc.messages)
    return render(request,'management/remove.html',{'target':target,'kind':kind,'rows':rows,'error':error})
