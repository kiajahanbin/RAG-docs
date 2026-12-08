"""Evidence-backed claim rendering; exact quotations are not entailment proof."""
import re
from .response_validation import InvalidAnswer

POLICY = (
 'First decide whether the evidence answers the specific question. '
 'If the requested fact, amount, rule or date is absent, set insufficient_evidence=true, '
 'put a direct explanation of what is missing in answer, and return claims=[] and citations=[]. '
 'Absence of evidence is not evidence that a rule does not exist. Never open an abstention '
 'with a categorical yes/no, deny an unstated obligation, or endorse a premise from the question. '
 'Lead in Persian with the missing fact and an explicit limitation, such as '
 '"در شواهد موجود، ... مشخص نشده است". Keep this brief; do not list unrelated supported facts. '
 'Related facts do not answer a missing fact: do not substitute payment deadlines for penalties, '
 'a previous period for the requested period, or general conditions for an unstated amount. '
 'For partially supported answers, keep insufficient_evidence=true and explain the limitation in answer; '
 'any claims must concern only the supported part of the actual question. '
 'For this question return claims as an array, at most 8 entries. Each entry has '
 'statement, scope, exceptions, basis (explicit or inference), evidence_id, quote. '
 'All claim fields must be nonempty strings. If no exception is supplied, state that it is not specified. '
 'Preserve residence, nationality, territorial scope, conditions and exceptions in separate fields. '
 'Do not merge income earned IN a country with income received FROM it. '
 'If discussing an exemption, include supplied exceptions to it. '
 'For a definition inferred from document structure, basis MUST be inference. '
 'quote must be an exact contiguous excerpt of the supplied evidence, not invented or paraphrased. '
 'Use empty claims only with insufficient_evidence=true. All claims evidence IDs must appear in citations. '
 'The UI renders these fields as the answer: provide the useful explanation here, not only in answer. '
 'If no exception is stated in the cited excerpt, say it is not specified in this excerpt, never that none exists.'
 'Keep all fields concise: target 150 Persian words total including quotes so the rendered answer with labels stays below 220 words, unless detail is explicitly requested. '
 'Use only claims needed to answer this question. Do not repeat a rule in multiple claims. '
 'Do not add illustrative balances, full rate tables or speculative explanations when only a field meaning or a narrow rule was asked. '
 'Use the shortest exact quote that supports the claim and preserves its qualification; never cut out a relevant negation. '
 'Cover every distinct category requested, combining only categories with identical conditions.'
 'For a question limited to a particular year, period or entity, answer only that scope; '
 'do not add historical comparisons or quote amounts for other years unless the question asks for them. '
 'File provenance is shown by the UI: do not repeat upload versions or legal-edition caveats in every claim. '
 'Mention legal applicability only when the question or a real source conflict makes it relevant.'
)

def required_for(question):
    return bool(question.strip())

def claim_schema(ids):
    fields={key:{'type':'string','minLength':1} for key in ('statement','scope','exceptions','quote')}
    fields['quote']['minLength']=12
    fields['basis']={'type':'string','enum':['explicit','inference']}
    fields['evidence_id']={'type':'string','enum':sorted(set(ids))}
    return {'type':'array','maxItems':8,'items':{'type':'object','additionalProperties':False,
            'properties':fields,'required':list(fields)}}

def render_claims(payload, sources, aliases):
    claims=payload.get('claims')
    # Some compatible gateways omit the required empty array on a complete
    # abstention. This is equivalent to [], only when no citations or claims
    # were supplied. Never repair null/malformed claims or a substantive answer.
    if 'claims' not in payload and payload.get('insufficient_evidence') is True and payload.get('citations') == []:
        claims=[]
    if not isinstance(claims,list) or len(claims)>8:
        raise InvalidAnswer('OUTPUT_CLAIMS_SCHEMA')
    if not claims:
        if payload.get('insufficient_evidence') is True:return payload['answer']
        raise InvalidAnswer('OUTPUT_CLAIMS_MISSING')
    output=[]
    for claim in claims:
        if not isinstance(claim,dict) or any(not isinstance(claim.get(k),str) or not claim[k].strip() for k in ('statement','scope','exceptions','basis','quote','evidence_id')):
            raise InvalidAnswer('OUTPUT_CLAIMS_SCHEMA')
        key=aliases.get(claim['evidence_id'],claim['evidence_id'])
        if key not in payload['citations'] or key not in sources:
            raise InvalidAnswer('OUTPUT_CLAIM_SOURCE')
        quote=claim['quote'].strip()
        normalize=lambda value: re.sub(r'\s+', ' ', value.replace('\u200c',' ')).strip()
        if len(quote)<12 or normalize(quote) not in normalize(sources[key]):
            raise InvalidAnswer('OUTPUT_CLAIM_QUOTE')
        if claim['basis'] not in ('explicit','inference'):
            raise InvalidAnswer('OUTPUT_CLAIMS_SCHEMA')
        label='برداشت از متن' if claim['basis']=='inference' else 'بر اساس شاهد'
        output.append(f"{label}: {claim['statement']}\nدامنه و شرایط: {claim['scope']}\nاستثناها: {claim['exceptions']}\nعبارت شاهد: «{quote}»")
    answer='\n\n'.join(output)
    # Rendering supported claims must not erase the provider's explicit
    # limitation. Validate every claim above before preserving that explanation.
    if payload.get('insufficient_evidence') is True:
        limitation=payload.get('answer')
        if not isinstance(limitation,str) or not limitation.strip():
            raise InvalidAnswer('OUTPUT_ANSWER')
        answer=limitation.strip()+'\n\n'+answer
    if len(answer)>20000:raise InvalidAnswer('OUTPUT_ANSWER')
    return answer
