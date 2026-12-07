"""Gregorian settlement months in Asia/Tehran; unresolved holds never expire."""
from zoneinfo import ZoneInfo
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from app.core.models import Budget, BudgetPeriod


def current_month():
    return timezone.now().astimezone(ZoneInfo('Asia/Tehran')).date().replace(day=1)


def advance_locked(budget):
    """Caller must hold the Budget row lock inside the mutation transaction."""
    target = current_month()
    if budget.period_start is None:
        # Legacy cumulative spending is retained in the adoption month.
        budget.period_start = target
        budget.save(update_fields=['period_start'])
        return budget
    if budget.period_start > target:
        raise ValidationError('زمان دورهٔ بودجه در آینده است؛ ساعت سامانه را بررسی کنید.')
    while budget.period_start < target:
        BudgetPeriod.objects.create(organization_id=budget.organization_id,
            period_start=budget.period_start, limit_minor=budget.limit_minor,
            spent_minor=budget.spent_minor, reserved_minor=budget.reserved_minor,
            currency=budget.currency)
        previous = budget.period_start
        budget.period_start = previous.replace(year=previous.year + 1, month=1) if previous.month == 12 else previous.replace(month=previous.month + 1)
        budget.spent_minor = 0
    budget.save(update_fields=['period_start', 'spent_minor'])
    return budget


@transaction.atomic
def advance(organization_id):
    return advance_locked(Budget.objects.select_for_update().get(organization_id=organization_id))


def advance_due(limit=100):
    ids = list(Budget.objects.filter(Q(period_start__isnull=True) | Q(period_start__lt=current_month()))
        .order_by('pk').values_list('organization_id', flat=True)[:limit])
    for organization_id in ids:
        advance(organization_id)
    return len(ids)
