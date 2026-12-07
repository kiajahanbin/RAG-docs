from datetime import timedelta
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from app.core.models import Budget, Invoice, LedgerEntry, Reservation
from app.documents.services import audit
from app.tenancy.services import require_capability
from .periods import advance_locked


@transaction.atomic
def reserve(organization_id, key, amount):
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        raise ValidationError('مبلغ رزرو نامعتبر است.')
    if not isinstance(key, str) or not key.strip() or len(key) > 160:
        raise ValidationError('شناسهٔ رزرو نامعتبر است.')
    budget = Budget.objects.select_for_update().get(organization_id=organization_id)
    advance_locked(budget)
    existing = Reservation.objects.filter(organization_id=organization_id, key=key).first()
    if existing:
        if existing.amount_minor != amount:
            raise ValidationError('کلید تکراری با مبلغ متفاوت مجاز نیست.')
        return existing
    if budget.spent_minor + budget.reserved_minor + amount > budget.limit_minor:
        raise ValidationError('بودجهٔ کافی وجود ندارد.')
    budget.reserved_minor += amount
    budget.save(update_fields=['reserved_minor'])
    return Reservation.objects.create(organization_id=organization_id, key=key, amount_minor=amount,
        expires_at=timezone.now() + timedelta(hours=24))


@transaction.atomic
def settle(reservation_id, actual_amount=None, unknown=False):
    if not isinstance(unknown, bool) or (unknown and actual_amount is not None):
        raise ValidationError('مصرف نامعلوم نباید هم‌زمان مبلغ قطعی داشته باشد.')
    reference = Reservation.objects.get(pk=reservation_id)
    budget = Budget.objects.select_for_update().get(organization_id=reference.organization_id)
    advance_locked(budget)
    reservation = Reservation.objects.select_for_update().get(pk=reservation_id)
    if reservation.status in {'SETTLED', 'RELEASED'}:
        # Late transport failures cannot undo a confirmed settlement. Repeated
        # confirmations must match the immutable amount already recorded.
        if not unknown:
            entry = LedgerEntry.objects.filter(
                organization_id=reservation.organization_id,
                key=f'reservation:{reservation.id}', kind='PROVIDER_COST').first()
            if (isinstance(actual_amount, bool) or not isinstance(actual_amount, int)
                    or entry is None or entry.amount_minor != actual_amount):
                raise ValidationError('مبلغ تسویه با مصرف قطعی ثبت‌شده متفاوت است.')
        return reservation
    if unknown:
        reservation.status = 'UNKNOWN'
        reservation.save(update_fields=['status'])
        return reservation
    if actual_amount is None or isinstance(actual_amount, bool) or not isinstance(actual_amount, int) or not 0 <= actual_amount <= reservation.amount_minor:
        raise ValidationError('مصرف واقعی باید در سقف رزرو باشد.')
    budget.reserved_minor -= reservation.amount_minor
    budget.spent_minor += actual_amount
    budget.save(update_fields=['reserved_minor', 'spent_minor'])
    reservation.status = 'SETTLED' if actual_amount else 'RELEASED'
    reservation.save(update_fields=['status'])
    LedgerEntry.objects.get_or_create(organization_id=reservation.organization_id, key=f'reservation:{reservation.id}',
        defaults={'kind': 'PROVIDER_COST', 'amount_minor': actual_amount, 'currency': budget.currency, 'reference': str(reservation.id)})
    return reservation


def create_invoice(user, organization_id, amount, currency, description):
    if not settings.BILLING_ENABLED:
        raise ValidationError('صورتحساب غیرفعال است.')
    require_capability(user, organization_id, 'billing.manage')
    if amount <= 0 or currency not in {'IRR', 'USD', 'EUR'} or not description.strip() or len(description) > 500:
        raise ValidationError('اطلاعات صورتحساب نامعتبر است.')
    invoice = Invoice.objects.create(organization_id=organization_id, amount_minor=amount, currency=currency, description=description)
    audit(organization_id, user, 'invoice.create', invoice.id)
    return invoice


@transaction.atomic
def record_receipt(user, organization_id, invoice_id, bank_reference):
    if not settings.BILLING_ENABLED:
        raise ValidationError('صورتحساب غیرفعال است.')
    require_capability(user, organization_id, 'billing.manage')
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id, organization_id=organization_id)
    if not bank_reference.strip() or len(bank_reference) > 120:
        raise ValidationError('شناسهٔ دریافت معتبر لازم است.')
    if invoice.status == 'PAID':
        return invoice
    key = f'receipt:{bank_reference}'
    if LedgerEntry.objects.filter(organization_id=organization_id, key=key).exists():
        raise ValidationError('این شناسهٔ دریافت قبلاً ثبت شده است.')
    LedgerEntry.objects.create(organization_id=organization_id, key=key, kind='MANUAL_RECEIPT',
        amount_minor=invoice.amount_minor, currency=invoice.currency, reference=str(invoice.id))
    invoice.status = 'PAID'
    invoice.save(update_fields=['status'])
    audit(organization_id, user, 'invoice.paid', invoice.id)
    return invoice
