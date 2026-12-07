from unittest import TestCase
from app.retrieval.source_consistency import percentage_conflicts
from app.chat.evidence_checks import evidence_review
from app.ingestion.quality import extraction_report

class SourceConsistencyTests(TestCase):
    def test_observed_tax_ocr_patterns(self):
        for text in ['بیست و پنج درصد (71%)', 'صد در صد (588%)', 'چهاردرصد (2)%']:
            with self.subTest(text=text):
                self.assertTrue(percentage_conflicts(text))

    def test_matching_digit_variants(self):
        for text in ['بیست و پنج درصد (۲۵٪)', 'بیست‌وپنج درصد (٢٥%)', 'صد درصد (100)', 'صفر درصد (۰)']:
            self.assertEqual(percentage_conflicts(text), [])

    def test_no_cross_sentence_or_unrelated_number_matching(self):
        for text in ['پنج درصد و نرخ دیگر (۷٪)', 'پنج درصد. ماده (۷)', 'یکصد و بیست درصد (۱۲۰٪)', 'دو هزار و پنج درصد (۲۰۰۵٪)']:
            self.assertEqual(percentage_conflicts(text), [])

    def test_multiple_sources_and_no_silent_correction(self):
        source='بیست و پنج درصد (71%)'
        result=evidence_review('۷۱ درصد', [source])
        self.assertEqual(result['source_conflict_count'],1)
        self.assertFalse(result['semantic_verification'])
        self.assertEqual(source, 'بیست و پنج درصد (71%)')

    def test_extraction_warns_even_when_embedded_not_ocr(self):
        result=extraction_report([('page:35','بیست و پنج درصد (71%)','original')])
        self.assertTrue(result['numeric_accuracy_unverified'])
        self.assertEqual(result['numeric_source_conflict_locations'], ['page:35'])
