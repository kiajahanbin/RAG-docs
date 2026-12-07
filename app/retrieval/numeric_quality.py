"""Compare independent readings; disagreement is a review signal, not a correction."""
import re
from collections import Counter
from app.retrieval.text import normalize


def numeric_tokens(text):
    # Preserve signs, date separators and percent markers. Only normalize
    # unambiguous glyph variants; never guess whether punctuation is an OCR error.
    text=normalize(text).translate(str.maketrans({'٫':'.','٬':',','−':'-','٪':'%'}))
    return re.findall(r'(?<!\w)[+-]?\d+(?:[.,/]\d+)*(?:\s*%)?(?!\w)',text)


def compare_numbers(embedded, ocr):
    left_sequence=[re.sub(r'\s+','',token) for token in numeric_tokens(embedded)]
    right_sequence=[re.sub(r'\s+','',token) for token in numeric_tokens(ocr)]
    left,right=Counter(left_sequence),Counter(right_sequence)
    order_changed=left==right and left_sequence!=right_sequence
    return {'embedded_numbers':dict(left), 'ocr_numbers':dict(right),
            'only_embedded':dict(left-right), 'only_ocr':dict(right-left),
            'number_order_changed':order_changed,
            'requires_review':left_sequence != right_sequence,
            'accuracy_verified':False}
