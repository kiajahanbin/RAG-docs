import json
from pathlib import Path
from django.conf import settings
from django.test import SimpleTestCase
from app.retrieval.evaluation import validate_corpus
from scripts.evaluate_ocr import metrics


class ReleaseBenchmarkTests(SimpleTestCase):
    def test_corpus_covers_all_analysis_paths_with_review_criteria(self):
        data=json.loads((Path(settings.BASE_DIR)/'app/evaluation/fa-release-paths.json').read_text(encoding='utf-8'))
        validate_corpus(data)
        for mode in ['summary','comparison','overview']:
            self.assertTrue(any(c.get(mode) for c in data['cases']))
        self.assertTrue(all(c.get('review_requirements') for c in data['cases']))

    def test_ocr_metric_rejects_missing_negation_and_reordered_numbers(self):
        self.assertFalse(metrics('پرداخت مجاز نیست', 'پرداخت مجاز است')['automatic_pass'])
        self.assertFalse(metrics('مبلغ ۸۰ و مهلت ۱۵', 'مبلغ ۱۵ و مهلت ۸۰')['numbers_exact'])
        self.assertFalse(metrics('۱۴۰۵/۰۸/۲۵', '۲۵/۰۸/۱۴۰۵')['numbers_exact'])
        self.assertTrue(metrics('مبلغ ۸۰', 'مبلغ 80')['automatic_pass'])
        self.assertFalse(metrics('', '123')['automatic_pass'])
