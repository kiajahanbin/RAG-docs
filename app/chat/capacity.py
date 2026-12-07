"""Persist provider backoff within the existing tenant-scoped attempt ledger."""
import math
from datetime import timedelta
from email.utils import parsedate_to_datetime
from django.utils import timezone
from app.core.models import AIRequestAttempt, ProviderCooldownState
from .services import ChatError


class ProviderCooldown(ChatError):
    def __init__(self, message, retry_after):
        super().__init__(message)
        self.retry_after = retry_after


def retry_deadline(response):
    now = timezone.now()
    value = response.headers.get('retry-after', '')
    try:
        seconds = float(value)
        if not math.isfinite(seconds):
            raise ValueError('Non-finite duration')
    except (ValueError, TypeError):
        try:
            deadline = parsedate_to_datetime(value)
            if deadline.tzinfo is None:
                raise ValueError('Missing timezone')
            seconds = (deadline - now).total_seconds()
        except (ValueError, TypeError, OverflowError):
            seconds = 60
    return now + timedelta(seconds=max(1, min(3600, seconds)))


def record_cooldown(organization_id, model, until):
    # Keep only operational metadata, never another user's conversation text.
    row, _ = ProviderCooldownState.objects.get_or_create(
        organization_id=organization_id, model=model, defaults={'retry_after':until})
    # Conditional update is monotonic even when several requests report 429.
    ProviderCooldownState.objects.filter(pk=row.pk,retry_after__lt=until).update(retry_after=until)


def ensure_capacity(organization_id, model, user_id):
    from app.providers.routing import managed_ready
    if managed_ready('chat',model) is not None:
        # Managed routes have their own shared cooldown per connection.
        return
    # Caller establishes tenant DB context and authorizes the user first.
    until = AIRequestAttempt.objects.filter(message__conversation__organization_id=organization_id,
        message__conversation__owner_id=user_id, model=model, error_code='HTTP_429', retry_after__gt=timezone.now()
        ).order_by('-retry_after').values_list('retry_after', flat=True).first()
    shared = ProviderCooldownState.objects.filter(organization_id=organization_id,model=model,
        retry_after__gt=timezone.now()).values_list('retry_after',flat=True).first()
    until = max(value for value in (until,shared) if value) if until or shared else None
    if until:
        seconds = max(1, math.ceil((until-timezone.now()).total_seconds()))
        raise ProviderCooldown(f'ارائه‌دهنده موقتاً محدودیت ظرفیت یا سهمیه دارد؛ حدود {seconds} ثانیه دیگر دوباره تلاش کنید. درخواست تازه‌ای به مدل ارسال نشد.', until)
