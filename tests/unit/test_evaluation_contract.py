from django.test import SimpleTestCase
from app.retrieval.evaluation import answer_checks,validate_corpus,latency_summary


class EvaluationContractTests(SimpleTestCase):
    def test_word_limit_and_internal_metadata_are_acceptance_failures(self):
        case={'relevant':['law'],'answer_terms':['rule'],'forbidden':['legal_edition_verified'],'max_words':3}
        self.assertTrue(answer_checks('rule applies',['a'],{'a':'law'},case)['automatic_checks_passed'])
        self.assertFalse(answer_checks('rule applies only after approval',['a'],{'a':'law'},case)['automatic_checks_passed'])
        self.assertFalse(answer_checks('rule legal_edition_verified=false',['a'],{'a':'law'},case)['automatic_checks_passed'])

    def test_explicit_abstention_can_cite_evidence_of_scope_limit(self):
        case={'relevant':[],'answer_terms':[],'forbidden':[]}
        self.assertTrue(answer_checks('only old year',['a'],{'a':'old'},case,True)['automatic_checks_passed'])
        self.assertFalse(answer_checks('new year is 100',['a'],{'a':'old'},case,False)['automatic_checks_passed'])
        case['relevant']=['old'];case['answer_terms']=['old']
        self.assertFalse(answer_checks('old',['a'],{'a':'old'},case,True)['automatic_checks_passed'])

    def test_source_only_checks_do_not_claim_content_success(self):
        case={'relevant':['law'],'answer_terms':[],'forbidden':[]}
        self.assertFalse(answer_checks('incorrect',['a'],{'a':'law'},case)['automatic_checks_passed'])
        case['answer_term_groups']=[['۱۵','پانزده'],['رفع نقص']]
        self.assertTrue(answer_checks('پانزده روز پس از رفع نقص',['a'],{'a':'law'},case)['automatic_checks_passed'])
        self.assertFalse(answer_checks('۱۵ روز پس از تحویل',['a'],{'a':'law'},case)['automatic_checks_passed'])

    def test_real_citation_to_wrong_passage_is_not_a_pass(self):
        case={'relevant':['law'],'answer_terms':['۲۶'],'forbidden':[]}
        checks=answer_checks('۲۶',['id2'],{'id1':'law','id2':'lesson'},case)
        self.assertTrue(checks['citation_ids_valid'])
        self.assertFalse(checks['automatic_checks_passed'])

    def test_unanswerable_must_not_cite_a_distractor(self):
        case={'relevant':[],'answer_terms':[],'forbidden':[]}
        self.assertFalse(answer_checks('made up',['id'],{'id':'distractor'},case)['automatic_checks_passed'])
        self.assertTrue(answer_checks('no evidence',[],{},case)['automatic_checks_passed'])

    def test_comparison_requires_both_gold_sources(self):
        case={'relevant':['old','new'],'answer_terms':[],'forbidden':[]}
        self.assertFalse(answer_checks('comparison',['a'],{'a':'old','b':'new'},case)['expected_sources_cited'])

    def test_dataset_rejects_reference_outside_scope(self):
        data={'version':'test','passages':[{'id':'a','text':'x'},{'id':'b','text':'y'}],
              'cases':[{'id':'q','question':'q','relevant':['a'],'scope':['b'],'answer_terms':[],'forbidden':[]}]}
        with self.assertRaises(ValueError):validate_corpus(data)
        data['cases'][0]['scope']=['a']
        self.assertEqual(len(validate_corpus(data)),64)
        self.assertIsNone(latency_summary([])['p95_seconds'])
        self.assertEqual(latency_summary([3,1,2])['p50_seconds'],2)


    def test_provider_latency_excludes_local_answers_and_errors(self):
        from app.retrieval.evaluation import response_metrics
        report = response_metrics([
            {'provider_answer_delivered':True, 'answer_checks':{}, 'answer_seconds':12},
            {'provider_answer_delivered':False, 'answer_checks':{}, 'answer_seconds':0.1},
            {'error':'rate limit', 'answer_seconds':0.2},
            {'ranked':[]}])
        self.assertEqual(report['provider']['latency']['p50_seconds'],12)
        self.assertEqual(report['local']['count'],1)
        self.assertEqual(report['error']['count'],1)
        self.assertEqual(response_metrics([])['provider']['count'],0)

    def test_analysis_modes_are_explicit_scoped_and_exclusive(self):
        data={'version':'test','passages':[{'id':'a','text':'text'}],
              'cases':[{'id':'q','question':'q','relevant':['a'],'scope':['a'],'answer_terms':[],'forbidden':[]}]}
        case=data['cases'][0]
        for mode in ('summary','overview','comparison'):
            case[mode]=True
            self.assertEqual(len(validate_corpus(data)),64)
            del case[mode]
        case.update(summary=True,overview=True)
        with self.assertRaises(ValueError): validate_corpus(data)
        del case['overview']
        case['summary']='true'
        with self.assertRaises(ValueError): validate_corpus(data)
        case['summary']=True
        del case['scope']
        with self.assertRaises(ValueError): validate_corpus(data)

    def test_long_stress_dataset_exercises_multiple_sections_and_late_exception(self):
        import json
        from pathlib import Path
        corpus=json.loads((Path(__file__).resolve().parents[2]/'app/evaluation/fa-long-hard-dev.json').read_text(encoding='utf-8'))
        validate_corpus(corpus)
        case=corpus['cases'][0]
        selected=[p for p in corpus['passages'] if p['id'] in case['scope']]
        self.assertGreater(sum(len(p['text']) for p in selected),24000)
        self.assertTrue(all(len(p['text'])<24000 for p in selected))
        self.assertEqual(len({p['document'] for p in selected}),1)
        self.assertIn(selected[-1]['id'],case['relevant'])
        self.assertTrue(case['summary'])
