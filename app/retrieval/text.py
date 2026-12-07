import re
import unicodedata

TRANSLATION = str.maketrans('يك٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', 'یک01234567890123456789')


def normalize(text):
    text = unicodedata.normalize('NFKC', text).translate(TRANSLATION)
    text = re.sub('[\u064b-\u065f\u0670\u0640]', '', text)
    return ' '.join(text.replace('\u200c', ' ').split()).casefold()


def chunk_text(text, size=1800, overlap=240):
    """Character-bounded baseline; tokenizer-based 600-token chunking is pending."""
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError('Invalid chunk limits')
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            boundary = text.rfind(' ', start + size // 2, end)
            if boundary > start:
                end = boundary
        if text[start:end].strip():
            yield start, end, text[start:end]
        if end == len(text):
            break
        start = max(start + 1, end - overlap)


def reciprocal_rank_fusion(rankings, k=60):
    scores = {}
    for ranking in rankings:
        seen = set()
        for rank, identifier in enumerate(ranking, 1):
            if identifier not in seen:
                scores[identifier] = scores.get(identifier, 0) + 1 / (k + rank)
                seen.add(identifier)
    return sorted(scores, key=lambda identifier: (-scores[identifier], str(identifier)))
