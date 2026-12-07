"""Bind human review worksheets to the exact corpus and generated report."""
import hashlib
import json
from app.retrieval.evaluation import validate_corpus


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def build_review(corpus, report):
    if report.get('corpus_sha256') != validate_corpus(corpus):
        raise ValueError('Corpus does not match evaluation report.')
    cases = {row['id']: row for row in corpus['cases']}
    passages = {row['id']: row['text'] for row in corpus['passages']}
    results = report.get('cases', [])
    if len(results) != len(cases) or {r['case'] for r in results} != set(cases):
        raise ValueError('Evaluation cases are missing or duplicated.')
    reviews = []
    for result in results:
        case = cases[result['case']]
        cited = result.get('cited_passages', [])
        if not set(cited) <= set(passages):
            raise ValueError('Unknown cited passage.')
        reviews.append({
            'case': case['id'], 'question': case['question'],
            'answer': result.get('answer'), 'error': result.get('error'),
            'expected_sources': case['relevant'], 'cited_sources': cited,
            **({'reference_answer': case['reference_answer'],
                'reference_status': case.get('reference_status', 'unverified')}
               if 'reference_answer' in case else {}),
            'evidence': {key: passages[key] for key in sorted(set(cited) | set(case['relevant']))},
            'reviewer': '', 'reviewed_at': '',
            'verdict': 'pending', 'abstention_correct': None,
            'claims': [], 'notes': '',
        })
    return {'schema_version': 1, 'corpus_sha256': report['corpus_sha256'],
            'report_sha256': digest(report), 'production_quality_verified': False,
            'instructions': 'For each claim, record text, evidence IDs, supported (true/false), '
                            'and rationale. Review negation, dates, numbers, inference and abstention. '
                            'Use verdict pass/fail only after human review; errors are fail.',
            'cases': reviews}


def summarize_review(corpus, report, review):
    """Validate human decisions against immutable evidence; never certify production."""
    expected = build_review(corpus, report)
    for key in ('schema_version', 'corpus_sha256', 'report_sha256'):
        if review.get(key) != expected[key]:
            raise ValueError('Review does not match the original report.')
    rows = review.get('cases', [])
    if len(rows) != len(expected['cases']) or {r['case'] for r in rows} != {r['case'] for r in expected['cases']}:
        raise ValueError('Review cases are missing or duplicated.')
    originals = {r['case']: r for r in expected['cases']}
    counts = {'pass': 0, 'fail': 0, 'pending': 0}
    for row in rows:
        original = originals[row['case']]
        for key in ('question', 'answer', 'error', 'expected_sources', 'cited_sources', 'evidence',
                    *(['reference_answer', 'reference_status'] if 'reference_answer' in original else [])):
            if row.get(key) != original[key]:
                raise ValueError('Reviewed answer or evidence was modified.')
        verdict = row.get('verdict')
        if verdict not in counts:
            raise ValueError('Unknown verdict.')
        if verdict != 'pending':
            if not row.get('reviewer', '').strip() or not row.get('reviewed_at', '').strip():
                raise ValueError('Completed review requires reviewer and timestamp.')
            from datetime import datetime
            try:
                timestamp = datetime.fromisoformat(row['reviewed_at'])
            except (TypeError, ValueError):
                raise ValueError('Invalid review timestamp.') from None
            if timestamp.tzinfo is None:
                raise ValueError('Review timestamp requires timezone.')
        claims = row.get('claims', [])
        if not isinstance(claims, list):
            raise ValueError('Claims must be a list.')
        for claim in claims:
            if not isinstance(claim, dict) or not isinstance(claim.get('supported'), bool):
                raise ValueError('Each claim requires a boolean support decision.')
            if not claim.get('text', '').strip() or not claim.get('rationale', '').strip():
                raise ValueError('Each claim requires text and rationale.')
            sources = claim.get('evidence_ids')
            if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
                raise ValueError('Claim evidence IDs must be a list of strings.')
            if not set(sources) <= set(original['cited_sources']):
                raise ValueError('Claim references evidence not cited by the answer.')
            if claim['supported'] and not sources:
                raise ValueError('Supported claim requires cited evidence.')
        if verdict == 'pass':
            if original['error'] or not original['answer']:
                raise ValueError('Missing answers and service errors cannot pass.')
            if row.get('abstention_correct') is not True:
                raise ValueError('Passing review requires correct answer/abstention decision.')
            if original['expected_sources'] and not claims:
                raise ValueError('Answerable case requires claim review.')
            if any(not claim['supported'] for claim in claims):
                raise ValueError('Unsupported claims cannot pass.')
        counts[verdict] += 1
    total = len(rows)
    return {'total': total, **counts, 'review_complete': counts['pending'] == 0,
            'accepted_fraction_of_all_cases': counts['pass'] / total if total else None,
            'production_quality_verified': False,
            'limits': 'Human decisions are recorded, not independently verified. This sample does not certify production quality.'}
