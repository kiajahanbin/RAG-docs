"""Deterministic review aids, not semantic entailment or legal certification."""
import re
from decimal import Decimal
_TRANSLATION=str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك','01234567890123456789یک')
_NUMBER=r'(?<![0-9.,٬٫])[+-]?[0-9]+(?:[٬,][0-9]{3})*(?:[.٫][0-9]+)?'
_RULES=[
 ('ماده',re.compile(r'ماده\s*[:(]?\s*([0-9]+)(?:\s*(مکرر))?')),
 ('تبصره',re.compile(r'تبصره\s*[:(]?\s*([0-9]+)')),
 ('درصد',re.compile('('+_NUMBER+r')\s*(?:درصد|[%٪])')),
 ('مبلغ',re.compile('('+_NUMBER+r')\s*(?:(هزار|میلیون|میلیارد)\s*)?(ریال|تومان)')),
 ('مدت',re.compile('('+_NUMBER+r')\s*(روز(?:\s+کاری)?|ماه|سال|ساعت|هفته)(?![آ-ی])')),
 ('تاریخ',re.compile(r'(?<![0-9])([0-9]{4}[/\-][0-9]{1,2}[/\-][0-9]{1,2})(?![0-9])')),
]
def numeric_claims(text):
    text=text.translate(_TRANSLATION).replace('\u200c',' ').replace('−','-')
    found={}
    for kind,pattern in _RULES:
        for match in pattern.finditer(text):
            value=match.group(1).replace(',','').replace('٬','').replace('٫','.')
            qualifier=match.group(2) if pattern.groups>1 else ''
            if kind == 'مبلغ':
                scale={'هزار':1000,'میلیون':1000000,'میلیارد':1000000000}.get(qualifier,1)
                value=str((Decimal(value)*scale).normalize())
                qualifier=match.group(3)
            elif kind == 'تاریخ':
                value='/'.join(str(int(part)) for part in re.split(r'[/\-]',value))
            else:
                value=str(Decimal(value).normalize())
                qualifier=' '.join((qualifier or '').split())
            key=(kind,value,qualifier or '')
            found.setdefault(key,match.group(0))
    return found

def evidence_review(answer,cited_texts):
    from app.retrieval.source_consistency import percentage_conflicts
    cited_texts=list(cited_texts)
    conflicts=[item for text in cited_texts for item in percentage_conflicts(text)]
    claims=numeric_claims(answer)
    observed=set()
    for text in cited_texts:
        observed.update(numeric_claims(text))
    missing=[label for key,label in claims.items() if key not in observed]
    return {'checked_count':len(claims),'unmatched_count':len(missing),
            'unmatched':missing[:12],'needs_review':bool(missing),
            'source_conflicts':conflicts[:12], 'source_conflict_count':len(conflicts),
            'semantic_verification':False}
