from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import redirect,render
from django.views.decorators.http import require_http_methods
from app.accounts.security import recent_mfa
from app.authorization.policy import PERMISSIONS
from app.core.models import Role,Team,Folder,Membership
from app.core.views import tenant_context
from app.tenancy.services import require_capability
from .resources import save_resource


@login_required
@require_http_methods(['GET','POST'])
def resources(request,organization_id,kind):
    models={'role':Role,'team':Team,'folder':Folder}
    if kind not in models:
        raise Http404
    actor=require_capability(request.user,organization_id,{'role':'roles.manage','team':'members.manage','folder':'folder.create'}[kind])
    initial={}
    identifier=request.POST.get('target') if request.method=='POST' else request.GET.get('edit')
    target=models[kind].objects.filter(organization_id=organization_id,pk=identifier).first() if identifier else None
    if identifier and not target:
        raise Http404
    fields={'name':forms.CharField(label='نام',max_length=models[kind]._meta.get_field('name').max_length)}
    if kind=='role':
        fields['capabilities']=forms.MultipleChoiceField(label='مجوزها',choices=[(p,p) for p in sorted(set(actor.role.capabilities)&PERMISSIONS)],required=False,widget=forms.CheckboxSelectMultiple)
        initial['capabilities']=target.capabilities if target else []
    elif kind=='team':
        members=Membership.objects.filter(organization_id=organization_id,active=True,user__is_active=True).select_related('user')
        fields['members']=forms.MultipleChoiceField(label='اعضا',choices=[(str(m.pk),m.user.username) for m in members],required=False,widget=forms.CheckboxSelectMultiple)
        initial['members']=[str(m.pk) for m in members if target and target.users.filter(pk=m.user_id).exists()]
    else:
        folders=Folder.objects.filter(organization_id=organization_id)
        if not actor.is_owner:
            folders=folders.filter(owner=request.user)
        fields['parent']=forms.ChoiceField(label='پوشهٔ والد',choices=[('','ریشه')]+[(str(f.pk),f.name) for f in folders if f!=target],required=False)
        initial['parent']=str(target.parent_id) if target and target.parent_id else ''
    if target:
        initial['name']=target.name
    Form=type('ResourceForm',(forms.Form,),fields)
    form=Form(request.POST or None,initial=initial)
    if request.method=='POST':
        if not recent_mfa(request):
            request.session['security_next']=request.get_full_path()
            return redirect('security')
        if form.is_valid():
            try:
                save_resource(request.user,organization_id,kind,form.cleaned_data,identifier,request.POST.get('delete')=='1')
                messages.success(request,'تغییر ثبت شد.')
                return redirect('tenant-resources',organization_id=organization_id,kind=kind)
            except (ValidationError,IntegrityError,ValueError) as exc:
                form.add_error(None,'؛ '.join(exc.messages) if isinstance(exc,ValidationError) else 'اطلاعات نامعتبر یا تکراری است.')
    context=tenant_context(request,organization_id)
    items=models[kind].objects.filter(organization_id=organization_id)
    if kind=='folder' and not actor.is_owner:
        items=items.filter(owner=request.user)
    context.update(form=form,target=target,items=items,kind=kind,title={'role':'نقش‌ها','team':'تیم‌ها','folder':'پوشه‌ها'}[kind])
    return render(request,'products/resources.html',context)
