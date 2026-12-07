import json
import tempfile
from pathlib import Path
from django.test import SimpleTestCase
from app.retrieval.evaluation import validate_corpus
from scripts.prepare_quality_review import package


class QualityReviewPackageTests(SimpleTestCase):
    def test_hash_mismatch_cannot_be_presented_as_reviewable_evidence(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            corpus={'version':'test','passages':[{'id':'p','text':'rule <script>alert(1)</script>'}],
                    'cases':[{'id':'q','question':'q','relevant':['p'],'answer_terms':['rule'],'forbidden':[]}]}
            (root/'dataset.json').write_text(json.dumps(corpus))
            report={'corpus_sha256':'wrong','cases':[{'case':'q'}]}
            (root/'report.json').write_text(json.dumps(report))
            with self.assertRaises(ValueError):
                package(root/'dataset.json',root/'report.json',root/'review')
            self.assertFalse((root/'review').exists())
            report['corpus_sha256']=validate_corpus(corpus)
            (root/'report.json').write_text(json.dumps(report))
            self.assertEqual(package(root/'dataset.json',root/'report.json',root/'review'),1)
            import csv
            with (root/'review/independent-review.csv').open(encoding='utf-8-sig',newline='') as handle:
                review=list(csv.DictReader(handle))[0]
            self.assertEqual(review['reviewer'],'')
            self.assertEqual(review['verdict'],'')
            page=(root/'review/review.html').read_text(encoding='utf-8')
            self.assertIn('&lt;script&gt;',page)
            self.assertNotIn('<script>',page)
            with self.assertRaises(ValueError):
                package(root/'dataset.json',root/'report.json',root/'review')
