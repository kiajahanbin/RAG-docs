import json
import tempfile
import unittest
from pathlib import Path
from scripts.package_dialogue_review import package
from app.retrieval.evaluation import validate_corpus


class DialogueReviewPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.dataset=self.root/'dataset.json';self.report=self.root/'report.json'
        self.corpus={'version':'fixture','passages':[{'id':'p','text':'<script>bad()</script>'}],
            'cases':[{'id':'q','question':'question','scope':['p'],'relevant':['p'],'answer_terms':['answer'],'forbidden':[]}]}
        self.data={'dataset_sha256':validate_corpus(self.corpus),'fixture_cleaned':True,'results':[
            {'case':'q','arm':arm,'answer':'<img src=x onerror=bad()>','cited_passages':['p']} for arm in ['before','after']]}
        self.dataset.write_text(json.dumps(self.corpus),encoding='utf-8')
        self.save()

    def save(self):self.report.write_text(json.dumps(self.data),encoding='utf-8')

    def test_review_is_escaped_blinded_unsigned_and_not_overwritten(self):
        dest=self.root/'review';self.assertEqual(package(self.dataset,self.report,dest),2)
        page=(dest/'review.html').read_text(encoding='utf-8')
        self.assertNotIn('<script>',page);self.assertNotIn('<img ',page)
        self.assertIn('&lt;script&gt;',page)
        self.assertNotIn('automatic_checks_passed',page)
        self.assertNotIn('before',page);self.assertNotIn('after',page)
        with self.assertRaises(ValueError):package(self.dataset,self.report,dest)

    def test_duplicate_or_incomplete_results_are_rejected(self):
        self.data['results'][1]['arm']='before';self.save()
        with self.assertRaises(ValueError):package(self.dataset,self.report,self.root/'review')
        self.assertFalse((self.root/'review').exists())

    def test_changed_corpus_is_rejected(self):
        self.data['dataset_sha256']='wrong';self.save()
        with self.assertRaises(ValueError):package(self.dataset,self.report,self.root/'review')
