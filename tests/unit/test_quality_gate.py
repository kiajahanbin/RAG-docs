from django.test import SimpleTestCase
from app.retrieval.evaluation import validate_corpus
from app.retrieval.human_review import build_review
from app.retrieval.quality_gate import quality_gate


class QualityGateTests(SimpleTestCase):
    def setUp(self):
        self.corpus={'version':'test','passages':[{'id':'a','text':'۱۵ روز پس از رفع نقص'}],
                     'cases':[{'id':'q','question':'when','relevant':['a'],
                               'answer_terms':['۱۵','رفع نقص'],'forbidden':[]}]}
        self.report={'corpus_sha256':validate_corpus(self.corpus),
                     'cases':[{'case':'q','answer':'۱۵ روز پس از رفع نقص','cited_passages':['a']}]}

    def test_automatic_success_is_not_human_acceptance(self):
        gate=quality_gate(self.corpus,self.report)
        self.assertTrue(gate['regression_passed'])
        self.assertFalse(gate['sample_accepted'])
        self.assertEqual(gate['human_review']['pending'],1)

    def test_scores_are_recomputed_not_trusted(self):
        self.report['automatic_answer_passes']=1
        self.report['cases'][0]['answer']='۲۰ روز پس از تحویل'
        self.report['cases'][0]['answer_checks']={'automatic_checks_passed':True}
        self.assertFalse(quality_gate(self.corpus,self.report)['regression_passed'])

    def test_missing_case_or_forged_evidence_rejected(self):
        self.report['cases'][0]['cited_passages']=['forged']
        with self.assertRaises(ValueError):quality_gate(self.corpus,self.report)
        self.report['cases']=[]
        with self.assertRaises(ValueError):quality_gate(self.corpus,self.report)

    def test_complete_review_accepts_only_this_sample(self):
        review=build_review(self.corpus,self.report)
        review['cases'][0].update(reviewer='test reviewer',reviewed_at='2026-11-10T00:00:00+03:30',
            verdict='pass',abstention_correct=True,
            claims=[{'text':'۱۵ روز پس از رفع نقص','supported':True,'rationale':'exact evidence', 'evidence_ids':['a']}])
        gate=quality_gate(self.corpus,self.report,review)
        self.assertTrue(gate['sample_accepted'])
        self.assertFalse(gate['production_quality_verified'])
