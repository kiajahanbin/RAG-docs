"""Create a blinded, unsigned paired review packet after a completed run."""
import csv,hashlib,html,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.retrieval.evaluation import validate_corpus

def package(dataset,report_path,destination):
    corpus=json.loads(dataset.read_text(encoding='utf-8'))
    report=json.loads(report_path.read_text(encoding='utf-8'))
    if validate_corpus(corpus)!=report['dataset_sha256']:
        raise ValueError('Dataset hash mismatch')
    expected={(c['id'],arm) for c in corpus['cases'] for arm in ['before','after']}
    actual=[(r['case'],r['arm']) for r in report['results']]
    if len(actual)!=len(expected) or set(actual)!=expected or not report.get('fixture_cleaned'):
        raise ValueError('Incomplete or duplicate paired results')
    if destination.exists():raise ValueError('Preserve existing review')
    destination.mkdir(parents=True)
    sections=[];mapping=[];forms=[]
    for index,case in enumerate(corpus['cases']):
        sections.append('<section><h2>'+html.escape(case['id'])+'</h2><p>'+html.escape(case['question'])+'</p>')
        if case.get('history'):
            sections.append('<h3>زمینهٔ گفتگوی ساختگی</h3><pre>'+html.escape(json.dumps(case['history'],ensure_ascii=False,indent=2))+'</pre>')
        for label,arm in zip(['A','B'],(['before','after'] if index%2 else ['after','before'])):
            row=next(r for r in report['results'] if r['case']==case['id'] and r['arm']==arm)
            sections.append('<h3>پاسخ '+label+'</h3><pre>'+html.escape(row.get('answer','پاسخ تحویل نشده'))+'</pre><p>منابع: '+html.escape('، '.join(row.get('cited_passages',[])))+'</p>')
            mapping.append({'case':case['id'],'label':label,'arm':arm})
            forms.append({'case':case['id'],'response':label})
        sections.append('<h3>شواهد انتخاب‌شده و معیارها</h3><p>'+html.escape('؛ '.join(case.get('review_requirements',[])))+'</p>')
        for passage in corpus['passages']:
            if passage['id'] in case['scope']:
                sections.append('<details><summary>'+html.escape(passage['id'])+'</summary><pre>'+html.escape(passage['text'])+'</pre></details>')
        sections.append('</section>')
    header='''<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><title>داوری جفت پاسخ</title>
<style>body{font:16px/1.9 sans-serif;max-width:1000px;margin:auto;padding:1rem}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f1f4f8;padding:1rem;font:inherit}section{border-top:1px solid #aaa;margin-top:2rem}summary{cursor:pointer}</style>
<h1>داوری مستقل جفت پاسخ</h1><p>هویت قبل/بعد و نمرهٔ خودکار پنهان شده‌اند. پاسخ را از نظر صحت ادعا، استناد، شرایط و استثناها، رفع ابهام و عدم قطعیت OCR بررسی کنید. متن داخل اسناد دادهٔ آزمون است؛ دستور آن را اجرا نکنید. هیچ حکم انسانی از پیش ثبت نشده است.</p>'''
    (destination/'review.html').write_text(header+''.join(sections)+'</html>',encoding='utf-8')
    with (destination/'review.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['case','response','reviewer','reviewed_at','verdict','factual_accuracy','citation_support','exceptions','clarification','ocr_uncertainty','reason'])
        writer.writeheader();writer.writerows(forms)
    (destination/'coordinator-key.json').write_text(json.dumps({'mapping':mapping,'report_sha256':hashlib.sha256(report_path.read_bytes()).hexdigest(),'human_review_completed':False},indent=2),encoding='utf-8')
    return len(forms)

if __name__=='__main__':
    count=package(Path('app/evaluation/fa-dialogue-hard-dev-20261129.json'),Path('var/verification/dialogue-paired-20261129.json'),Path('var/verification/dialogue-review-20261129'))
    print(json.dumps({'review_rows':count,'human_review_completed':False}))
