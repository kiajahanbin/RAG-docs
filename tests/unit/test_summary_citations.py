from django.test import SimpleTestCase
from app.chat.long_summary import expand_summary_citations


class SummaryCitationTests(SimpleTestCase):
    def test_selected_note_retains_all_of_its_evidence(self):
        notes=[{'ids':['E1','E2']},{'ids':['E3','E4']},{'ids':['E5']}]
        self.assertEqual(expand_summary_citations(['E1','E4'],notes),['E1','E4','E2','E3'])

    def test_abstention_and_unselected_notes_do_not_acquire_citations(self):
        self.assertEqual(expand_summary_citations([], [{'ids':['E1']}]),[])
        self.assertEqual(expand_summary_citations(['E1'], [{'ids':[]},{'ids':['E2']}]),['E1'])
