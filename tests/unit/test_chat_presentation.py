from datetime import timedelta
from types import SimpleNamespace
from django.test import SimpleTestCase
from django.utils import timezone
from app.chat.presentation import request_feedback


class RequestFeedbackTests(SimpleTestCase):
    def message(self,status='FAILED',queue='FINISHED'):
        return SimpleNamespace(status=status,queue_state=queue)

    def attempt(self,code,status='FAILED',retry=None):
        return SimpleNamespace(error_code=code,status=status,retry_after=retry)

    def test_pending_and_cancelled_take_priority_over_old_errors(self):
        feedback=request_feedback(self.message('PENDING','QUEUED'),self.attempt('HTTP_429'))
        self.assertEqual(feedback['tone'],'pending')
        self.assertIn('صف',feedback['title'])
        self.assertEqual(request_feedback(self.message('CANCELLED'),self.attempt('HTTP_429'))['tone'],'neutral')

    def test_rate_limit_has_actionable_remaining_time(self):
        feedback=request_feedback(self.message(),self.attempt('HTTP_429',retry=timezone.now()+timedelta(seconds=60)))
        self.assertIn('60',feedback['action'])
        self.assertIn('سهمیه',feedback['detail'])

    def test_unknown_cost_is_not_presented_as_free_retry(self):
        feedback=request_feedback(self.message(),self.attempt('PROVIDER_TRANSPORT','UNKNOWN'))
        self.assertIn('هزینه',feedback['action'])
        self.assertIn('تکرار نشده',feedback['detail'])

    def test_raw_errors_are_never_rendered(self):
        secret='API_KEY_private <script>alert(1)</script>'
        feedback=request_feedback(self.message(),self.attempt(secret))
        self.assertNotIn(secret,str(feedback))
        self.assertNotIn('API_KEY',str(feedback))

    def test_revocation_and_invalid_output_are_distinct(self):
        revoked=request_feedback(self.message('REVOKED'))
        invalid=request_feedback(self.message('INVALID_RESPONSE'),self.attempt('OUTPUT_UNKNOWN_CITATION'))
        self.assertNotEqual(revoked['title'],invalid['title'])
        self.assertIn('دسترسی',revoked['title'])
        self.assertIn('اعتبار',invalid['title'])

    def test_truncation_is_not_reported_as_bad_citations(self):
        feedback=request_feedback(self.message('INVALID_RESPONSE'),self.attempt('OUTPUT_TRUNCATED'))
        self.assertIn('سقف طول',feedback['title'])
        self.assertIn('چند بخش',feedback['action'])
        self.assertNotIn('ارجاع',feedback['detail'])

    def test_format_error_is_not_missing_evidence(self):
        for code in ['OUTPUT_NOT_JSON','OUTPUT_SCHEMA','OUTPUT_NO_TEXT','OUTPUT_CITATIONS_SCHEMA']:
            with self.subTest(code=code):
                feedback=request_feedback(self.message('INVALID_RESPONSE'),self.attempt(code))
                self.assertIn('قالب',feedback['title'])
                self.assertIn('به معنی نبود پاسخ در سند نیست',feedback['detail'])
                self.assertIn('پشتیبانی',feedback['action'])
