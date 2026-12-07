"""Opt-in provider accounting. Rates are operator-supplied, never guessed.

Reservations use explicit configured per-call ceilings. Unknown usage or usage
above a ceiling retains the reservation for reconciliation, never silently drops
cost. The ceiling is an accounting control, not a provider-side spending limit.
"""
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import connection

from app.core.models import Budget, Reservation
from app.tenancy.context import database_context
from .services import reserve, settle


class BudgetError(ValidationError):
    pass


def tariff(operation, model, configured=None):
    try:
        row = configured if configured is not None else settings.AI_TARIFFS[f'{operation}:{model}']
        currency = row['currency']
        if currency not in {'USD', 'IRR', 'EUR'}:
            raise ValueError()
        names = ('request',) if operation == 'rerank' else ('input_per_million', 'output_per_million')
        rates = {name: Decimal(str(row[name])) for name in names}
        cache_fields = ('cache_read_per_million', 'cache_write_per_million')
        cache_enabled = any(name in row for name in (*cache_fields, 'cache_usage'))
        if cache_enabled:
            if operation not in {'chat', 'embedding'} or row.get('cache_usage') not in {
                    'prompt_includes_cache', 'prompt_excludes_creation'}:
                raise ValueError()
            rates.update({name: Decimal(str(row[name])) for name in cache_fields})
        ceiling = row['reservation_minor']
        if type(ceiling) is not int or not 0 < ceiling <= 9999999999999999:
            raise ValueError()
        if any(not value.is_finite() or value < 0 for value in rates.values()):
            raise ValueError()
        if cache_enabled:
            rates['cache_usage'] = row['cache_usage']
        return currency, ceiling, rates
    except (KeyError, TypeError, ValueError, InvalidOperation):
        raise BudgetError('تعرفه و سقف رزرو معتبر برای این مدل ثبت نشده است؛ تماس AI انجام نشد.') from None


def cache_counts(usage, required=False):
    """Accept explicit agreeing counters; never infer provider cache semantics."""
    details = usage.get('prompt_tokens_details')
    if details is None:
        details = {}
    if not isinstance(details, dict):
        raise ValueError('Invalid prompt token details')
    billing = usage.get('billing_usage')
    if billing is None:
        billing = {}
    if not isinstance(billing, dict):
        raise ValueError('Invalid billing usage')
    claude = billing.get('claude_usage')
    if claude is None:
        claude = {}
    if not isinstance(claude, dict):
        raise ValueError('Invalid Claude billing usage')
    def counter(pairs):
        values = [row[key] for row,key in pairs if key in row and row[key] is not None]
        if not values:
            if required:
                raise ValueError('Missing cache counter')
            return 0
        if any(type(value) is not int or value < 0 for value in values) or len(set(values)) != 1:
            raise ValueError('Invalid or conflicting cache counters')
        return values[0]
    read = counter([(details,'cached_tokens'), (usage,'cache_read_input_tokens'),
                    (claude,'cache_read_input_tokens')])
    written = counter([(details,'cache_write_tokens'), (details,'cache_creation_tokens'),
                       (details,'cached_creation_tokens'),
                       (usage,'cache_creation_input_tokens'), (claude,'cache_creation_input_tokens')])
    # TTL-specific prices cannot be represented by this single write rate.
    # GapGPT places Anthropic counters inside billing_usage and may also expose
    # TTL counters at the top level. Never settle these using a generic rate.
    for source in (usage, claude):
        creation = source.get('cache_creation')
        if creation is not None:
            if not isinstance(creation, dict) or any(
                    type(value) is not int or value != 0 for value in creation.values()):
                raise ValueError('TTL-specific cache creation requires reconciliation')
        for key in ('claude_cache_creation_5_m_tokens', 'claude_cache_creation_1_h_tokens'):
            value = source.get(key)
            if value is not None and (type(value) is not int or value != 0):
                raise ValueError('TTL-specific cache creation requires reconciliation')
    return read, written


