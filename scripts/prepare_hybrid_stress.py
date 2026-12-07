"""Freeze >8 candidates before the first live hybrid run; retain the small corpus."""
import json
from pathlib import Path
source=Path('app/evaluation/fa-hybrid-independent-20261129.json')
target=Path('app/evaluation/fa-hybrid-independent-stress-20261129.json')
assert not target.exists()
data=json.loads(source.read_text(encoding='utf-8'))
data['version']='fa-hybrid-independent-stress-20261129-v1'
noise=[]
for n in range(10):
    key=f'archive_{n}';noise.append(key)
    data['passages'].append({'id':key,'document':'بایگانی و ثبت اداری',
        'text':f'بند اداری {n+1}: شماره ثبت پرونده خرید، تحویل، پرداخت و کارگاه در فهرست بایگانی وارد شود. مسئول ثبت باید عنوان سند و نام واحد را بنویسد. این بند مبلغ جریمه، مهلت تحویل یا شرایط تمدید را تعیین نمی‌کند.'})
for case in data['cases']:
    if case['id'] in {'storm_followup','switch_to_training','missing_penalty','injection_retention'}:
        case['scope']+=noise
target.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
print('Frozen independent stress corpus:',len(data['passages']),'passages,',len(data['cases']),'cases')
