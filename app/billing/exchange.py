"""Public reference quotes, never a provider tariff or a ledger settlement rate."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import httpx
from django.core.cache import cache

NOBITEX = 'https://apiv2.nobitex.ir/market/stats?srcCurrency=usdt&dstCurrency=rls'
COINGECKO = 'https://api.coingecko.com/api/v3/simple/price?ids=tether&vs_currencies=usd&include_last_updated_at=true'
CACHE_KEY = 'billing:usdt-reference:v1'
MAX_AGE = 300


class QuoteUnavailable(ValueError):
    pass


def positive(value):
    if isinstance(value, bool):
        raise ValueError('Invalid rate')
    number = Decimal(str(value))
    if not number.is_finite() or number <= 0:
        raise ValueError('Invalid rate')
    return number


def current_quote():
    now = datetime.now(timezone.utc)
    cached = cache.get(CACHE_KEY)
    if cached and 0 <= now.timestamp() - cached['fetched_epoch'] < MAX_AGE:
        return cached
    try:
        with httpx.Client(timeout=8, follow_redirects=False) as client:
            n = client.get(NOBITEX); n.raise_for_status()
            c = client.get(COINGECKO); c.raise_for_status()
        market = n.json()
        usd = c.json()['tether']
        row = market['stats']['usdt-rls']
        if market['status'] != 'ok' or row['isClosed'] is not False:
            raise ValueError('Unexpected market')
        # Nobitex rls values are rials; one toman is ten rials.
        toman = positive(row['latest']) / 10
        dollars = positive(usd['usd'])
        fetched = datetime.now(timezone.utc)
        updated = usd['last_updated_at']
        if type(updated) not in (int, float) or not 0 <= fetched.timestamp() - updated < MAX_AGE:
            raise ValueError('Stale USD quote')
        quote = {'usdt_toman': str(toman), 'usdt_usd': str(dollars),
                 'fetched_at': fetched.isoformat(), 'fetched_epoch': fetched.timestamp(),
                 'sources': [NOBITEX, COINGECKO], 'max_age_seconds': MAX_AGE,
                 'kind': 'reference_latest_trade', 'usd_updated_epoch': updated,
                 'provider_market_timestamp': None}
        cache.set(CACHE_KEY, quote, max(1, int(MAX_AGE - (fetched.timestamp() - updated))))
        return quote
    except (httpx.HTTPError, ValueError, KeyError, TypeError, InvalidOperation) as exc:
        raise QuoteUnavailable('نرخ معتبر در دسترس نیست؛ تبدیل انجام نشد. بعداً دوباره تلاش کنید.') from exc


def convert(amount, currency, quote):
    amount = Decimal(str(amount))
    if not amount.is_finite() or amount < 0 or currency not in {'USDT', 'USD', 'IRT'}:
        raise ValueError('Invalid amount or currency')
    age = datetime.now(timezone.utc).timestamp() - quote['fetched_epoch']
    if not 0 <= age < MAX_AGE or not 0 <= datetime.now(timezone.utc).timestamp() - quote.get('usd_updated_epoch', quote['fetched_epoch']) < MAX_AGE:
        raise QuoteUnavailable('نرخ منقضی شده است؛ نرخ تازه دریافت کنید.')
    toman = positive(quote['usdt_toman']); usd = positive(quote['usdt_usd'])
    units = amount if currency == 'USDT' else amount / (usd if currency == 'USD' else toman)
    return {'USDT': format(units, '.8f'), 'USD': format(units * usd, '.8f'),
            'IRT': format(units * toman, '.2f')}
