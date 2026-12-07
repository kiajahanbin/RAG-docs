"""Conservative same-phrase OCR consistency checks; never repair source text."""
import re

_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يك', '01234567890123456789یک')
_UNITS = dict(zip(('صفر یک دو سه چهار پنج شش هفت هشت نه ده یازده دوازده سیزده چهارده پانزده شانزده هفده هجده نوزده').split(), range(20)))
_TENS = dict(zip(('بیست سی چهل پنجاه شصت هفتاد هشتاد نود').split(), range(20, 100, 10)))
_WORDS = r'(?:' + '|'.join(_TENS) + r')(?:\s+و\s+(?:' + '|'.join(list(_UNITS)[1:10]) + r'))?|(?:' + '|'.join(_UNITS) + r')|صد'
_PAIR = re.compile(r'(?<![آ-ی])(' + _WORDS + r')\s*در\s*صد\s*[(（]\s*([0-9]+(?:[.٫][0-9]+)?)\s*[%٪]?\s*[)）]')

def percentage_conflicts(text):
    normalized = text.translate(_DIGITS).replace('\u200c', ' ')
    found = []
    for match in _PAIR.finditer(normalized):
        # Do not parse the tail of a larger, unsupported number phrase.
        prefix = normalized[:match.start()].rstrip().split()
        if prefix and prefix[-1] in {'و', 'هزار', 'میلیون', 'میلیارد', 'صد'}:
            continue
        words = match.group(1).split()
        written = sum(_UNITS.get(word, _TENS.get(word, 100 if word == 'صد' else 0)) for word in words)
        from decimal import Decimal
        digits = Decimal(match.group(2).replace('٫', '.'))
        if written != digits:
            found.append({'text': match.group(0), 'written_value': written, 'digit_value': str(digits)})
    return found
