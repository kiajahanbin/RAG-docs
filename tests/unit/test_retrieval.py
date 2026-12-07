import unittest
from app.retrieval.text import chunk_text, normalize, reciprocal_rank_fusion


class RetrievalTests(unittest.TestCase):
    def test_persian_arabic_variants_and_numbers(self):
        self.assertEqual(normalize('كِتاب يک ۱۲٣\u200cصفحه'), 'کتاب یک 123 صفحه')

    def test_normalization_idempotent(self):
        value = '  پژوهش\u200cهاي   ۱۴۰۵  '
        self.assertEqual(normalize(value), normalize(normalize(value)))

    def test_chunk_offsets_preserve_original_and_cover_text(self):
        original = ('گزارشِ سازمان ۱۲۳\n' * 150).strip()
        chunks = list(chunk_text(original))
        covered = set()
        for start, end, text in chunks:
            self.assertEqual(original[start:end], text)
            self.assertLessEqual(len(text), 1800)
            covered.update(range(start, end))
        self.assertEqual(covered, set(range(len(original))))

    def test_invalid_chunking_cannot_loop_forever(self):
        with self.assertRaises(ValueError):
            list(chunk_text('x', size=10, overlap=10))

    def test_rrf_uses_ranks_and_ignores_duplicate_in_one_ranking(self):
        self.assertEqual(reciprocal_rank_fusion([['a', 'b'], ['b', 'c']])[0], 'b')
        self.assertEqual(reciprocal_rank_fusion([['a', 'a', 'a'], ['b'], ['b']])[0], 'b')
