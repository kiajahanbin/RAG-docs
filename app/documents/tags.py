"""Local, explainable tag suggestions. No document text leaves the application."""
import re
from collections import Counter
from app.retrieval.text import normalize

STOP=set('از به در با برای که این آن یک و یا را است هستند بود باشد شده شود می های ها ای تا بر هر خود اما اگر نیز مورد توسط بین درباره صورت باید تواند همه فقط عنوان پس پیش همان دیگر'.split())

def suggest_tags(title,text,limit=8):
    tokens=re.findall(r'[^\W\d_]+',normalize(text[:120000]),re.UNICODE)
    counts=Counter(t for t in tokens if len(t)>2 and t not in STOP)
    phrases=Counter(' '.join(tokens[i:i+2]) for i in range(len(tokens)-1)
        if all(len(t)>2 and t not in STOP for t in tokens[i:i+2]))
    title_tokens=[t for t in re.findall(r'[^\W\d_]+',normalize(title),re.UNICODE) if len(t)>2 and t not in STOP]
    scores={word:float(count) for word,count in counts.items() if count>=2}
    for phrase,count in phrases.items():
        if count>=2:
            scores[phrase]=count*1.8
    for token in title_tokens:
        scores[token]=scores.get(token,0)+5
    selected=[]
    for tag in sorted(scores,key=lambda key:(-scores[key],key)):
        if len(tag)>60 or any(tag in existing.split() for existing in selected):
            continue
        selected.append(tag)
        if len(selected)==limit:
            break
    return selected
