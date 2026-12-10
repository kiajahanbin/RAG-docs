"""Validate model output without retaining untrusted response text in diagnostics."""
import json
import re

PROVIDER_REFUSAL_MESSAGE = 'ارائه‌دهنده تولید این پاسخ را متوقف کرد؛ پاسخ ساخته نشد و تلاش خودکار مجدد انجام نشد.'


class InvalidAnswer(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def validate_answer(result, valid_ids, citation_documents=None, citation_aliases=None):
    choices = getattr(result, 'choices', None)
    if not choices:
        raise InvalidAnswer('OUTPUT_NO_CHOICE')
    choice = choices[0]
    if getattr(choice, 'finish_reason', None) == 'content_filter' or getattr(getattr(choice, 'message', None), 'refusal', None):
        raise InvalidAnswer('OUTPUT_REFUSED')
    if getattr(choice, 'finish_reason', None) == 'length':
        raise InvalidAnswer('OUTPUT_TRUNCATED')
    if getattr(choice, 'finish_reason', None) not in (None, 'stop'):
        raise InvalidAnswer('OUTPUT_INCOMPLETE')
    content = getattr(getattr(choice, 'message', None), 'content', None)
    if not isinstance(content, str):
        raise InvalidAnswer('OUTPUT_NO_TEXT')
    # Accept only a single complete JSON code block, never extract a JSON
    # substring from surrounding prose or silently repair malformed content.
    fenced = re.fullmatch(r'\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*', content, re.DOTALL)
    if fenced:
        content = fenced.group(1)
    try:
        def unique_object(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('duplicate field')
                result[key] = value
            return result
        payload = json.loads(content, object_pairs_hook=unique_object)
    except (ValueError, TypeError):
        raise InvalidAnswer('OUTPUT_NOT_JSON') from None
    if not isinstance(payload, dict):
        raise InvalidAnswer('OUTPUT_SCHEMA')
    answer, citations = payload.get('answer'), payload.get('citations')
    if not isinstance(answer, str) or not answer.strip() or len(answer) > 20000:
        raise InvalidAnswer('OUTPUT_ANSWER')
    if not isinstance(citations, list):
        raise InvalidAnswer('OUTPUT_CITATIONS_SCHEMA')
    if citation_aliases:
        citations=[citation_aliases.get(item,item) if isinstance(item,str) else item for item in citations]
        payload['citations']=citations
    if 'insufficient_evidence' in payload and type(payload['insufficient_evidence']) is not bool:
        raise InvalidAnswer('OUTPUT_ABSTENTION_SCHEMA')
    if not all(isinstance(item, str) and item in valid_ids for item in citations):
        raise InvalidAnswer('OUTPUT_UNKNOWN_CITATION')
    if not citations and payload.get('insufficient_evidence') is not True:
        raise InvalidAnswer('OUTPUT_MISSING_CITATION')
    if citations and citation_documents is not None and payload.get('insufficient_evidence') is not True:
        if {citation_documents.get(key) for key in citations} != set(citation_documents.values()):
            raise InvalidAnswer('COMPARISON_MISSING_DOCUMENT')
    return payload
