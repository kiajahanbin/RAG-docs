"""Package immutable live evaluation evidence and a blank human review sheet."""
import argparse
import csv
import json
import html
import hashlib
from collections import Counter
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('report', type=Path)
parser.add_argument('destination', type=Path)
parser.add_argument('--dataset', type=Path, required=True)
args = parser.parse_args()
report = json.loads(args.report.read_text(encoding='utf-8'))
assert report.get('fixture_cleaned'), 'Evaluation must finish and clean its fixtures first.'
rows = report['results']
calls = report['provider_calls']
corpus = json.loads(args.dataset.read_text(encoding='utf-8'))
digest = hashlib.sha256(json.dumps(corpus, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
assert digest == report['dataset_sha256'], 'Dataset does not match evaluation evidence.'
assert len(rows) == len(corpus['cases']) * report['repetitions'], 'Expected a complete current-only report.'
assert len({(r['case'], r['repetition']) for r in rows}) == len(rows), 'Duplicate results.'
args.destination.mkdir(parents=True, exist_ok=False)
cases = {c['id']: c for c in corpus['cases']}
passages = {p['id']: p for p in corpus['passages']}
summary = {
    'source': str(args.report), 'dataset_sha256': report['dataset_sha256'],
    'summary': report['summary'], 'indexed_chunks': report.get('indexed_chunks'),
    'cases': {case: {
        'runs': len(selected),
        'passes': sum(r.get('checks', {}).get('automatic_checks_passed', False) for r in selected),
        'errors': sum('error_type' in r for r in selected),
    } for case in dict.fromkeys(r['case'] for r in rows)
       if (selected := [r for r in rows if r['case'] == case])},
    'provider_calls': {op: {
        'calls': len(selected), 'transport_success': sum(c['success'] for c in selected),
        'valid_ranking': sum(c.get('valid_ranking', False) for c in selected),
    } for op in ('embedding', 'rerank', 'chat')
       if (selected := [c for c in calls if c['operation'] == op])},
    'attempt_error_codes': dict(Counter(a['error_code'] for r in rows for a in r.get('attempts', []) if a.get('error_code'))),
    'human_review': 'pending', 'limits': report['limits'],
}
(args.destination / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
with (args.destination / 'human-review.csv').open('w', encoding='utf-8-sig', newline='') as stream:
    writer = csv.writer(stream)
    writer.writerow(['case', 'repetition', 'answer', 'cited_passages', 'error', 'correctness', 'grounding', 'clarity', 'reviewer', 'notes'])
    for row in rows:
        writer.writerow([row['case'], row['repetition'], row.get('answer', ''),
                         ','.join(row.get('cited_passages', [])), row.get('error_type', ''), '', '', '', '', ''])
escape = lambda value: html.escape(str(value))
sections = []
for row in rows:
    case = cases[row['case']]
    evidence = ''.join('<li><b>' + escape(key) + '</b><p>' + escape(passages[key]['text']) + '</p></li>' for key in case['scope'])
    sections.append('<section><h2>' + escape(row['case']) + ' / ' + str(row['repetition']) +
                    '</h2><h3>سؤال</h3><p>' + escape(case['question']) +
                    '</p><pre>' + escape(json.dumps(case.get('history', {}), ensure_ascii=False)) +
                    '</pre><h3>پاسخ</h3><p>' + escape(row.get('answer', row.get('error_type', ''))) +
                    '</p><p>' + escape(', '.join(row.get('cited_passages', []))) +
                    '</p><h3>شواهد</h3><ul>' + evidence + '</ul></section>')
(args.destination / 'review.html').write_text('<!doctype html><meta charset="utf-8"><html lang="fa" dir="rtl"><title>داوری کیفیت</title><style>body{max-width:960px;margin:2rem auto;font:18px sans-serif;line-height:1.9}section{border-bottom:1px solid #ccc}p,pre{white-space:pre-wrap}</style>' + ''.join(sections) + '</html>', encoding='utf-8')
print(json.dumps(summary, ensure_ascii=False))
