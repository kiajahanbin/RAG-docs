from copy import deepcopy
from django.test import SimpleTestCase
from app.retrieval.evaluation import validate_corpus
from app.retrieval.human_review import build_review, digest


class HumanReviewTests(SimpleTestCase):
    def setUp(self):
        self.corpus = {'version':'test', 'passages':[{'id':'p', 'text':'evidence'}],
            'cases':[{'id':'q', 'question':'question', 'relevant':['p'],
                      'answer_terms':[], 'forbidden':[]}]}
        self.report = {'corpus_sha256':validate_corpus(self.corpus),
                       'cases':[{'case':'q', 'answer':'answer', 'cited_passages':['p']}]}

    def test_review_is_pending_and_bound_to_exact_answer(self):
        packet = build_review(self.corpus, self.report)
        self.assertEqual(packet['cases'][0]['evidence'], {'p':'evidence'})
        self.assertEqual(packet['cases'][0]['verdict'], 'pending')
        self.assertFalse(packet['production_quality_verified'])
        changed = deepcopy(self.report)
        changed['cases'][0]['answer'] = 'different answer'
        self.assertNotEqual(packet['report_sha256'], digest(changed))

    def test_wrong_dataset_missing_cases_and_forged_sources_rejected(self):
        for change in [{'corpus_sha256':'wrong'}, {'cases':[]},
                       {'cases':[{'case':'q', 'cited_passages':['forged']}]}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                build_review(self.corpus, {**self.report, **change})


    def completed_review(self):
        packet = build_review(self.corpus, self.report)
        packet['cases'][0].update(verdict='pass', reviewer='expert',
            reviewed_at='2026-10-24T12:00:00+03:30', abstention_correct=True,
            claims=[{'text':'answer', 'evidence_ids':['p'], 'supported':True,
                     'rationale':'The cited passage supports this assertion.'}])
        return packet

    def test_pending_is_not_counted_as_accepted(self):
        from app.retrieval.human_review import summarize_review
        result = summarize_review(self.corpus, self.report, build_review(self.corpus, self.report))
        self.assertFalse(result['review_complete'])
        self.assertEqual(result['accepted_fraction_of_all_cases'], 0)

    def test_completed_review_never_certifies_production(self):
        from app.retrieval.human_review import summarize_review
        result = summarize_review(self.corpus, self.report, self.completed_review())
        self.assertTrue(result['review_complete'])
        self.assertEqual(result['pass'], 1)
        self.assertFalse(result['production_quality_verified'])

    def test_tampering_unsupported_and_incomplete_reviews_rejected(self):
        from app.retrieval.human_review import summarize_review
        for change in ({'answer':'tampered'}, {'evidence':{'p':'tampered'}},
                       {'reviewer':''}, {'reviewed_at':'yesterday'}, {'claims':[]},
                       {'abstention_correct':False},
                       {'claims':[{'text':'claim', 'evidence_ids':['p'], 'supported':False, 'rationale':'unsupported'}]},
                       {'claims':[{'text':'claim', 'evidence_ids':['unknown'], 'supported':True, 'rationale':'invalid'}]}):
            packet = self.completed_review()
            packet['cases'][0].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize_review(self.corpus, self.report, packet)

    def test_service_error_cannot_be_marked_pass(self):
        from app.retrieval.human_review import summarize_review
        self.report['cases'][0]['error'] = 'provider unavailable'
        with self.assertRaises(ValueError):
            summarize_review(self.corpus, self.report, self.completed_review())


    def test_draft_reference_preserved_and_cannot_be_modified(self):
        from app.retrieval.human_review import summarize_review
        self.corpus['cases'][0].update(reference_answer='draft answer', reference_status='draft')
        self.report['corpus_sha256'] = validate_corpus(self.corpus)
        packet = build_review(self.corpus, self.report)
        self.assertEqual(packet['cases'][0]['reference_status'], 'draft')
        packet['cases'][0]['reference_answer'] = 'changed'
        with self.assertRaises(ValueError):
            summarize_review(self.corpus, self.report, packet)
