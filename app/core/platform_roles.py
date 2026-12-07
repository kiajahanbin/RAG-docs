from django import forms
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.http import Http404
from uuid import UUID
from django.views.decorators.http import require_http_methods
from app.authorization.catalog import PERMISSION_HELP, PRESETS
from app.authorization.policy import PERMISSIONS, QUERY_DEPENDENCIES
from app.core.models import Organization, Role, Membership, Invitation
from app.core.lifecycle import authorize, record
from app.core.management_views import supervisor_required


class RoleForm(forms.Form):
    name=forms.CharField(label='نام نقش',max_length=80)
    organization_documents=forms.BooleanField(label='دسترسی به اسناد سازمان در سطح مجاز',required=False,
        help_text='اگر خاموش باشد، نقش فقط روی اسناد شخصی یا اشتراک‌گذاری‌شده عمل می‌کند؛ روشن‌بودن آن، طبقه‌بندی یا منع صریح را دور نمی‌زند.')
    capabilities=forms.MultipleChoiceField(required=False,choices=[(code,info[0]) for code,info in PERMISSION_HELP.items()])
    reason=forms.CharField(label='علت تغییر',min_length=3,max_length=300,widget=forms.Textarea(attrs={'rows':2}))

    def clean_capabilities(self):
        caps=set(self.cleaned_data['capabilities'])
        if 'document.query' in caps and not set(QUERY_DEPENDENCIES)<=caps:
            raise ValidationError('برای پرسش، «مشخصات سند» و «مشاهدهٔ شواهد» را نیز انتخاب کنید.')
        return sorted(caps)


@transaction.atomic
def save_role(actor,organization_id,data,identifier=None,delete=False):
    authorize(actor,data.get('reason',''))
    org=get_object_or_404(Organization.objects.select_for_update(),pk=organization_id,deleted_at__isnull=True)
    role=get_object_or_404(Role.objects.select_for_update(),organization=org,pk=identifier) if identifier else Role(organization=org)
    if delete:
        if not identifier or data.get('confirmation')!=role.name:
            raise ValidationError('برای حذف، نام دقیق نقش را وارد کنید.')
        if Membership.objects.filter(role=role).exists() or Invitation.objects.filter(role=role).exists():
            raise ValidationError('نقش به عضو یا دعوت‌نامه متصل است؛ ابتدا نقش آن‌ها را تغییر دهید یا دعوت‌نامه را حذف کنید.')
        key=role.pk
        role.delete()
    else:
        caps=set(data.get('capabilities',[]))
        if not caps<=PERMISSIONS or ('document.query' in caps and not set(QUERY_DEPENDENCIES)<=caps):
            raise ValidationError('مجوزها یا وابستگی‌های پرسش معتبر نیستند.')
        role.name=data['name'].strip()
        role.capabilities=sorted(caps)
        role.organization_documents=bool(data.get('organization_documents'))
        role.full_clean();role.save();key=role.pk
    org.policy_revision+=1;org.save(update_fields=['policy_revision'])
    record(actor,'role.delete' if delete else 'role.save',key,data['reason'])
    return role


@supervisor_required
@require_http_methods(['GET','POST'])
def manage(request):
    params=request.POST if request.method=='POST' else request.GET
    org_id=params.get('organization')
    try:
        if org_id: UUID(org_id)
        if params.get('role'): int(params['role'])
    except (ValueError,TypeError):
        raise Http404
    org=get_object_or_404(Organization,pk=org_id,deleted_at__isnull=True) if org_id else None
    role=get_object_or_404(Role,pk=params['role'],organization=org) if org and params.get('role') else None
    initial={'name':role.name,'capabilities':role.capabilities,'organization_documents':role.organization_documents} if role else {}
    preset=PRESETS.get(request.GET.get('preset','')) if request.method=='GET' else None
    if preset:
        initial.update(capabilities=sorted(preset[1]),organization_documents=True)
        if not role: initial['name']=preset[0]
    form=RoleForm(request.POST if request.method=='POST' else None,initial=initial)
    error=''
    if request.method=='POST' and org:
        deleting=params.get('action')=='delete'
        if deleting or form.is_valid():
            try:
                save_role(request.user,org.pk,params if deleting else form.cleaned_data,role.pk if role else None,deleting)
                messages.success(request,'نقش حذف شد.' if deleting else 'نقش و مجوزها ذخیره شدند؛ روی اعضای این نقش نیز اعمال می‌شوند.')
                return redirect(reverse('platform-roles')+'?organization='+str(org.pk))
            except (ValidationError,IntegrityError) as exc:
                error='؛ '.join(exc.messages) if isinstance(exc,ValidationError) else 'نام نقش در این سازمان تکراری است.'
    selected=form['capabilities'].value() or []
    rows=[{'code':code,'label':info[0],'description':info[1],'checked':code in selected} for code,info in PERMISSION_HELP.items()]
    return render(request,'management/roles.html',{'organizations':Organization.objects.filter(deleted_at__isnull=True),
        'selected_org':org,'roles':Role.objects.filter(organization=org).order_by('name') if org else [],
        'target_role':role,'form':form,'permissions':rows,'presets':PRESETS.items(),'error':error,
        'member_count':Membership.objects.filter(role=role).count() if role else 0,
        'invitation_count':Invitation.objects.filter(role=role).count() if role else 0})
