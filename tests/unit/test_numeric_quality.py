from django.test import SimpleTestCase
from app.retrieval.numeric_quality import compare_numbers

class NumericQualityTests(SimpleTestCase):
    def test_legacy_ocr_cannot_silently_lose_numeric_warning(self):
        from app.ingestion.quality import numeric_accuracy_unverified, extraction_report
        self.assertTrue(numeric_accuracy_unverified({'ocr_blocks':19}))
        self.assertFalse(numeric_accuracy_unverified({'ocr_blocks':0}))
        self.assertFalse(numeric_accuracy_unverified({'ocr_blocks':1,'numeric_accuracy_unverified':False}))
        self.assertTrue(extraction_report([('page:1','corrected text','original')],
                                         {'ocr_blocks':19})['numeric_accuracy_unverified'])

    def test_scripts_normalize_without_certifying_accuracy(self):
        result=compare_numbers('ماده ۱۲ و ٣', 'ماده 12 و ۳')
        self.assertFalse(result['requires_review'])
        self.assertFalse(result['accuracy_verified'])

    def test_substitution_and_missing_repeated_number_are_flagged(self):
        result=compare_numbers('ماده 3 مبلغ 100 مبلغ 100', 'ماده 1 مبلغ 100')
        self.assertTrue(result['requires_review'])
        self.assertEqual(result['only_embedded'],{'3':1,'100':1})
        self.assertEqual(result['only_ocr'],{'1':1})

    def test_swapped_amounts_require_review_even_with_same_counts(self):
        result=compare_numbers('سقف عادی ۱۲ سقف ویژه ۱۸','سقف عادی ۱۸ سقف ویژه ۱۲')
        self.assertTrue(result['requires_review'])
        self.assertTrue(result['number_order_changed'])
        self.assertEqual(result['only_embedded'],{})

    def test_decimal_percent_and_negative_sign_are_not_discarded(self):
        for left,right in [('نرخ ۱۲٫۵٪','نرخ ۱۲۵٪'),('مبلغ −۱۲','مبلغ ۱۲'),('نرخ ۱۲٪','نرخ ۱۲')]:
            with self.subTest(left=left):
                self.assertTrue(compare_numbers(left,right)['requires_review'])
        self.assertFalse(compare_numbers('نرخ ۱۲٫۵٪ مبلغ −۱٬۰۰۰','نرخ 12.5 % مبلغ -1,000')['requires_review'])

    def test_matching_numbers_do_not_certify_meaning_or_absent_numbers(self):
        for left,right in [('مجاز ۱۲','غیرمجاز ۱۲'),('بدون عدد','متن دیگر')]:
            self.assertFalse(compare_numbers(left,right)['accuracy_verified'])

    def test_ingestion_flags_ocr_numbers_and_preserves_previous_warning(self):
        from app.ingestion.quality import extraction_report
        report=extraction_report([('page:1','amount 12','ocr'),('page:2','amount 18','original')])
        self.assertTrue(report['numeric_accuracy_unverified'])
        self.assertEqual(report['numeric_ocr_locations'],['page:1'])
        self.assertEqual(report['numeric_review_reason'],'ocr_numbers_unverified')
        rerun=extraction_report([('page:1','amount 12','original')],report)
        self.assertTrue(rerun['numeric_accuracy_unverified'])
        self.assertEqual(rerun['numeric_review_reason'],'previous_warning_preserved')
        self.assertFalse(extraction_report([('page:1','no numbers','ocr')])['numeric_accuracy_unverified'])
        self.assertFalse(extraction_report([('page:1','amount 12','original')])['numeric_accuracy_unverified'])

    def test_weaker_ocr_does_not_destroy_existing_text(self):
        from app.ingestion.quality import select_pdf_reading,extraction_report
        embedded='ماده ۱۲: این متن شامل شرایط و استثناهای لازم است. '*8
        for weaker in ['', 'ماده ۱۲']:
            text,kind,quality=select_pdf_reading(embedded,weaker)
            self.assertEqual(text,embedded)
            self.assertEqual(kind,'original')
            report=extraction_report([('page:1',text,kind,quality)])
            self.assertEqual(report['ocr_fallback_locations'],['page:1'])
            self.assertTrue(report['numeric_accuracy_unverified'])

    def test_independent_reading_conflict_is_flagged(self):
        from app.ingestion.quality import select_pdf_reading,extraction_report
        text,kind,quality=select_pdf_reading('ماده ۳ مبلغ ۱۰۰','ماده ۱ مبلغ ۱۰۰')
        report=extraction_report([('page:1',text,kind,quality)])
        self.assertTrue(report['numeric_accuracy_unverified'])
        self.assertEqual(report['numeric_disagreement_locations'],['page:1'])
