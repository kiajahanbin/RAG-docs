from types import SimpleNamespace
from django.test import SimpleTestCase
from app.retrieval.evaluation import answer_checks,validate_corpus
from app.chat.provenance import source_location,validate_visible_metadata
from app.chat.response_validation import InvalidAnswer


class QualityContractV2Tests(SimpleTestCase):
    def case(self,behavior='uncertainty'):
        return {'evaluation_contract':'v2','expected_behavior':behavior,'relevant':['scan'],
                'answer_terms':[],'answer_term_groups':[['ناسازگار'],['تطبیق']], 'forbidden':[]}

    def test_uncertainty_accepts_either_flag_but_requires_content_and_sources(self):
        case=self.case()
        for flag in [True,False]:
            self.assertTrue(answer_checks('نرخ ناسازگار و نیازمند تطبیق است',['a'],{'a':'scan'},case,flag)['automatic_checks_passed'])
            self.assertFalse(answer_checks('نرخ قطعی است',['a'],{'a':'scan'},case,flag)['automatic_checks_passed'])
            self.assertFalse(answer_checks('ناسازگار؛ تطبیق لازم است',[],{'a':'scan'},case,flag)['automatic_checks_passed'])

    def test_explicit_absence_synonyms_do_not_accept_positive_claim(self):
        case=self.case('abstain');case.update(relevant=[],answer_term_groups=[['ذکر نشده','نیامده','مشخص نشده']])
        for text in ['در متن نیامده است','در سند ذکر نشده است','جریمه مشخص نشده است']:
            self.assertTrue(answer_checks(text,[],{},case,True)['automatic_checks_passed'])
        self.assertFalse(answer_checks('جریمه تعیین شده',[],{},case,False)['automatic_checks_passed'])

    def test_v1_behavior_does_not_change(self):
        case=self.case();case.pop('evaluation_contract');case.pop('expected_behavior')
        self.assertFalse(answer_checks('ناسازگار و نیازمند تطبیق',['a'],{'a':'scan'},case,True)['automatic_checks_passed'])

    def test_contract_rejects_unknown_behavior_and_unconstrained_caution(self):
        case={**self.case(),'id':'q','question':'q'}
        corpus={'version':'v2','passages':[{'id':'scan','text':'text'}],'cases':[case]}
        validate_corpus(corpus)
        case['expected_behavior']='anything'
        with self.assertRaises(ValueError):validate_corpus(corpus)
        case['expected_behavior']='uncertainty';case['answer_term_groups']=[]
        with self.assertRaises(ValueError):validate_corpus(corpus)

    def test_readable_page_location_does_not_expose_internal_locator(self):
        self.assertEqual(source_location('page:24'),'صفحهٔ 24')
        for value in ['evaluation:ocr','/private/file.pdf','page:0','page:2:secret',None]:
            self.assertEqual(source_location(value),'')

    def chunk(self,text='مبلغ نمونه'):
        return SimpleNamespace(pk='chunk-uuid',version_id='version-uuid',locator='evaluation:scan',text=text,
            version=SimpleNamespace(document_id='doc-uuid',sha256='a'*64))

    def test_generated_metadata_is_rejected_but_real_technical_text_is_preserved(self):
        for value in ['evaluation:scan','file_version_id','version-uuid','a'*64]:
            with self.assertRaises(InvalidAnswer) as caught:
                validate_visible_metadata('شاهد: '+value,[self.chunk()])
            self.assertEqual(caught.exception.code,'OUTPUT_INTERNAL_METADATA')
        validate_visible_metadata('صفحهٔ 24 نیازمند تطبیق است',[self.chunk()])
        validate_visible_metadata('فیلد file_version_id یک شناسه است',[self.chunk('فیلد file_version_id یک شناسه است')])
