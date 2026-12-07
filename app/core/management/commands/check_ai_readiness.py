"""Read-only configuration checks; no provider requests or claims of acceptance."""
import json
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from app.billing.metering import tariff, BudgetError


class Command(BaseCommand):
    help = 'Check AI cost and claim configuration without calling the provider.'

    def handle(self, *args, **options):
        failures = []
        if not settings.AI_FEATURES_ENABLED:
            failures.append('ai_disabled')
        if settings.CHAT_MODEL not in settings.MODEL_ALLOWLIST:
            failures.append('chat_model_not_allowed')
        if not settings.AI_CLAIM_CONTRACT_ENABLED:
            failures.append('claim_contract_disabled')
        if not settings.CHAT_STRUCTURED_OUTPUT:
            failures.append('structured_output_disabled')
        if not settings.AI_BUDGET_ENFORCEMENT:
            failures.append('cost_enforcement_disabled')
        operations = [('chat', settings.CHAT_MODEL)]
        if settings.SEMANTIC_SEARCH_ENABLED:
            operations.append(('embedding', settings.EMBEDDING_MODEL))
        if settings.RERANK_ENABLED:
            operations.append(('rerank', settings.RERANK_MODEL))
        currencies = set()
        for operation, model in operations:
            try:
                currency, _, _ = tariff(operation, model)
                currencies.add(currency)
            except BudgetError:
                failures.append(f'invalid_tariff:{operation}:{model}')
        if len(currencies) > 1:
            failures.append('tariff_currency_mismatch')
        self.stdout.write(json.dumps({'model': settings.CHAT_MODEL,
            'configuration_ready': not failures, 'blockers': failures,
            'human_quality_accepted': False, 'production_accepted': False,
            'scope': 'configuration only; organization budgets and provider invoices require separate review'}, ensure_ascii=False))
        if failures:
            raise CommandError('AI configuration has unresolved blockers.')
