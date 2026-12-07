"""Heuristics flag weak extraction, never certify semantic OCR correctness."""
import unicodedata

def numeric_accuracy_unverified(stats):
    stats=stats or {}
    if 'numeric_accuracy_unverified' in stats:
        return bool(stats['numeric_accuracy_unverified'])
    # Historical OCR reports predate numeric checks. Missing metadata is not a
    # successful verification; do not silently suppress their review warning.
    return bool(stats.get('ocr_blocks'))

def needs_ocr(text):
    chars=[c for c in text if not c.isspace()]
    if len(chars)<60:
        return True
    corrupt=sum(c=='\ufffd' or unicodedata.category(c) in {'Co','Cc'} for c in chars)
    return corrupt/max(1,len(chars))>.02 or sum(c.isalnum() for c in chars)/len(chars)<.4

def extraction_report(blocks, previous_stats=None):
    weak=[block[0] for block in blocks if needs_ocr(block[1])]
    from app.retrieval.numeric_quality import numeric_tokens
    numeric_ocr=[b[0] for b in blocks if len(b)>2 and b[2]=='ocr' and numeric_tokens(b[1])]
    fallbacks=[b[0] for b in blocks if len(b)>3 and b[3].get('ocr_fallback')]
    disagreements=[b[0] for b in blocks if len(b)>3 and b[3].get('numeric_disagreement')]
    from app.retrieval.source_consistency import percentage_conflicts
    conflicts=[b[0] for b in blocks if percentage_conflicts(b[1])]
    previous_warning=numeric_accuracy_unverified(previous_stats)
    return {'ocr_fallback_locations':fallbacks[:500], 'numeric_disagreement_locations':disagreements[:500],
        'numeric_source_conflict_locations':conflicts[:500],
        'numeric_accuracy_unverified':bool(numeric_ocr or disagreements or fallbacks or conflicts) or previous_warning,
        'numeric_ocr_locations':numeric_ocr[:500],
        'numeric_review_reason':('independent_readings_disagree' if disagreements else
            'ocr_reading_truncated' if fallbacks else 'ocr_numbers_unverified' if numeric_ocr else
            'previous_warning_preserved' if previous_warning else ''),
        'blocks':len(blocks),'characters':sum(len(b[1]) for b in blocks),
        'empty_locations':[b[0] for b in blocks if not b[1].strip()][:500],
        'ocr_blocks':sum(len(b)>2 and b[2]=='ocr' for b in blocks),
        'weak_locations':weak[:100],
        'locations':[{'locator':b[0],'characters':len(b[1])} for b in blocks[:500]],
        'note':'Heuristic extraction coverage; not a guarantee of OCR correctness.'}


def select_pdf_reading(embedded, recognized):
    """Avoid silently replacing usable text with an empty or badly truncated OCR read."""
    from app.retrieval.numeric_quality import compare_numbers
    original_size=len(embedded.strip())
    fallback=bool(original_size and (
        not recognized.strip() or
        (original_size>=60 and len(recognized.strip())<original_size*.5) or
        (not needs_ocr(embedded) and needs_ocr(recognized))))
    mismatch=bool(embedded.strip() and recognized.strip() and
        compare_numbers(embedded,recognized)['requires_review'])
    return (embedded if fallback else recognized, 'original' if fallback else 'ocr',
        {'ocr_fallback':fallback,'numeric_disagreement':mismatch})
