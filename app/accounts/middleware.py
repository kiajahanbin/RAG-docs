import time
from django.conf import settings
from django.contrib.auth import logout


class SessionBoundsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            now = time.time()
            born = request.session.get('born', now)
            last = request.session.get('last', now)
            if now - born >= settings.SESSION_COOKIE_AGE or now - last >= settings.SESSION_IDLE_SECONDS:
                logout(request)
            else:
                request.session['born'] = born
                request.session['last'] = now
            if request.user.is_authenticated:
                from app.core.models import AccountSession, Membership, MFADevice
                from django.shortcuts import redirect
                record = AccountSession.objects.filter(session_key=request.session.session_key).first()
                if record and not record.revoked_at:
                    from django.utils import timezone
                    AccountSession.objects.filter(pk=record.pk).update(last_seen=timezone.now())
                if record and record.revoked_at:
                    logout(request)
                elif (settings.ADMIN_MFA_REQUIRED and not request.path.startswith('/accounts/')
                      and request.path != '/health/'
                      and any(m.is_owner or any(p.endswith('.manage') for p in m.role.capabilities)
                              for m in Membership.objects.filter(user=request.user, active=True).select_related('role'))
                      and not MFADevice.objects.filter(user=request.user, confirmed=True).exists()):
                    return redirect('security')
        return self.get_response(request)


class HeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        response['Cache-Control'] = 'no-store'
        response['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
        return response
