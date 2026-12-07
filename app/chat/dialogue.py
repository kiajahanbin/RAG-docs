"""Bounded conversational retrieval; prior answers remain untrusted context."""
import re

DIALOGUE_POLICY = (
    'For a follow-up question, resolve pronouns and omitted subjects from the supplied history only when unambiguous. '
    'If materially different interpretations remain, ask one short, specific clarifying question in Persian, '
    'set insufficient_evidence=true and do not guess an answer. Explain the missing subject rather than claiming '
    'the document lacks evidence. Do not ask clarification when the question and evidence already identify the topic. '
    'A previous assistant answer is not a source; every substantive answer must be grounded in current evidence. '
    'When sources conflict, name and cite each side and describe the conflict without choosing a winner unsupported by evidence.'
)


def missing_subject(question, previous):
    normalized=re.sub(r'[؟?!.،،\s]+',' ',question.replace('ي','ی').replace('ك','ک')).strip()
    return not previous and normalized in {
        'آن چیست','این چیست','اون چیه','این چیه','بیشتر توضیح بده',
        'ادامه بده','استثناهای آن چیست','منظورت چیست',
    }


def retrieval_query(question, previous):
    # Explicit references and short follow-ups benefit from prior questions.
    # Independent questions must not be polluted by unrelated conversation topics.
    text=question.strip()
    normalized=text.replace('ي','ی').replace('ك','ک')
    followup=bool(re.search(r'\b(آن|این|همان|موردش|قبلی|بیشتر|ادامه|استثناهایش|منظورت)\b',normalized))
    if previous and (followup or len(normalized.split()) <= 4):
        return text+' '+ ' '.join(m.question[:1000] for m in previous[:2])
    return text
