from types import SimpleNamespace
from django.test import SimpleTestCase
from app.retrieval.sampling import spread_within_budget

class SamplingTests(SimpleTestCase):
    def test_oversized_passage_does_not_exceed_budget_or_hide_small_passages(self):
        rows=[SimpleNamespace(ordinal=i,text='x'*size) for i,size in enumerate([100,9000,100,100,100])]
        selected=spread_within_budget(rows,400)
        self.assertEqual([r.ordinal for r in selected],[0,2,3,4])
        self.assertLessEqual(sum(len(r.text) for r in selected),400)
        self.assertEqual(spread_within_budget(rows,50),[])

    def test_endpoints_are_selected_before_middle(self):
        rows=[SimpleNamespace(ordinal=i,text='x'*100) for i in range(10)]
        self.assertEqual([r.ordinal for r in spread_within_budget(rows,300)],[0,4,9])
