"""Explicit, audited reconciliation of confirmed provider charges."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from app.core.lifecycle import authorize, record
from app.core.models import Budget, LedgerEntry, Reservation
from app.tenancy.context import database_context
from .periods import advance_locked


@transaction.atomic
def reconcile(actor, reservation_id, amount, currency, reference, reason):
    authorize(actor, reason)
    if type(amount) is not int or not 0 <= amount <= 9999999999999999:
        raise ValidationError('مبلغ قطعی معتبر لازم است.')
    if not isinstance(reference, str) or not 3 <= len(reference.strip()) <= 160:
        raise ValidationError('شناسهٔ قابل پیگیری ارائه‌دهنده لازم است.')
    with database_context(None, actor.pk, platform=True):
        original = Reservation.objects.get(pk=reservation_id)
        budget = Budget.objects.select_for_update().get(organization_id=original.organization_id)
        advance_locked(budget)
        item = Reservation.objects.select_for_update().get(pk=reservation_id)
        if currency != budget.currency or item.pricing_snapshot.get('currency', currency) != currency:
            raise ValidationError('واحد مبلغ با بودجه و رزرو همخوان نیست.')
        previous = item.pricing_snapshot.get('reconciliation')
        if previous:
            if (previous['amount_minor'], previous['currency'], previous['reference']) != (amount, currency, reference.strip()):
                raise ValidationError('تطبیق قطعی قبلی قابل بازنویسی نیست.')
            return item
        if item.status != 'UNKNOWN':
            raise ValidationError('فقط هزینهٔ نامعلوم قابل تطبیق است.')
        if budget.reserved_minor < item.amount_minor:
            raise ValidationError('دفتر رزرو ناسازگار است؛ بررسی عملیاتی لازم است.')
        # Record actual debt even above the limit; reserve() then blocks new spend.
        budget.reserved_minor -= item.amount_minor
        budget.spent_minor += amount
        budget.save(update_fields=['reserved_minor', 'spent_minor'])
        LedgerEntry.objects.create(organization_id=item.organization_id,
            key=f'reservation:{item.pk}', kind='PROVIDER_COST', amount_minor=amount,
            currency=currency, reference=str(item.pk))
        item.pricing_snapshot = {**item.pricing_snapshot, 'reconciliation': {
            'amount_minor': amount, 'currency': currency, 'reference': reference.strip(),
            'actor_id': actor.pk, 'at': timezone.now().isoformat(), 'reason': reason.strip()}}
        item.status = 'SETTLED' if amount else 'RELEASED'
        item.save(update_fields=['pricing_snapshot', 'status'])
        record(actor, 'ai.cost.reconcile', item.pk, reason)
        return item
