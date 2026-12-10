import json
from types import SimpleNamespace
from django.test import SimpleTestCase
from app.chat.response_validation import InvalidAnswer, validate_answer


class AnswerValidationTests(SimpleTestCase):
    def test_sourced_abstention_does_not_require_fabricating_a_comparison(self):
        payload={'answer':'only the previous year is documented','citations':['a'],'insufficient_evidence':True}
        self.assertEqual(validate_answer(self.result(json.dumps(payload)),{'a','b'},
                         citation_documents={'a':'old','b':'new'}),payload)

    def test_short_aliases_only_map_to_authorized_source_ids(self):
        result=self.result(json.dumps({'answer':'ok','citations':['E1']}))
        self.assertEqual(validate_answer(result,{'real'},citation_aliases={'E1':'real'})['citations'],['real'])
        with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_UNKNOWN_CITATION'):
            validate_answer(result,{'other'},citation_aliases={'E1':'real'})
        with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_UNKNOWN_CITATION'):
            validate_answer(result,{'real'},citation_aliases={'E2':'real'})

    def test_comparison_requires_every_document_but_allows_explicit_abstention(self):
        mapping={'a':'doc1','b':'doc2','c':'doc1'}
        with self.assertRaisesRegex(InvalidAnswer,'COMPARISON_MISSING_DOCUMENT'):
            validate_answer(self.result(json.dumps({'answer':'one sided','citations':['a','c']})),set(mapping),mapping)
        for payload in ({'answer':'comparison','citations':['a','b']},
                        {'answer':'insufficient','citations':[],'insufficient_evidence':True}):
            self.assertEqual(validate_answer(self.result(json.dumps(payload)),set(mapping),mapping),payload)

    def test_ambiguous_and_incomplete_outputs_are_rejected(self):
        cases=[('{"answer":"first","answer":"second","citations":["a"]}','OUTPUT_NOT_JSON'),
               (json.dumps({'answer':'ok','citations':['a'],'insufficient_evidence':'false'}),'OUTPUT_ABSTENTION_SCHEMA')]
        for content,code in cases:
            with self.subTest(code=code),self.assertRaisesRegex(InvalidAnswer,code):
                validate_answer(self.result(content),{'a'})
        for reason,code in (('content_filter','OUTPUT_REFUSED'),('tool_calls','OUTPUT_INCOMPLETE')):
            with self.assertRaisesRegex(InvalidAnswer,code):
                validate_answer(self.result('{"answer":"ok","citations":["a"]}',reason),{'a'})

    def test_explicit_refusal_is_rejected_even_with_a_stop_reason(self):
        result=self.result('{"answer":"ok","citations":["a"]}')
        result.choices[0].message.refusal='private provider refusal'
        with self.assertRaisesRegex(InvalidAnswer,'OUTPUT_REFUSED'):
            validate_answer(result,{'a'})

    def result(self, content, reason='stop'):
        return SimpleNamespace(choices=[SimpleNamespace(
            finish_reason=reason, message=SimpleNamespace(content=content))])

    def test_diagnostic_codes_do_not_include_response(self):
        examples = [
            (None, 'stop', 'OUTPUT_NO_TEXT'),
            ('private text', 'length', 'OUTPUT_TRUNCATED'),
            ('private text', 'stop', 'OUTPUT_NOT_JSON'),
            ('[]', 'stop', 'OUTPUT_SCHEMA'),
            (json.dumps({'answer':' ', 'citations':['a']}), 'stop', 'OUTPUT_ANSWER'),
            (json.dumps({'answer':'ok', 'citations':'a'}), 'stop', 'OUTPUT_CITATIONS_SCHEMA'),
            (json.dumps({'answer':'ok', 'citations':['forged']}), 'stop', 'OUTPUT_UNKNOWN_CITATION'),
            (json.dumps({'answer':'ok', 'citations':[]}), 'stop', 'OUTPUT_MISSING_CITATION'),
        ]
        for content, reason, code in examples:
            with self.subTest(code=code), self.assertRaises(InvalidAnswer) as caught:
                validate_answer(self.result(content, reason), {'a'})
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(str(caught.exception), code)

    def test_valid_answer_and_abstention(self):
        for payload in [{'answer':'ok', 'citations':['a']},
                        {'answer':'unknown', 'citations':[], 'insufficient_evidence':True}]:
            self.assertEqual(validate_answer(self.result(json.dumps(payload)), {'a'}), payload)

    def test_empty_choices(self):
        with self.assertRaisesRegex(InvalidAnswer, 'OUTPUT_NO_CHOICE'):
            validate_answer(SimpleNamespace(choices=[]), {'a'})

    def test_single_fenced_json_preserves_citation_validation(self):
        payload = {'answer':'ok', 'citations':['a']}
        text = '```json\n' + json.dumps(payload) + '\n```'
        self.assertEqual(validate_answer(self.result(text), {'a'}), payload)
        with self.assertRaisesRegex(InvalidAnswer, 'OUTPUT_UNKNOWN_CITATION'):
            validate_answer(self.result(text), {'other'})

    def test_prose_multiple_blocks_and_broken_json_are_rejected(self):
        block = '```json\n{"answer":"ok","citations":["a"]}\n```'
        for text in ['explanation\n' + block, block + '\nextra',
                     block + '\n' + block, '```json\n{"answer":}\n```']:
            with self.subTest(text=text), self.assertRaisesRegex(InvalidAnswer, 'OUTPUT_NOT_JSON'):
                validate_answer(self.result(text), {'a'})
