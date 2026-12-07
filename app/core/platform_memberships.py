from django import forms
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404,redirect,render
from django.views.decorators.http import require_http_methods
from app.core.models import Organization,Membership,Role,Document,Folder,UserTombstone
from app.core.lifecycle import authorize,record
from app.core.management_views import supervisor_required


@transaction.atomic
def save_membership(actor,user_id,organization_id,role_id,active,clearance,reason,successor_id=None):
    authorize(actor,reason)
    org=Organization.objects.select_for_update().get(pk=organization_id,deleted_at__isnull=True)
    user=get_user_model().objects.select_for_update().get(pk=user_id)
    if not user.is_active or UserTombstone.objects.filter(user=user).exists():
        raise ValidationError('ابتدا حساب کاربر را فعال کنید.')
    role=Role.objects.filter(pk=role_id,organization=org).first()
    if not role or clearance not in {0,1,2}:
        raise ValidationError('نقش باید متعلق به همین سازمان و سطح دسترسی معتبر باشد.')
    member=Membership.objects.select_for_update().filter(user=user,organization=org).first()
    if member and member.is_owner and (not active or member.role_id!=role.pk or clearance<member.clearance):
        raise ValidationError('ابتدا مالکیت سازمان را منتقل کنید.')
    docs=Document.objects.filter(organization=org,owner=user).exclude(lifecycle='PURGED')
    folders=Folder.objects.filter(organization=org,owner=user)
    if not active and (docs.exists() or folders.exists()):
        successor=Membership.objects.filter(pk=successor_id,organization=org,active=True,user__is_active=True).exclude(user=user).first()
        if not successor:
            raise ValidationError('مالک فعال جایگزین برای منابع انتخاب کنید.')
        if docs.filter(classification__gt=successor.clearance).exists():
            raise ValidationError('سطح دسترسی جایگزین برای همهٔ منابع کافی نیست.')
        docs.update(owner=successor.user);folders.update(owner=successor.user)
    member=member or Membership(user=user,organization=org)
    member.role=role;member.active=active;member.clearance=clearance
    member.save()
    org.policy_revision+=1;org.save(update_fields=['policy_revision'])
    record(actor,'membership.update',member.pk,reason)
    return member


@supervisor_required
@require_http_methods(['GET','POST'])
def manage(request,user_id):
    user=get_object_or_404(get_user_model(),pk=user_id)
    org_id=request.POST.get('organization') if request.method=='POST' else request.GET.get('organization')
    org=None
    if org_id:
        try:
            org=get_object_or_404(Organization,pk=org_id,deleted_at__isnull=True)
        except ValidationError:
            org=None
    existing=Membership.objects.filter(user=user,organization=org).first() if org else None
    class MembershipForm(forms.Form):
        organization=forms.ModelChoiceField(label='سازمان',queryset=Organization.objects.filter(deleted_at__isnull=True))
        role=forms.ModelChoiceField(label='نقش در سازمان انتخابی',queryset=Role.objects.filter(organization=org) if org else Role.objects.none())
        active=forms.BooleanField(label='عضویت فعال',required=False,initial=True)
        clearance=forms.TypedChoiceField(label='سطح دسترسی',coerce=int,choices=[(0,'عادی'),(1,'محدود'),(2,'محرمانه')])
        successor=forms.ModelChoiceField(label='جایگزین منابع هنگام لغو عضویت',required=False,queryset=Membership.objects.filter(organization=org,active=True,user__is_active=True).exclude(user=user).select_related('user'))
        reason=forms.CharField(label='علت',min_length=3,max_length=300)
    initial={'organization':org,'role':existing.role_id if existing else None,'active':existing.active if existing else True,'clearance':existing.clearance if existing else 0}
    form=MembershipForm(request.POST or None,initial=initial)
    form.fields['successor'].label_from_instance=lambda member:member.user.username
    form.fields['role'].label_from_instance=lambda role:role.name+(' — اسناد سازمان در سطح مجاز' if role.organization_documents else ' — اسناد شخصی یا اشتراک‌گذاری‌شده')
    form.fields['role'].help_text='پرسش‌گر فقط فهرست، پرسش و شواهد را می‌بیند؛ مدیر سازمان اسناد و اعضا را مدیریت می‌کند. انتخاب نقش با نام مالک، مالکیت واقعی سازمان را منتقل نمی‌کند.'
    form.fields['organization'].label_from_instance=lambda organization:organization.name
    if request.method=='POST' and form.is_valid():
        data=form.cleaned_data
        try:
            save_membership(request.user,user.pk,data['organization'].pk,data['role'].pk,data['active'],data['clearance'],data['reason'],data['successor'].pk if data['successor'] else None)
            messages.success(request,'عضویت ذخیره شد؛ عضویت سایر سازمان‌ها تغییر نکرد.')
            return redirect('platform-memberships',user_id=user.pk)
        except ValidationError as exc:
            form.add_error(None,exc)
    return render(request,'management/memberships.html',{'account':user,'form':form,'selected_org':org,'organizations':Organization.objects.filter(deleted_at__isnull=True),'memberships':Membership.objects.filter(user=user).select_related('organization','role')})
