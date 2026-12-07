import time
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.sessions.models import Session
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from app.core.models import AccountSession, MFADevice
from .security import begin_enrollment, complete_login, create_recovery_codes, recent_mfa, verify_mfa, rotate_session
from django.contrib.auth.views import PasswordResetView
from django.urls import reverse_lazy


class ResetRequest(PasswordResetView):
    template_name = 'accounts/reset.html'
    email_template_name = 'accounts/reset_email.txt'
    subject_template_name = 'accounts/reset_subject.txt'
    success_url = reverse_lazy('password_reset_done')

    def form_valid(self, form):
        from .security import attempt_allowed
        if not attempt_allowed('reset-ip:' + self.request.META.get('REMOTE_ADDR', ''), limit=5):
            return redirect(self.success_url)
        if not settings.MAIL_ENABLED:
            return redirect(self.success_url)
        return super().form_valid(form)


@require_http_methods(['GET', 'POST'])
def invitation(request, token):
    error = ''
    if request.method == 'POST':
        from .invitations import accept
        from django.core.exceptions import ValidationError
        try:
            accept(token, request.POST.get('username', ''), request.POST.get('password', ''), request.user)
            messages.success(request, 'دعوت پذیرفته شد؛ اکنون وارد حساب شوید.')
            return redirect('login')
        except ValidationError as exc:
            error = '؛ '.join(exc.messages)
    return render(request, 'accounts/invitation.html', {'error': error})


@require_http_methods(['GET', 'POST'])
def mfa_login(request):
    pending = request.session.get('pending_auth')
    if not pending or time.time() - pending.get('time', 0) > 300:
        return redirect('login')
    user = get_user_model().objects.filter(pk=pending['user_id'], is_active=True).first()
    if not user:
        return redirect('login')
    error = ''
    if request.method == 'POST':
        if verify_mfa(user, request.POST.get('code', '')):
            request.session.pop('pending_auth', None)
            complete_login(request, user, mfa=True)
            return redirect('home')
        error = 'کد معتبر نیست، مصرف شده یا مهلت تلاش پایان یافته است.'
    return render(request, 'accounts/mfa_login.html', {'error': error})


@login_required
@require_http_methods(['GET', 'POST'])
def security(request):
    context = {}
    device = MFADevice.objects.filter(user=request.user).first()
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'enroll':
            if not request.user.check_password(request.POST.get('password', '')):
                messages.error(request, 'گذرواژه معتبر نیست.')
            else:
                try:
                    context['secret'] = begin_enrollment(request.user)
                    request.session['enrollment_started'] = time.time()
                except ValueError as exc:
                    messages.error(request, str(exc))
        elif action == 'confirm':
            if time.time() - request.session.get('enrollment_started', 0) < 600 and verify_mfa(request.user, request.POST.get('code', ''), enrollment=True):
                rotate_session(request)
                request.session['mfa_at'] = time.time()
                context['recovery_codes'] = create_recovery_codes(request.user)
                messages.success(request, 'تأیید دومرحله‌ای فعال شد. کدهای بازیابی فقط همین بار نمایش داده می‌شوند.')
            else:
                messages.error(request, 'کد یا مهلت فعال‌سازی معتبر نیست.')
        elif action == 'reauth':
            if verify_mfa(request.user, request.POST.get('code', '')):
                rotate_session(request)
                request.session['mfa_at'] = time.time()
                messages.success(request, 'هویت برای عملیات حساس تأیید شد.')
                from django.utils.http import url_has_allowed_host_and_scheme
                destination=request.session.pop('security_next','')
                if destination and url_has_allowed_host_and_scheme(destination,{request.get_host()},require_https=request.is_secure()):
                    return redirect(destination)
            else:
                messages.error(request, 'کد معتبر نیست.')
        elif action == 'revoke':
            record = AccountSession.objects.filter(pk=request.POST.get('session_id'), user=request.user).first()
            if not record:
                raise Http404
            record.revoked_at = timezone.now()
            record.save(update_fields=['revoked_at'])
            Session.objects.filter(session_key=record.session_key).delete()
            messages.success(request, 'نشست لغو شد.')
        elif action == 'password':
            form = PasswordChangeForm(request.user, request.POST)
            if form.is_valid():
                form.save()
                Session.objects.filter(session_key__in=AccountSession.objects.filter(user=request.user).values('session_key')).delete()
                AccountSession.objects.filter(user=request.user).update(revoked_at=timezone.now())
                return redirect('login')
            context['password_form'] = form
        else:
            raise Http404
    context['device'] = MFADevice.objects.filter(user=request.user, confirmed=True).first()
    context['sessions'] = AccountSession.objects.filter(user=request.user, revoked_at__isnull=True).order_by('-last_seen')
    context.setdefault('password_form', PasswordChangeForm(request.user))
    return render(request, 'accounts/security.html', context)


@login_required
@require_http_methods(['GET', 'POST'])
def profile(request):
    from django import forms
    class ProfileForm(forms.Form):
        first_name=forms.CharField(label='نام',max_length=150,required=False)
        last_name=forms.CharField(label='نام خانوادگی',max_length=150,required=False)
    form=ProfileForm(request.POST if request.method=='POST' else None,
        initial={'first_name':request.user.first_name,'last_name':request.user.last_name})
    if request.method=='POST' and form.is_valid():
        request.user.first_name=form.cleaned_data['first_name']
        request.user.last_name=form.cleaned_data['last_name']
        request.user.save(update_fields=['first_name','last_name'])
        messages.success(request,'اطلاعات پروفایل ذخیره شد.')
        return redirect('profile')
    return render(request,'accounts/profile.html',{'form':form})
