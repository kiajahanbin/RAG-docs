"""Optional provider schema; local authorization/validation remains mandatory."""
from django.conf import settings


def constrain_output(request, evidence_ids, require_claims=False):
    if not settings.CHAT_STRUCTURED_OUTPUT:
        return request
    request=dict(request)
    request['response_format']={'type':'json_schema','json_schema':{
        'name':'grounded_answer','strict':True,'schema':{
            'type':'object','additionalProperties':False,
            'required':['answer','citations','insufficient_evidence'],
            'properties':{
                'answer':{'type':'string'},
                'citations':{'type':'array','items':{'type':'string','enum':sorted(set(evidence_ids))}},
                'insufficient_evidence':{'type':'boolean'}
            }}}}
    if not evidence_ids:
        request['response_format']['json_schema']['schema']['properties']['citations']={
            'type':'array','items':{'type':'string'},'maxItems':0}
    if require_claims:
        from .claim_contract import claim_schema
        schema=request['response_format']['json_schema']['schema']
        schema['required'].append('claims')
        schema['properties']['claims']=claim_schema(evidence_ids)
    return request