def cost_minor(operation, currency, rates, usage):
    if operation == 'rerank':
        value = rates['request']
    else:
        if hasattr(usage, 'model_dump'):
            usage = usage.model_dump()
        if not isinstance(usage, dict):
            raise ValueError('Missing provider usage')
        incoming = usage.get('prompt_tokens')
        outgoing = 0 if operation == 'embedding' else usage.get('completion_tokens')
        if any(type(count) is not int or count < 0 for count in (incoming, outgoing)):
            raise ValueError('Invalid provider usage')
        mode = rates.get('cache_usage')
        read, written = cache_counts(usage, required=bool(mode))
        if mode:
            plain = incoming - read - (written if mode == 'prompt_includes_cache' else 0)
            if plain < 0:
                raise ValueError('Cache counts exceed prompt tokens')
            input_cost = (rates['input_per_million'] * plain + rates['cache_read_per_million'] * read
                          + rates['cache_write_per_million'] * written)
        else:
            if written or read > incoming:
                raise ValueError('Unconfigured cache writes or invalid cache read count')
            # Legacy pricing keeps cache reads at full input price conservatively.
            input_cost = rates['input_per_million'] * incoming
        value = (input_cost + rates['output_per_million'] * outgoing) / Decimal(1000000)
    return int((value * (1 if currency == 'IRR' else 100)).to_integral_value(rounding=ROUND_CEILING))


def metered_call(user, organization_id, operation, model, callback, usage=lambda result: result.usage, configured_tariff=None, provider_id=None):
    if not settings.AI_BUDGET_ENFORCEMENT:
        return callback()
    if user is None or organization_id is None:
        raise BudgetError('برای ثبت هزینه، سازمان و کاربر درخواست باید مشخص باشند.')
    if connection.in_atomic_block and any(not getattr(block, '_from_testcase', False)
                                         for block in connection.atomic_blocks):
        raise BudgetError('تماس AI باید بیرون تراکنش پایگاه داده انجام شود.')
    currency, ceiling, rates = tariff(operation, model,configured_tariff)
    with database_context(organization_id, user.pk, 'document.query'):
        budget = Budget.objects.select_for_update().filter(organization_id=organization_id).first()
        if budget is None or budget.currency != currency:
            raise BudgetError('بودجهٔ سازمان و واحد تعرفهٔ مدل باید توسط مدیر تنظیم شوند.')
        if Reservation.objects.filter(organization_id=organization_id, status='UNKNOWN').exists():
            raise BudgetError('هزینهٔ یک درخواست قبلی نامعلوم است؛ مدیر باید آن را تطبیق و تسویه کند.')
        try:
            reservation = reserve(organization_id, f'ai:{operation}:{uuid4()}', ceiling)
        except ValidationError as exc:
            raise BudgetError(exc.messages) from None
        reservation.pricing_snapshot = {'operation':operation, 'model':model, 'currency':currency,
            'rates':{key:str(value) for key,value in rates.items()}, 'reservation_minor':ceiling}
        if provider_id:
            reservation.pricing_snapshot['provider_connection']=str(provider_id)
        reservation.save(update_fields=['pricing_snapshot'])
    try:
        result = callback()
    except Exception as exc:
        # Even a provider error can be billed. Keep the hold until reconciled.
        with database_context(organization_id, user.pk, 'document.query'):
            reservation.pricing_snapshot['review_reason']='provider_error'
            reservation.pricing_snapshot['error_type']=type(exc).__name__
            reservation.save(update_fields=['pricing_snapshot'])
            settle(reservation.pk, unknown=True)
        raise
    try:
        measured = usage(result)
        if hasattr(measured,'model_dump'):
            measured = measured.model_dump()
        amount = cost_minor(operation, currency, rates, measured)
        if operation != 'rerank':
            read, written = cache_counts(measured,required=bool(rates.get('cache_usage')))
            reservation.pricing_snapshot['token_counts'] = {
                'prompt':measured['prompt_tokens'],
                'completion':0 if operation=='embedding' else measured['completion_tokens'],
                'cache_read':read,'cache_write':written}
        reservation.pricing_snapshot['calculated_minor']=amount
        if amount > ceiling:
            raise ValueError('Reported cost exceeds reserved ceiling')
    except (ValueError, TypeError, KeyError, AttributeError, InvalidOperation):
        with database_context(organization_id, user.pk, 'document.query'):
            reservation.pricing_snapshot['review_reason']='usage_missing_invalid_or_above_reservation'
            reservation.save(update_fields=['pricing_snapshot'])
            settle(reservation.pk, unknown=True)
        # The response remains useful; the reserved money must not be released.
    else:
        with database_context(organization_id, user.pk, 'document.query'):
            reservation.save(update_fields=['pricing_snapshot'])
            settle(reservation.pk, actual_amount=amount)
    return result
