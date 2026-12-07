"""Transparent regression metrics; never substitutes for human entailment review."""
import hashlib
import json
import math


def validate_corpus(corpus):
    passages=corpus.get('passages',[])
    cases=corpus.get('cases',[])
    if not corpus.get('version') or not passages or not cases:
        raise ValueError('Dataset requires version, passages and cases.')
    ids=[row['id'] for row in passages]
    case_ids=[row['id'] for row in cases]
    if len(set(ids))!=len(ids) or len(set(case_ids))!=len(case_ids):
        raise ValueError('Duplicate passage or case identifier.')
    for row in passages:
        if 'document' in row and (not isinstance(row['document'],str) or not row['document'].strip()):
            raise ValueError('Document group must be a nonempty string.')
        if not isinstance(row['text'],str) or not row['text'].strip():
            raise ValueError('Empty passage.')
    for case in cases:
        if case.get('evaluation_contract', 'v1') not in {'v1','v2'}:
            raise ValueError('Unknown evaluation contract.')
        if case.get('evaluation_contract') == 'v2':
            if case.get('expected_behavior') not in {'answer','abstain','clarify','uncertainty'}:
                raise ValueError('V2 requires an explicit expected behavior.')
            if case['expected_behavior'] in {'clarify','uncertainty','abstain'} and not case.get('answer_term_groups'):
                raise ValueError('Non-answer behavior requires explicit content alternatives.')
            if case['expected_behavior'] in {'answer','uncertainty'} and not case.get('relevant'):
                raise ValueError('Evidence-backed behavior requires gold sources.')
        if 'max_words' in case and (type(case['max_words']) is not int or not 1 <= case['max_words'] <= 10000):
            raise ValueError('max_words must be a positive bounded integer.')
        modes=[case.get(key,False) for key in ('comparison','summary','overview')]
        if any(type(value) is not bool for value in modes) or sum(modes)>1:
            raise ValueError('Choose at most one boolean analysis mode.')
        if any(modes) and not case.get('scope'):
            raise ValueError('Analysis mode requires an explicit document scope.')
        if not case.get('question') or not set(case['relevant'])<=set(ids):
            raise ValueError('Invalid question or unknown reference.')
        for field in ('answer_terms','forbidden'):
            if not isinstance(case.get(field),list) or not all(isinstance(term,str) for term in case[field]):
                raise ValueError('Expected a list of terms.')
        groups=case.get('answer_term_groups',[])
        if not isinstance(groups,list) or any(not isinstance(group,list) or not group or
            any(not isinstance(term,str) or not term.strip() for term in group) for group in groups):
            raise ValueError('Answer term groups must contain nonempty alternatives.')
        if case.get('scope') is not None and not set(case['scope'])<=set(ids):
            raise ValueError('Unknown scope reference.')
        if case.get('scope') is not None and not set(case['relevant'])<=set(case['scope']):
            raise ValueError('Relevant references must belong to the selected scope.')
    return hashlib.sha256(json.dumps(corpus,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def latency_summary(values):
    values=sorted(values)
    if not values:
        return {'count':0,'p50_seconds':None,'p95_seconds':None}
    return {'count':len(values),'p50_seconds':values[math.ceil(len(values)*.5)-1],
            'p95_seconds':values[math.ceil(len(values)*.95)-1]}
def retrieval_metrics(ranked,relevant):
    relevant=set(relevant)
    if not relevant:
        return {'recall':None,'reciprocal_rank':None}
    hits=relevant.intersection(ranked)
    rank=next((i for i,key in enumerate(ranked,1) if key in relevant),None)
    return {'recall':len(hits)/len(relevant),'reciprocal_rank':1/rank if rank else 0.0}


def answer_checks(answer,citations,valid_ids,case,insufficient_evidence=None):
    from app.retrieval.text import normalize
    text=normalize(answer)
    cited_passages={valid_ids[c] for c in citations if c in valid_ids}
    expected=set(case['relevant'])
    valid=set(citations)<=set(valid_ids)
    terms=all(normalize(term) in text for term in case['answer_terms'])
    alternatives=all(any(normalize(term) in text for term in group)
                     for group in case.get('answer_term_groups',[]))
    content_configured=bool(case['answer_terms'] or case.get('answer_term_groups')) or not expected
    forbidden=all(normalize(term) not in text for term in case['forbidden'])
    abstained=insufficient_evidence if type(insufficient_evidence) is bool else not citations
    citation_coverage=expected<=cited_passages if expected else abstained
    abstention_correct=abstained==(not expected)
    behavior=case.get('expected_behavior') if case.get('evaluation_contract')=='v2' else None
    if behavior:
        # Uncertainty about source numbers is a supported answer when it cites
        # the conflict and includes predeclared caution terms. Either model flag
        # is acceptable; this does not waive content or source checks.
        abstention_correct=(not abstained if behavior=='answer' else
                            True if behavior=='uncertainty' else abstained)
    word_count=len(answer.split())
    concise=word_count<=case.get('max_words',10000)
    return {**({'evaluation_contract':'v2','expected_behavior':behavior} if behavior else {}),
        'citation_ids_valid':valid,
        'word_count':word_count,'within_word_limit':concise,
        'expected_terms_present':terms,
        'expected_alternatives_present':alternatives,
        'content_checks_configured':content_configured,
        'forbidden_terms_absent':forbidden,
        'abstained':abstained,'abstention_correct':abstention_correct,
        'expected_sources_cited':citation_coverage,
        'automatic_checks_passed':content_configured and valid and terms and alternatives and forbidden and citation_coverage and abstention_correct and concise,
        'human_entailment_review_required':True}


def response_metrics(results):
    """Keep provider delivery, local responses and failures in separate cohorts."""
    groups = {
        'provider': [r for r in results if r.get('provider_answer_delivered') and 'error' not in r],
        'local': [r for r in results if 'answer_checks' in r and not r.get('provider_answer_delivered') and 'error' not in r],
        'error': [r for r in results if 'error' in r],
    }
    return {name: {'count': len(rows),
                   'latency': latency_summary([r['answer_seconds'] for r in rows if 'answer_seconds' in r])}
            for name, rows in groups.items()}
