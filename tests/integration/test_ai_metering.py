from types import SimpleNamespace
from unittest.mock import Mock
from django.test import SimpleTestCase, TestCase, override_settings
from app.billing.metering import BudgetError, cache_counts, metered_call
from app.core.models import Budget, Reservation, LedgerEntry
from tests.integration.test_vertical_slice import VerticalSliceFixtures


TARIFFS = {
    'chat:test': {'currency':'USD','reservation_minor':80,'input_per_million':'2','output_per_million':'4'},
    'embedding:test': {'currency':'USD','reservation_minor':80,'input_per_million':'2','output_per_million':'0'},
    'rerank:test': {'currency':'USD','reservation_minor':80,'request':'0.15'},
}


@override_settings(AI_BUDGET_ENFORCEMENT=True, AI_TARIFFS=TARIFFS)
class AIMeteringTests(VerticalSliceFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.budget=Budget.objects.create(organization=self.org,limit_minor=100,currency='USD')

    def call(self, callback, operation='chat', model='test'):
        return metered_call(self.owner,self.org.pk,operation,model,callback)

    def test_success_charges_usage_and_releases_remaining_hold(self):
        response=SimpleNamespace(usage={'prompt_tokens':10000,'completion_tokens':10000})
        self.assertIs(self.call(lambda: response),response)
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.spent_minor,self.budget.reserved_minor),(6,0))
        self.assertEqual(LedgerEntry.objects.get().amount_minor,6)

    def test_blocked_before_network(self):
        callback=Mock()
        self.budget.limit_minor=79;self.budget.save()
        with self.assertRaises(BudgetError):self.call(callback)
        callback.assert_not_called()
        self.assertFalse(Reservation.objects.exists())

    def test_missing_tariff_currency_or_budget_blocks_network(self):
        callback=Mock()
        with self.assertRaises(BudgetError):self.call(callback,model='missing')
        self.budget.currency='IRR';self.budget.save()
        with self.assertRaises(BudgetError):self.call(callback)
        self.budget.delete()
        with self.assertRaises(BudgetError):self.call(callback)
        callback.assert_not_called()

    def test_unknown_usage_holds_money_and_blocks_following_call(self):
        self.call(lambda: SimpleNamespace(usage=None))
        self.assertEqual(Reservation.objects.get().status,'UNKNOWN')
        callback=Mock()
        with self.assertRaises(BudgetError):self.call(callback)
        callback.assert_not_called()
        self.budget.refresh_from_db()
        self.assertEqual(self.budget.reserved_minor,80)

    def test_transport_failure_preserves_original_error_and_hold(self):
        with self.assertRaises(TimeoutError):self.call(Mock(side_effect=TimeoutError()))
        self.assertEqual(Reservation.objects.get().status,'UNKNOWN')
        self.assertFalse(LedgerEntry.objects.exists())

    def test_usage_above_ceiling_requires_reconciliation(self):
        self.call(lambda: SimpleNamespace(usage={'prompt_tokens':1000000,'completion_tokens':1000000}))
        self.assertEqual(Reservation.objects.get().status,'UNKNOWN')
        self.assertFalse(LedgerEntry.objects.exists())

    def test_unconfigured_cache_write_retains_hold(self):
        self.call(lambda: SimpleNamespace(usage={'prompt_tokens':10000,'completion_tokens':0,
            'cache_creation_input_tokens':2000}))
        self.assertEqual(Reservation.objects.get().status,'UNKNOWN')
        self.budget.refresh_from_db()
        self.assertEqual(self.budget.reserved_minor,80)
        self.assertFalse(LedgerEntry.objects.exists())

    @override_settings(AI_TARIFFS={'chat:test':{'currency':'USD','reservation_minor':80,
        'input_per_million':'2','output_per_million':'10','cache_read_per_million':'.1',
        'cache_write_per_million':'2','cache_usage':'prompt_includes_cache'}})
    def test_gapgpt_hour_cache_cannot_settle_at_generic_write_rate(self):
        # Shape observed in live GapGPT usage; wrapper output_tokens is a
        # placeholder, while canonical completion_tokens carries the output.
        response = SimpleNamespace(usage={
            'prompt_tokens':32914, 'completion_tokens':20, 'output_tokens':0,
            'prompt_tokens_details':{'cached_tokens':0,'cache_write_tokens':32910,
                                     'cached_creation_tokens':32910},
            'billing_usage':{'source':'claude_messages','semantic':'anthropic',
                'claude_usage':{'input_tokens':4,'output_tokens':20,
                    'cache_read_input_tokens':0,'cache_creation_input_tokens':32910,
                    'cache_creation':{'ephemeral_1h_input_tokens':32910}}}})
        self.assertIs(self.call(lambda: response), response)
        reservation = Reservation.objects.get()
        self.assertEqual(reservation.status, 'UNKNOWN')
        self.assertNotIn('calculated_minor', reservation.pricing_snapshot)
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.spent_minor,self.budget.reserved_minor), (0,80))
        self.assertFalse(LedgerEntry.objects.exists())
        callback = Mock()
        with self.assertRaises(BudgetError):
            self.call(callback)
        callback.assert_not_called()

    @override_settings(AI_TARIFFS={'chat:test':{'currency':'USD','reservation_minor':80,
        'input_per_million':'2','output_per_million':'10','cache_read_per_million':'.2',
        'cache_write_per_million':'4','cache_usage':'prompt_includes_cache'}})
    def test_cache_cost_and_semantics_are_preserved_in_snapshot(self):
        self.call(lambda: SimpleNamespace(usage={'prompt_tokens':100000,'completion_tokens':1000,
            'prompt_tokens_details':{'cached_tokens':60000,'cache_write_tokens':20000}}))
        reservation=Reservation.objects.get()
        self.assertEqual(reservation.pricing_snapshot['calculated_minor'],15)
        self.assertEqual(reservation.pricing_snapshot['rates']['cache_usage'],'prompt_includes_cache')
        self.assertEqual(reservation.pricing_snapshot['token_counts'],{
            'prompt':100000,'completion':1000,'cache_read':60000,'cache_write':20000})
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.spent_minor,self.budget.reserved_minor),(15,0))

    def test_embedding_and_flat_rerank_charge(self):
        self.call(lambda: SimpleNamespace(usage={'prompt_tokens':10000}),'embedding')
        metered_call(self.owner,self.org.pk,'rerank','test',lambda: [0],usage=lambda result:None)
        self.budget.refresh_from_db()
        self.assertEqual(self.budget.spent_minor,17)

    @override_settings(AI_BUDGET_ENFORCEMENT=False)
    def test_disabled_preserves_existing_behavior(self):
        self.assertEqual(self.call(lambda: 'answer'),'answer')
        self.assertFalse(Reservation.objects.exists())

    @override_settings(AI_TARIFFS={'chat:test':{'currency':'USD','reservation_minor':True,'input_per_million':'NaN','output_per_million':'4'}})
    def test_invalid_tariff_blocks_network(self):
        callback=Mock()
        with self.assertRaises(BudgetError):self.call(callback)
        callback.assert_not_called()


