import io
import json
from django.core.management import call_command, CommandError
from django.test import SimpleTestCase, override_settings


@override_settings(AI_FEATURES_ENABLED=True, CHAT_MODEL='test', MODEL_ALLOWLIST=['test'],
    AI_CLAIM_CONTRACT_ENABLED=True, CHAT_STRUCTURED_OUTPUT=True,
    AI_BUDGET_ENFORCEMENT=True, SEMANTIC_SEARCH_ENABLED=False, RERANK_ENABLED=False,
    AI_TARIFFS={'chat:test': {'currency':'IRR','reservation_minor':100,
        'input_per_million':'2','output_per_million':'4'}})
class ReadinessTests(SimpleTestCase):
    def test_valid_configuration_is_not_production_acceptance(self):
        out = io.StringIO()
        call_command('check_ai_readiness', stdout=out)
        report = json.loads(out.getvalue())
        self.assertTrue(report['configuration_ready'])
        self.assertFalse(report['production_accepted'])
        self.assertFalse(report['human_quality_accepted'])

    @override_settings(AI_TARIFFS={}, AI_BUDGET_ENFORCEMENT=False)
    def test_missing_tariff_and_disabled_enforcement_fail(self):
        out = io.StringIO()
        with self.assertRaises(CommandError):
            call_command('check_ai_readiness', stdout=out)
        blockers = json.loads(out.getvalue())['blockers']
        self.assertIn('cost_enforcement_disabled', blockers)
        self.assertIn('invalid_tariff:chat:test', blockers)
