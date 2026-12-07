from decimal import Decimal
from django.test import SimpleTestCase, override_settings
from app.billing.metering import cost_minor, tariff, BudgetError


class CachePricingTests(SimpleTestCase):
    def rates(self,mode='prompt_includes_cache'):
        return {'input_per_million':Decimal('2'),'output_per_million':Decimal('10'),
                'cache_read_per_million':Decimal('.2'),'cache_write_per_million':Decimal('4'),'cache_usage':mode}

    def usage(self):
        return {'prompt_tokens':1000000,'completion_tokens':10000,
                'prompt_tokens_details':{'cached_tokens':600000,'cache_write_tokens':200000}}

    def test_each_token_charged_once_and_rounding_applied_at_end(self):
        # 200K plain + 600K read + 200K write + 10K output = $1.42.
        self.assertEqual(cost_minor('chat','USD',self.rates(),self.usage()),142)
        usage=self.usage();usage['prompt_tokens']=800000
        self.assertEqual(cost_minor('chat','USD',self.rates('prompt_excludes_creation'),usage),142)
        usage={'prompt_tokens':1,'completion_tokens':0,'prompt_tokens_details':{'cached_tokens':1,'cache_write_tokens':0}}
        self.assertEqual(cost_minor('chat','USD',self.rates(),usage),1)

    def test_aliases_must_agree_and_counts_must_fit(self):
        for values in [(-1,0),(True,0),(1.5,0),(900000,200000)]:
            usage=self.usage();usage['prompt_tokens_details']=dict(zip(['cached_tokens','cache_write_tokens'],values))
            with self.subTest(values=values), self.assertRaises(ValueError):
                cost_minor('chat','USD',self.rates(),usage)
        usage=self.usage();usage['cache_creation_input_tokens']=1
        with self.assertRaises(ValueError):cost_minor('chat','USD',self.rates(),usage)
        usage['cache_creation_input_tokens']=200000
        self.assertEqual(cost_minor('chat','USD',self.rates(),usage),142)

    def test_missing_counters_and_unknown_ttl_cannot_silently_settle(self):
        for usage in [{'prompt_tokens':100,'completion_tokens':0},
                      {**self.usage(),'cache_creation':{'ephemeral_1h_input_tokens':200000}}]:
            with self.assertRaises(ValueError):cost_minor('chat','USD',self.rates(),usage)

    def test_legacy_full_input_price_does_not_ignore_cache_writes(self):
        rates=self.rates();del rates['cache_usage']
        with self.assertRaises(ValueError):cost_minor('chat','USD',rates,self.usage())
        usage=self.usage();usage['prompt_tokens_details']['cache_write_tokens']=0
        self.assertEqual(cost_minor('chat','USD',rates,usage),210)

    def test_cache_tariff_requires_both_prices_and_explicit_semantics(self):
        base={'currency':'USD','reservation_minor':500,'input_per_million':'2','output_per_million':'10'}
        for extra in [{'cache_read_per_million':'.2'},
                      {'cache_read_per_million':'.2','cache_write_per_million':'4','cache_usage':'guess'},
                      {'cache_read_per_million':'NaN','cache_write_per_million':'4','cache_usage':'prompt_includes_cache'}]:
            with override_settings(AI_TARIFFS={'chat:test':base|extra}),self.assertRaises(BudgetError):tariff('chat','test')
        extra={'cache_read_per_million':'.2','cache_write_per_million':'4','cache_usage':'prompt_includes_cache'}
        with override_settings(AI_TARIFFS={'chat:test':base|extra}):
            self.assertEqual(tariff('chat','test')[2],self.rates())