class ProviderCacheCounterTests(SimpleTestCase):
    def test_nested_counts_and_creation_alias_are_recognized(self):
        self.assertEqual(cache_counts({'billing_usage':{'claude_usage':{
            'cache_read_input_tokens':3,'cache_creation_input_tokens':7}}}), (3,7))
        self.assertEqual(cache_counts({'prompt_tokens_details':{
            'cached_tokens':0,'cached_creation_tokens':7}}), (0,7))

    def test_conflicts_and_malformed_nested_usage_are_rejected(self):
        cases = [
            {'billing_usage':[]},
            {'billing_usage':{'claude_usage':[]}},
            {'prompt_tokens_details':{'cache_write_tokens':2,'cached_creation_tokens':3}},
            {'prompt_tokens_details':{'cached_tokens':1},
             'billing_usage':{'claude_usage':{'cache_read_input_tokens':2}}},
            {'billing_usage':{'claude_usage':{'cache_creation_input_tokens':True}}},
        ]
        for usage in cases:
            with self.subTest(usage=usage), self.assertRaises(ValueError):
                cache_counts(usage)

    def test_ttl_counters_cannot_bypass_reconciliation(self):
        for source in (
                {'cache_creation':{'ephemeral_1h_input_tokens':7}},
                {'cache_creation':{'ephemeral_5m_input_tokens':7}},
                {'claude_cache_creation_1_h_tokens':7},
                {'claude_cache_creation_5_m_tokens':7},
                {'cache_creation':[]},
                {'claude_cache_creation_1_h_tokens':True}):
            for usage in (source, {'billing_usage':{'claude_usage':source}}):
                with self.subTest(usage=usage), self.assertRaises(ValueError):
                    cache_counts(usage)

    def test_zero_ttl_placeholders_preserve_existing_behavior(self):
        self.assertEqual(cache_counts({'claude_cache_creation_1_h_tokens':0,
            'billing_usage':{'claude_usage':{'cache_creation':{'ephemeral_1h_input_tokens':0}}}}), (0,0))
