from decimal import Decimal,InvalidOperation
from django.core.exceptions import ValidationError
from django.db import transaction
from app.core.models import Budget,LedgerEntry,Organization
from app.core.lifecycle import authorize,record

@transaction.atomic
def save_budget(actor,organization,amount,currency,reason):
    authorize(actor,reason)
    if currency not in {'USD','IRR','EUR'}:
        raise ValidationError('واحد پول نامعتبر است.')
    try:
        value=Decimal(str(amount))
        units=value*(1 if currency=='IRR' else 100)
        if not units.is_finite() or units<0 or units!=units.to_integral_value() or units>9999999999999999:
            raise ValueError()
    except (InvalidOperation,ValueError,TypeError):
        raise ValidationError('مبلغ بودجه نامعتبر است؛ ریال باید عدد صحیح باشد.') from None
    Organization.objects.select_for_update().get(pk=organization.pk)
    budget=Budget.objects.select_for_update().filter(organization=organization).first()
    if budget:
        from app.billing.periods import advance_locked
        advance_locked(budget)
        if budget.currency!=currency and (budget.spent_minor or budget.reserved_minor or LedgerEntry.objects.filter(organization=organization).exists()):
            raise ValidationError('واحد بودجهٔ دارای مصرف یا رزرو قابل تغییر نیست.')
        if units<budget.spent_minor+budget.reserved_minor:
            raise ValidationError('سقف بودجه نمی‌تواند کمتر از مصرف ثبت‌شده و رزرو جاری باشد.')
        before=f'{budget.limit_minor} {budget.currency}'
    else:
        from app.billing.periods import current_month
        budget=Budget(organization=organization,period_start=current_month())
        before='unset'
    budget.limit_minor=int(units);budget.currency=currency;budget.full_clean();budget.save()
    record(actor,'organization.budget.update',organization.pk,
        f'{reason[:200]} | {before} -> {budget.limit_minor} {currency}')
    return budget
