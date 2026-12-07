from django.conf import settings
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse
from app.core.models import ExternalIdentity, MFADevice
from .security import complete_login
import time


def client():
    if not settings.OIDC_ENABLED:
        raise Http404
    from authlib.integrations.django_client import OAuth
    oauth = OAuth()
    return oauth.register('enterprise', client_id=settings.OIDC_CLIENT_ID,
        client_secret=settings.OIDC_CLIENT_SECRET,
        server_metadata_url=settings.OIDC_ISSUER_URL.rstrip('/') + '/.well-known/openid-configuration',
        client_kwargs={'scope': 'openid email profile', 'code_challenge_method': 'S256'})


def start(request):
    return client().authorize_redirect(request, request.build_absolute_uri(reverse('oidc-callback')))


def callback(request):
    provider = client()
    try:
        token = provider.authorize_access_token(request)
        claims = token.get('userinfo')
        if not claims or claims.get('iss') != settings.OIDC_ISSUER_URL:
            raise ValueError('Invalid issuer')
        identity = ExternalIdentity.objects.select_related('user').get(issuer=claims['iss'], subject=claims['sub'], user__is_active=True)
    except Exception:
        # Never include provider errors, tokens or claims in the response.
        from django.contrib import messages
        messages.error(request, 'ورود سازمانی تأیید نشد یا حساب به هویت سازمانی متصل نیست.')
        return redirect('login')
    if MFADevice.objects.filter(user=identity.user, confirmed=True).exists():
        request.session.cycle_key()
        request.session['pending_auth'] = {'user_id': identity.user_id, 'time': time.time()}
        return redirect('mfa-login')
    complete_login(request, identity.user)
    return redirect('home')
