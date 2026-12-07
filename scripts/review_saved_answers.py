"""Local-only, hash-bound review of saved customer answer snapshots."""
import argparse
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.chat.evidence_checks import evidence_review

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument('--report',action='append',required=True)
 parser.add_argument('--output',required=True)
 args=parser.parse_args()
 output=Path(args.output)
 if output.exists() or output.with_suffix('.md').exists():
  parser.error('Review output exists; choose a new name to preserve review history.')
 records=[];sources=[]
 for name in args.report:
  path=Path(name);raw=path.read_bytes();report=json.loads(raw)
  digest=hashlib.sha256(raw).hexdigest()
  sources.append({'path':str(path),'sha256':digest})
  for case in report['cases']:
   if not case.get('answer'):continue
   evidence=case.get('evidence',[])
   texts={str(item['id']):item['text'] for item in evidence}
   citations=case.get('citations',[])
   records.append({'case':case['case'],'snapshot_sha256':digest,
    'question':case['question'],'answer':case['answer'],'citations':citations,
    'missing_evidence_ids':[key for key in citations if key not in texts],
    'evidence':evidence,'numeric_review':evidence_review(case['answer'],[texts[key] for key in citations if key in texts]),
    'human_verdict':'pending','reviewer':'','reason':''})
 result={'sources':sources,'cases':records,'production_quality_verified':False,
  'limits':'Numeric matching is advisory, not entailment. Evidence is a historical snapshot, not a current authorization check.'}
 output.parent.mkdir(parents=True,exist_ok=True)
 output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 lines=['# بررسی پاسخ‌های واقعی ذخیره‌شده','',
  'فقط بررسی محلی؛ ارسال AI انجام نشده است. داوری انسانی ثبت نشده. برای صحت OCR اصل صفحه نیز باید بررسی شود.','']
 for row in records:
  lines.extend(['## '+row['case'],'','هش گزارش: '+row['snapshot_sha256'],''])
  for title,value in [('پرسش',row['question']),('پاسخ',row['answer'])]:
   lines.extend([title+':','']);lines.extend('    '+part for part in value.splitlines());lines.append('')
  lines.extend(['اعداد نیازمند بررسی: '+('، '.join(row['numeric_review']['unmatched']) or 'مغایرت عددیِ قابل تشخیص پیدا نشد؛ تأیید صحت نیست.'),''])
  for conflict in row['numeric_review']['source_conflicts']:
   lines.extend(['ناسازگاری عدد حروفی و رقمی در منبع: '+conflict['text'],''])
  for evidence in row['evidence']:
   lines.extend(['منبع '+str(evidence['id'])+' — '+str(evidence.get('locator','')),''])
   lines.extend('    '+part for part in evidence['text'].splitlines());lines.append('')
  lines.extend(['تصمیم داور: بررسی‌نشده','کنترل شود: ادعا با شاهد؛ استثنا و نفی؛ صریح یا استنباطی بودن تعریف؛ عدد با تصویر اصلی.',''])
 output.with_suffix('.md').write_text('\n'.join(lines),encoding='utf-8')
 print(json.dumps({'answers':len(records),'numeric_flags':sum(row['numeric_review']['needs_review'] for row in records),'source_conflicts':sum(row['numeric_review']['source_conflict_count'] for row in records),'human_pending':len(records)}))
if __name__=='__main__':main()
