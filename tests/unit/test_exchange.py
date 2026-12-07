from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch, MagicMock
from django.test import SimpleTestCase
from django.core.cache import cache
from app.billing.exchange import current_quote, convert, QuoteUnavailable, CACHE_KEY


class ExchangeTests(SimpleTestCase):
    def setUp(self):
        cache.delete(CACHE_KEY)

    def quote(self):
        return {'fetched_epoch': datetime.now(timezone.utc).timestamp(),
                'usdt_toman': '100000', 'usdt_usd': '0.998'}

    def test_usdt_is_not_assumed_equal_to_usd(self):
        result = convert('1', 'USDT', self.quote())
        self.assertEqual(result['IRT'], '100000.00')
        self.assertEqual(result['USD'], '0.99800000')
        self.assertEqual(convert('100000', 'IRT', self.quote())['USDT'], '1.00000000')
        self.assertEqual(convert('0.998', 'USD', self.quote())['IRT'], '100000.00')

    def test_stale_and_invalid_values_never_convert(self):
        q = self.quote(); q['fetched_epoch'] -= 301
        with self.assertRaises(QuoteUnavailable): convert('1', 'USDT', q)
        for amount in ['NaN', 'Infinity', '-1']:
            with self.assertRaises(ValueError): convert(amount, 'USDT', self.quote())
        with self.assertRaises(ValueError): convert('1', 'UNIT', self.quote())

    @patch('app.billing.exchange.httpx.Client')
    def test_live_quote_converts_rials_and_is_cached(self, client):
        n = MagicMock(); n.json.return_value = {'status':'ok','stats':{'usdt-rls':{'isClosed':False,'latest':'1000000'}}}
        c = MagicMock(); c.json.return_value = {'tether':{'usd':0.998,'last_updated_at':datetime.now(timezone.utc).timestamp()}}
        session = client.return_value.__enter__.return_value
        session.get.side_effect = [n,c]
        q = current_quote()
        self.assertEqual(Decimal(q['usdt_toman']), Decimal('100000'))
        self.assertEqual(current_quote(), q)
        self.assertEqual(session.get.call_count, 2)

    @patch('app.billing.exchange.httpx.Client')
    def test_bad_market_has_no_cached_or_parity_fallback(self, client):
        response = MagicMock(); response.json.return_value = {'status':'error'}
        client.return_value.__enter__.return_value.get.return_value = response
        with self.assertRaises(QuoteUnavailable): current_quote()
        self.assertIsNone(cache.get(CACHE_KEY))
