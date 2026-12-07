from django import forms
from django.contrib.auth import get_user_model
from app.core.models import Organization
from app.tenancy.role_profiles import PROFILE_CHOICES


class UserForm(forms.Form):
    username=forms.CharField(label='نام کاربری',max_length=150)
    email=forms.EmailField(label='ایمیل')
    first_name=forms.CharField(label='نام',max_length=150,required=False)
    last_name=forms.CharField(label='نام خانوادگی',max_length=150,required=False)
    password=forms.CharField(label='گذرواژهٔ اولیه',widget=forms.PasswordInput,required=False)
    organization=forms.ModelChoiceField(label='سازمان اولیه',queryset=Organization.objects.filter(active=True,deleted_at__isnull=True),required=False)
    role_profile=forms.ChoiceField(label='نوع دسترسی در سازمان',choices=PROFILE_CHOICES,required=False,
        help_text='نقش پرسش‌گر اجازهٔ بارگذاری، ویرایش، حذف یا مدیریت اعضا ندارد. نقش مدیر به همین سازمان محدود است.')
    clearance=forms.TypedChoiceField(label='سطح اسناد قابل دسترسی',choices=[(0,'عادی'),(1,'عادی و محدود'),(2,'همهٔ طبقه‌بندی‌ها، شامل محرمانه')],coerce=int,empty_value=0,initial=0,required=False)
    reason=forms.CharField(label='علت',min_length=3,max_length=300)

    def __init__(self,*args,editing=False,**kwargs):
        super().__init__(*args,**kwargs)
        if editing:
            self.fields.pop('password')
            self.fields['email'].disabled=True
            for name in ['organization','role_profile','clearance']:
                self.fields.pop(name)
        else:
            self.fields['organization'].label_from_instance=lambda org:org.name

    def clean(self):
        data=super().clean()
        if bool(data.get('organization')) != bool(data.get('role_profile')):
            raise forms.ValidationError('سازمان و نوع دسترسی را با هم انتخاب کنید؛ یا هر دو را خالی بگذارید.')
        return data


class OrganizationForm(forms.ModelForm):
    budget_amount=forms.DecimalField(label='سقف بودجهٔ AI این سازمان',max_digits=16,decimal_places=2,min_value=0,required=False,
        help_text='خالی: بودجهٔ قبلی حفظ می‌شود. دورهٔ بودجه ماه میلادی با ساعت تهران است؛ هزینه در ماه تسویه ثبت می‌شود و رزروهای باز به ماه بعد منتقل می‌شوند. کنترل هزینه نیازمند فعال‌سازی و تعرفهٔ معتبر است.')
    budget_currency=forms.ChoiceField(label='واحد بودجه',choices=[('USD','دلار آمریکا'),('IRR','ریال'),('EUR','یورو')],initial='USD',required=False)

    owner=forms.ModelChoiceField(label='مالک اولیه',queryset=get_user_model().objects.filter(is_active=True),required=False)
    reason=forms.CharField(label='علت',min_length=3,max_length=300)
    class Meta:
        model=Organization
        fields=['name','contact_email','storage_limit','ai_monthly_limit']
        labels={'name':'نام سازمان','contact_email':'ایمیل تماس','storage_limit':'سقف فضا (بایت)','ai_monthly_limit':'سقف درخواست ماهانهٔ AI'}

    def __init__(self,*args,editing=False,**kwargs):
        super().__init__(*args,**kwargs)
        from django.conf import settings
        state='فعال' if settings.AI_BUDGET_ENFORCEMENT else 'غیرفعال'
        self.fields['budget_amount'].help_text+=f' وضعیت کنترل هزینه: {state}.'
        if self.instance and self.instance.pk:
            from app.core.models import Budget
            from decimal import Decimal
            budget=Budget.objects.filter(organization=self.instance).first()
            if budget:
                scale=1 if budget.currency=='IRR' else 100
                self.fields['budget_amount'].initial=Decimal(budget.limit_minor)/scale
                self.fields['budget_currency'].initial=budget.currency
                self.fields['budget_amount'].help_text+=f' آغاز دورهٔ ثبت‌شده: {budget.period_start}؛ مصرف ثبت‌شده: {Decimal(budget.spent_minor)/scale}؛ رزرو جاری: {Decimal(budget.reserved_minor)/scale}.'
        if editing:
            self.fields.pop('owner')
        else:
            self.fields['owner'].required=True
