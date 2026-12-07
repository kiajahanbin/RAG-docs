from types import SimpleNamespace
from django.test import SimpleTestCase
from app.chat.dialogue import retrieval_query, missing_subject
from app.documents.status import processing_guidance


class DialogueJourneyTests(SimpleTestCase):
    def test_clarification_only_for_unresolved_subject_without_history(self):
        self.assertTrue(missing_subject('این چیست؟',[]))
        self.assertFalse(missing_subject('این چیست؟',[SimpleNamespace(question='نرخ مالیات چیست؟')]))
        self.assertFalse(missing_subject('مالیات چیست؟',[]))

    def test_independent_question_does_not_inherit_old_subject(self):
        prior=[SimpleNamespace(question='مرخصی کارکنان چه شرایطی دارد؟',answer='untrusted answer')]
        question='مهلت پرداخت مالیات شرکت در قرارداد چقدر است؟'
        self.assertEqual(retrieval_query(question,prior),question)

    def test_followup_uses_questions_but_never_prior_answer_as_evidence(self):
        prior=[SimpleNamespace(question='مهلت پرداخت چیست؟',answer='secret unsupported assertion')]
        query=retrieval_query('استثناهای آن چیست؟',prior)
        self.assertIn(prior[0].question,query)
        self.assertNotIn(prior[0].answer,query)

    def test_context_is_bounded_and_new_thread_is_unchanged(self):
        question='بیشتر توضیح بده'
        self.assertEqual(retrieval_query(question,[]),question)
        self.assertLessEqual(len(retrieval_query(question,[SimpleNamespace(question='x'*4000)]*6)),len(question)+2002)

    def test_pending_version_does_not_claim_previous_version_is_unavailable(self):
        guidance=processing_guidance('READY',SimpleNamespace(status='RUNNING'))
        self.assertIn('نسخهٔ آمادهٔ قبلی',guidance)
        self.assertNotEqual(guidance,processing_guidance('READY',SimpleNamespace(status='DONE')))
