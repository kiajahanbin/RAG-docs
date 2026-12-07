"""Recompute quality checks from saved answers; never trust aggregate scores."""
from .evaluation import answer_checks, validate_corpus
from .human_review import build_review, summarize_review


def quality_gate(corpus, report, review=None):
    packet = build_review(corpus, report)  # verifies hash, exact cases and source IDs
    expected = {case['id']:case for case in corpus['cases']}
    valid = {passage['id']:passage['id'] for passage in corpus['passages']}
    failures = []
    for result in report['cases']:
        case = expected[result['case']]
        if result.get('error') or not isinstance(result.get('answer'),str) or not result['answer'].strip():
            failures.append({'case':case['id'],'reason':'answer_missing_or_provider_error'})
            continue
        checks = answer_checks(result['answer'],result.get('cited_passages',[]),valid,case,result.get('insufficient_evidence'))
        if not checks['automatic_checks_passed']:
            failures.append({'case':case['id'],'reason':'content_or_evidence_regression','checks':checks})
    human = summarize_review(corpus,report,review if review is not None else packet)
    return {'corpus_sha256':validate_corpus(corpus),'cases':len(expected),
            'regression_passed':not failures,'failures':failures,
            'human_review':human,
            'sample_accepted':not failures and human['review_complete'] and human['fail']==0,
            'production_quality_verified':False,
            'limits':'Acceptance applies only to this corpus and answer snapshot, not all customer documents.'}
