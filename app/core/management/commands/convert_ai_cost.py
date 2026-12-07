import json
from decimal import Decimal, InvalidOperation
from django.core.management.base import BaseCommand, CommandError
from app.billing.exchange import current_quote, convert, QuoteUnavailable


class Command(BaseCommand):
    help = 'Convert a reference amount using free public quotes; does not alter tariffs or balances.'

    def add_arguments(self, parser):
        parser.add_argument('amount')
        parser.add_argument('--currency', choices=['USDT', 'USD', 'IRT'], default='USDT')

    def handle(self, *args, **options):
        try:
            amount = Decimal(options['amount'])
            if not amount.is_finite() or amount < 0:
                raise ValueError('Invalid amount')
            quote = current_quote()
            result = convert(amount, options['currency'], quote)
        except (QuoteUnavailable, InvalidOperation, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(json.dumps({'input': str(amount), 'currency': options['currency'],
            'converted': result, 'quote': quote, 'ledger_changed': False}, ensure_ascii=False))
