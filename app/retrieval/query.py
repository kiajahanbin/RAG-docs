"""Bounded Persian query expansion; never changes source text."""
import re
from .text import normalize

STOP = set('از به در با و یا را که این آن یک برای چیست چه هستند است باشد می آیا لطفا بگو مورد درباره'.split())
ALIASES = {
    'پرسنل': ('پرسنل', 'کارکنان'),
    'کارکنان': ('پرسنل', 'کارکنان'),
    'افرادی': ('افراد','اشخاص','شخص'),
    'افراد': ('افراد', 'اشخاص', 'شخص'),
    'اشخاص': ('افراد', 'اشخاص', 'شخص'),
    'فرد': ('فرد', 'شخص'),
    'کسانی': ('افراد', 'اشخاص', 'شخص'),
    'مشمول': ('مشمول', 'شمول'),
}

def query_groups(question):
    words = list(dict.fromkeys(re.findall(r'\w+', normalize(question))))
    groups = []
    for word in words:
        if word in STOP or len(word) < 2 and not word.isdigit():
            continue
        group = ALIASES.get(word, (word,))
        if group not in groups:
            groups.append(group)
    return groups[:24]
