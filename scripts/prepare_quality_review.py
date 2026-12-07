"""Package fixed evaluation evidence with an unsigned independent-review form."""
import argparse
import csv
import hashlib
import html
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


def package(dataset, report, destination):
    from app.retrieval.evaluation import validate_corpus
    corpus=json.loads(dataset.read_text(encoding='utf-8'))
    result=json.loads(report.read_text(encoding='utf-8'))
    if result['corpus_sha256']!=validate_corpus(corpus):
        raise ValueError('Dataset does not match the evaluated corpus hash')
    if destination.exists():
        raise ValueError('Review directory already exists; preserve prior review')
    questions={row['id']:row for row in corpus['cases']}
    if {row['case'] for row in result['cases']}!=set(questions):
        raise ValueError('Report does not cover exactly the corpus cases')
    destination.mkdir(parents=True)
    evidence={'dataset_sha256':hashlib.sha256(dataset.read_bytes()).hexdigest(),
              'report_sha256':hashlib.sha256(report.read_bytes()).hexdigest(),
              'corpus':corpus,'report':result,
              'instructions':'Review the answer against the cited source passages and all review_requirements. Record factual accuracy, conditions/exceptions, citation support, concision and unsupported inference. An automatic pass is not a human verdict.'}
    (destination/'evidence.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    sections=[]
    for row in result['cases']:
        case=questions[row['case']]
        cited=set(row.get('cited_passages',[]))
        expected=set(case['relevant'])
        sources=''.join('<details><summary>'+html.escape(p['id'])+
                        (' — ارجاع شده' if p['id'] in cited else ' — شاهد مرجع')+
                        '</summary><pre>'+html.escape(p['text'])+'</pre></details>'
                        for p in corpus['passages'] if p['id'] in cited|expected)
        sections.append('<section><h2>'+html.escape(case['id'])+'</h2><p>'+html.escape(case['question'])+
                        '</p><h3>پاسخ ثبت‌شده</h3><pre>'+html.escape(row.get('answer',row.get('error','بدون پاسخ')))+
                        '</pre><h3>معیارهای اختصاصی داوری</h3><pre>'+html.escape('\n'.join(case.get('review_requirements',[])))+
                        '</pre><h3>شواهد</h3>'+sources+'</section>')
    review_html='''<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><title>بسته داوری مستقل کیفیت</title>
<style>body{max-width:1000px;margin:2rem auto;padding:0 1rem;font:16px/1.8 sans-serif;color:#17212b}section{border-top:1px solid #bbb;margin-top:2rem}pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f7f9;padding:1rem}summary{cursor:pointer}h2{direction:ltr;text-align:right}</style>
<h1>بسته داوری مستقل کیفیت</h1><p>این گزارش پذیرش انسانی نیست. پاسخ را با شواهد، شرایط و استثناها، صحت ارجاع، کوتاهی و استنباط‌های بدون پشتوانه بررسی کنید. نام داور، حکم و دلیل را در independent-review.csv ثبت کنید. قبولی خودکار جای داوری معنایی را نمی‌گیرد.</p>'''
    (destination/'review.html').write_text(review_html+''.join(sections)+'</html>',encoding='utf-8')
    with (destination/'independent-review.csv').open('w',encoding='utf-8-sig',newline='') as target:
        writer=csv.DictWriter(target,fieldnames=['case','reviewer','reviewed_at','verdict','factual_accuracy','conditions_exceptions','citation_support','concision','unsupported_inference','reason'])
        writer.writeheader()
        for row in result['cases']:
            writer.writerow({'case':row['case']})
    return len(result['cases'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset',type=Path)
    parser.add_argument('report',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args()
    print(json.dumps({'cases':package(args.dataset,args.report,args.destination),'human_review_completed':False}))
