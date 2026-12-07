from unittest import TestCase
from app.chat.evidence_checks import evidence_review

class EvidenceChecksTests(TestCase):
 def test_digit_variants_and_grouped_amount(self):
  self.assertFalse(evidence_review('ماده ۱۲ نرخ ۲۵٪ و ۱٬۰۰۰ ریال',['ماده 12 نرخ 25 درصد و 1000 ریال'])['needs_review'])
 def test_wrong_rate_and_article_detected(self):
  result=evidence_review('ماده ۱۲ نرخ ۳۰ درصد',['ماده 13 نرخ 25 درصد'])
  self.assertEqual(result['unmatched_count'],2)
 def test_uncited_and_other_units_do_not_support_claim(self):
  self.assertTrue(evidence_review('1000 تومان',['1000 ریال'])['needs_review'])
  self.assertTrue(evidence_review('ماده 12',['تبصره 12'])['needs_review'])
 def test_mukarrar_not_equivalent_to_base_article(self):
  self.assertTrue(evidence_review('ماده 12 مکرر',['ماده 12'])['needs_review'])
 def test_list_numbers_not_claims_and_no_false_certification(self):
  result=evidence_review('1. نکته اول و 2. نکته دوم',[])
  self.assertEqual(result['checked_count'],0)
  self.assertFalse(result['semantic_verification'])
 def test_dates_and_bounded_output(self):
  self.assertTrue(evidence_review('1400/01/02',['1400/01/03'])['needs_review'])
  result=evidence_review(' '.join('ماده '+str(n) for n in range(30)),[])
  self.assertEqual(len(result['unmatched']),12)
  self.assertEqual(result['unmatched_count'],30)

 def test_scaled_money_is_checked_without_converting_currency(self):
  self.assertFalse(evidence_review('۱٫۵ میلیون تومان',['1,500,000 تومان'])['needs_review'])
  self.assertTrue(evidence_review('۱۲ میلیون تومان',['۱۲ تومان'])['needs_review'])
  self.assertTrue(evidence_review('۱۲ میلیون تومان',['۱۲۰ میلیون ریال'])['needs_review'])
 def test_duration_units_and_working_days_are_not_equated(self):
  self.assertTrue(evidence_review('مهلت ۱۰ روز',['مهلت ۱۰ روز کاری'])['needs_review'])
  self.assertTrue(evidence_review('مهلت ۱۰ ماه',['مهلت ۱۰ روز'])['needs_review'])
  self.assertFalse(evidence_review('۱۰ روز کاری',['10 روز   کاری'])['needs_review'])
 def test_sign_decimal_and_date_format_are_preserved(self):
  self.assertTrue(evidence_review('−۵ درصد',['۵ درصد'])['needs_review'])
  self.assertFalse(evidence_review('۲۵٫۰ درصد',['25 درصد'])['needs_review'])
  self.assertFalse(evidence_review('1400/01/02',['1400-1-2'])['needs_review'])
