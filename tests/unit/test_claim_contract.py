from unittest import TestCase
from app.chat.claim_contract import render_claims
from app.chat.response_validation import InvalidAnswer

class ClaimContractTests(TestCase):
    def test_contract_covers_ordinary_questions_and_schema_caps_claims(self):
        from app.chat.claim_contract import required_for, claim_schema
        self.assertTrue(required_for('مهلت پرداخت چند روز است؟'))
        self.assertFalse(required_for('  '))
        self.assertEqual(claim_schema(['E1'])['maxItems'], 8)
    def payload(self):
        return {'citations':['a'],'claims':[{'statement':'حکم مشروط','scope':'فقط اشخاص مقیم','exceptions':'شرکت‌ها مستثنا هستند','basis':'inference','evidence_id':'E1','quote':'حکم صرفاً برای اشخاص مقیم است.'}]}
    def test_renders_conditions_exceptions_and_inference(self):
        result=render_claims(self.payload(),{'a':'حکم صرفاً برای اشخاص مقیم است.'},{'E1':'a'})
        for value in ['فقط اشخاص مقیم','شرکت‌ها مستثنا هستند','برداشت از متن']:
            self.assertIn(value,result)
    def test_fabricated_quote_and_uncited_source_rejected(self):
        with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_CLAIM_QUOTE'):
            render_claims(self.payload(),{'a':'متن دیگری است'},{'E1':'a'})
        with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_CLAIM_SOURCE'):
            render_claims(self.payload(),{'b':'حکم صرفاً برای اشخاص مقیم است.'},{'E1':'b'})
    def test_missing_qualifier_rejected(self):
        p=self.payload();p['claims'][0].pop('scope')
        with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_CLAIMS_SCHEMA'):
            render_claims(p,{}, {})
    def test_abstention_needs_no_fabricated_claim(self):
        self.assertEqual(render_claims({'claims':[],'answer':'نامشخص','insufficient_evidence':True},{},{}),'نامشخص')

    def test_only_omitted_empty_abstention_claims_are_compatible(self):
        p={'answer':'در سند مشخص نشده است','insufficient_evidence':True,'citations':[]}
        self.assertEqual(render_claims(p,{},{}),p['answer'])
        for invalid in [{**p,'claims':None},{**p,'claims':{}},
                        {**p,'insufficient_evidence':False},{**p,'citations':['a']}]:
            with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_CLAIMS_SCHEMA'):
                render_claims(invalid,{}, {})

    def test_partial_answer_preserves_missing_information_without_bypassing_quotes(self):
        p=self.payload()
        p.update(answer='مبلغ در شاهد مشخص نشده است.',insufficient_evidence=True)
        result=render_claims(p,{'a':'حکم صرفاً برای اشخاص مقیم است.'},{'E1':'a'})
        self.assertTrue(result.startswith(p['answer']))
        self.assertIn('حکم مشروط',result)
        with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_CLAIM_QUOTE'):
            render_claims(p,{'a':'شاهد نامرتبط است.'},{'E1':'a'})

    def test_empty_claims_cannot_masquerade_as_a_supported_answer(self):
        with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_CLAIMS_MISSING'):
            render_claims({'claims':[],'answer':'قطعی','insufficient_evidence':False},{},{})

    def test_schema_matches_required_nonempty_fields_and_quote_length(self):
        from app.chat.claim_contract import claim_schema
        fields=claim_schema(['E1'])['items']['properties']
        for field in ('statement','scope','exceptions'):
            self.assertEqual(fields[field]['minLength'],1)
        self.assertEqual(fields['quote']['minLength'],12)

    def test_line_wraps_are_allowed_but_changed_numbers_are_not(self):
        p=self.payload()
        result=render_claims(p,{'a':'حکم صرفاً\nبرای اشخاص   مقیم است.'},{'E1':'a'})
        self.assertIn('حکم مشروط',result)
        p['claims'][0]['quote']='مهلت برابر ۳۰ روز است.'
        with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_CLAIM_QUOTE'):
            render_claims(p,{'a':'مهلت برابر ۲۰ روز است.'},{'E1':'a'})

    def test_schema_is_opt_in_and_requires_all_claim_fields(self):
        from django.test import override_settings
        from app.chat.output_contract import constrain_output
        with override_settings(CHAT_STRUCTURED_OUTPUT=True):
            ordinary=constrain_output({'model':'test'},['E1'])
            guarded=constrain_output({'model':'test'},['E1'],require_claims=True)
        self.assertNotIn('claims',ordinary['response_format']['json_schema']['schema']['properties'])
        schema=guarded['response_format']['json_schema']['schema']
        self.assertIn('claims',schema['required'])
        self.assertIn('scope',schema['properties']['claims']['items']['required'])
        self.assertEqual(schema['properties']['claims']['items']['properties']['evidence_id']['enum'],['E1'])
