"""Explicit organization-wide roles; existing private roles keep their scope."""
from django.core.exceptions import ValidationError
from app.authorization.policy import PERMISSIONS
from app.core.models import Role

PROFILES={
    'questioner':('پرسش‌گر سازمان',{'document.view_metadata','document.query','document.view_evidence'}),
    'manager':('مدیر سازمان',set(PERMISSIONS)-{'billing.manage','document.purge'}),
}
PROFILE_CHOICES=[('', 'بدون عضویت اولیه'),('questioner','کاربر عادی — فقط مشاهدهٔ فهرست و پرسش از اسناد'),('manager','مدیر سازمان — مدیریت اسناد و اعضا')]

def ensure_roles(organization):
    result={}
    for key,(name,capabilities) in PROFILES.items():
        result[key],_=Role.objects.get_or_create(organization=organization,name=name,
            defaults={'capabilities':sorted(capabilities),'organization_documents':True})
    return result

def profile_role(organization,key):
    if key not in PROFILES:
        raise ValidationError('نوع نقش معتبر نیست.')
    role=ensure_roles(organization)[key]
    if set(role.capabilities)!=PROFILES[key][1] or not role.organization_documents:
        raise ValidationError('نقش آماده تغییر کرده است؛ نقش موردنظر را از صفحهٔ عضویت‌ها انتخاب کنید.')
    return role

def can_assign_role(actor,role):
    return (set(role.capabilities)<=set(actor.role.capabilities)
        and (not role.organization_documents or actor.role.organization_documents or actor.is_owner))
