import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.sessions.models import Session
from django.db import transaction
from django.core.exceptions import ValidationError
from django.utils import timezone
from app.core.models import AccountSession, Challenge, LoginThrottle, MFADevice, RecoveryCode


def cipher():
    from cryptography.fernet import Fernet
    key = settings.SECURITY_ENCRYPTION_KEY or base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode()).digest())
    return Fernet(key)


def totp(secret, counter):
    digest = hmac.new(base64.b32decode(secret), struct.pack('>Q', counter), hashlib.sha1).digest()
    offset = digest[-1] & 15
    return f'{(struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7fffffff) % 1000000:06d}'


@transaction.atomic
def attempt_allowed(key, limit=10):
    digest = hashlib.sha256(key.encode()).hexdigest()
    bucket, _ = LoginThrottle.objects.select_for_update().get_or_create(key=digest)
    if timezone.now() - bucket.window_start >= timedelta(minutes=15):
        bucket.failures, bucket.window_start = 0, timezone.now()
    allowed = bucket.failures < limit
    bucket.failures += 1
    bucket.save()
    return allowed


@transaction.atomic
def begin_enrollment(user):
    existing = MFADevice.objects.select_for_update().filter(user=user).first()
    if existing and existing.confirmed:
        raise ValueError('تأیید دومرحله‌ای از قبل فعال است.')
    secret = base64.b32encode(secrets.token_bytes(20)).decode()
    MFADevice.objects.update_or_create(user=user, defaults={
        'encrypted_secret': cipher().encrypt(secret.encode()).decode(), 'last_counter': -1})
    return secret


@transaction.atomic
def verify_mfa(user, code, enrollment=False):
    if not attempt_allowed(f'mfa:{user.pk}'):
        return False
    device = MFADevice.objects.select_for_update().filter(user=user).first()
    if not device or (not enrollment and not device.confirmed):
        return False
    code = code.strip()
    if not enrollment and len(code) > 6:
        recovery = RecoveryCode.objects.select_for_update().filter(user=user,
            digest=hashlib.sha256(code.encode()).hexdigest(), used_at__isnull=True).first()
        if recovery:
            recovery.used_at = timezone.now()
            recovery.save(update_fields=['used_at'])
            return True
        return False
    secret = cipher().decrypt(device.encrypted_secret.encode()).decode()
    now = int(time.time()) // 30
    for counter in range(now - 1, now + 2):
        if counter > device.last_counter and hmac.compare_digest(totp(secret, counter), code):
            device.last_counter, device.confirmed = counter, True
            device.save(update_fields=['last_counter', 'confirmed'])
            return True
    return False


@transaction.atomic
def create_recovery_codes(user):
    RecoveryCode.objects.filter(user=user).delete()
    codes = [secrets.token_hex(12) for _ in range(10)]
    RecoveryCode.objects.bulk_create([RecoveryCode(user=user, digest=hashlib.sha256(code.encode()).hexdigest()) for code in codes])
    return codes


def issue_challenge(request, action):
    from .captcha import new_answer, render_image, render_audio
    from django.urls import reverse
    if not request.session.session_key:
        request.session.create()
    session_digest = hashlib.sha256(request.session.session_key.encode()).hexdigest()
    if (not attempt_allowed('captcha-session:' + session_digest, limit=30)
            or not attempt_allowed('captcha-ip:' + request.META.get('REMOTE_ADDR', ''), limit=200)):
        raise ValidationError('صدور کد ورود موقتاً محدود شده است.')
    # A refresh invalidates this session's previous challenge, not other sessions.
    Challenge.objects.filter(session_digest=session_digest, action=action).delete()
    answer = new_answer()
    challenge = Challenge.objects.create(action=action, session_digest=session_digest,
        answer_digest=hashlib.sha256(answer.encode()).hexdigest(), image=render_image(answer), audio=render_audio(answer),
        expires_at=timezone.now() + timedelta(minutes=5))
    return challenge.id, reverse('captcha-image', args=[challenge.id])


@transaction.atomic
def consume_challenge(request, identifier, answer, action):
    try:
        challenge = Challenge.objects.select_for_update().get(pk=identifier)
    except (Challenge.DoesNotExist, ValueError, ValidationError):
        return False
    if (challenge.consumed_at or challenge.action != action
            or not hmac.compare_digest(challenge.session_digest,
                hashlib.sha256((request.session.session_key or '').encode()).hexdigest())):
        return False
    # Every attempt consumes the challenge, including a wrong answer.
    challenge.consumed_at = timezone.now()
    challenge.image = b''
    challenge.audio = b''
    challenge.save(update_fields=['consumed_at', 'image', 'audio'])
    from app.retrieval.text import normalize
    candidate = normalize(answer).strip().upper()
    return (challenge.expires_at > timezone.now() and len(candidate) == 6
        and hmac.compare_digest(challenge.answer_digest, hashlib.sha256(candidate.encode()).hexdigest()))


@transaction.atomic
def complete_login(request, user, mfa=False):
    get_user_model().objects.select_for_update().get(pk=user.pk, is_active=True)
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    request.session['born'] = request.session['last'] = time.time()
    request.session['password_at'] = time.time()
    if mfa:
        request.session['mfa_at'] = time.time()
    request.session.save()
    AccountSession.objects.update_or_create(session_key=request.session.session_key,
        defaults={'user': user, 'device': request.META.get('HTTP_USER_AGENT', '')[:200]})
    active = list(AccountSession.objects.filter(user=user, revoked_at__isnull=True).order_by('-created_at'))
    for record in active[settings.MAX_CONCURRENT_SESSIONS:]:
        record.revoked_at = timezone.now()
        record.save(update_fields=['revoked_at'])
        Session.objects.filter(session_key=record.session_key).delete()


def rotate_session(request):
    old_key = request.session.session_key
    request.session.cycle_key()
    AccountSession.objects.filter(user=request.user, session_key=old_key).update(
        session_key=request.session.session_key, last_seen=timezone.now())


def recent_mfa(request):
    return request.user.is_authenticated and time.time() - request.session.get('mfa_at', 0) < 600
