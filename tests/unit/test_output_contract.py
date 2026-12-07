from django.test import SimpleTestCase,override_settings
from app.chat.output_contract import constrain_output


class OutputContractTests(SimpleTestCase):
    @override_settings(CHAT_STRUCTURED_OUTPUT=True)
    def test_no_supported_sections_requires_empty_citations(self):
        result=constrain_output({'model':'test'},set())
        schema=result['response_format']['json_schema']['schema']
        self.assertEqual(schema['properties']['citations']['maxItems'],0)
        self.assertNotIn('enum',schema['properties']['citations']['items'])

    @override_settings(CHAT_STRUCTURED_OUTPUT=True)
    def test_schema_restricts_current_stage_ids_without_mutating_request(self):
        request={'model':'test','messages':[]}
        result=constrain_output(request,['E2','E1','E1'])
        schema=result['response_format']['json_schema']['schema']
        self.assertEqual(schema['properties']['citations']['items']['enum'],['E1','E2'])
        self.assertIn('insufficient_evidence',schema['required'])
        self.assertFalse(schema['additionalProperties'])
        self.assertNotIn('response_format',request)

    @override_settings(CHAT_STRUCTURED_OUTPUT=False)
    def test_unprobed_providers_keep_existing_contract(self):
        self.assertNotIn('response_format',constrain_output({'model':'test'},['E1']))
