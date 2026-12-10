"""Live app-path paired evaluation, disposable fixtures, sanitized diagnostics."""
import os,sys,json,time,uuid,hashlib,argparse
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE','app.config.settings')
import django
django.setup()
from django.test import override_settings
from django.contrib.auth import get_user_model
from app.core.models import Organization,Role,Membership,Document,Version,Chunk,Conversation,Message,AIRequestAttempt
from app.authorization.policy import PERMISSIONS
from app.retrieval.text import normalize
from app.retrieval.evaluation import validate_corpus,answer_checks,latency_summary
from app.chat.services import ask
from app.providers.models import AIConnection

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--dataset',type=Path,default=Path('app/evaluation/fa-dialogue-hard-dev-20261129.json'))
parser.add_argument('--output',type=Path,default=Path('var/verification/dialogue-paired-20261129.json'))
parser.add_argument('--hybrid',action='store_true')
parser.add_argument('--repetitions',type=int,default=1,choices=range(1,6))
parser.add_argument('--current-only',action='store_true')
parser.add_argument('--structured-output',action='store_true',help='Opt in to the provider JSON schema for this evaluation.')
parser.add_argument('--chat-timeout',type=int,choices=range(5,61),help='Evaluate a bounded chat timeout without changing stored connections.')
args=parser.parse_args()
source=args.dataset
output=args.output
output.parent.mkdir(parents=True,exist_ok=True)
assert not output.exists(),'Preserve prior evidence; choose a fresh report filename.'
corpus=json.loads(source.read_text(encoding='utf-8'));digest=validate_corpus(corpus)
provider=AIConnection.objects.get(operation='chat',enabled=True,selected=True)
from django.conf import settings
report={'dataset_sha256':digest,'model':provider.remote_model,'connection_revision':str(provider.revision),
 'chat_timeout_seconds':args.chat_timeout or provider.timeout_seconds,
 'structured_output_override':args.structured_output,
 'structured_output_effective':args.structured_output or settings.CHAT_STRUCTURED_OUTPUT,
 'before':'Reconstructed pre-20261129 dialogue behavior: append prior two questions, no dialogue policy or local clarification.',
 'after':'Current application dialogue behavior.', 'retrieval':'Hybrid with indexed embeddings and reranking' if args.hybrid else 'Controlled lexical, semantic and rerank disabled equally in both arms.',
 'repetitions':args.repetitions,'order':'Current only' if args.current_only else 'Alternating before/after by case index',
 'limits':['Synthetic development corpus; no independent human review','Finite repeated runs; model randomness and cache affect results',
 'Real ask/validation/long-summary path; synthetic local environment, not production acceptance','OCR cases evaluate handling of supplied extraction, not image recognition'],
 'source_hashes':{name:hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in
 ['app/chat/services.py','app/chat/dialogue.py','app/chat/long_summary.py','app/chat/provenance.py','app/chat/claim_contract.py','app/chat/output_contract.py','app/providers/routing.py','app/providers/response_recovery.py','app/providers/chat_rerank.py','app/retrieval/evaluation.py','scripts/evaluate_dialogue_pair.py']},'results':[], 'provider_calls':[]}
def save():output.write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
name='dialogue-eval-'+uuid.uuid4().hex
user=get_user_model().objects.create_user(name)
org=Organization.objects.create(name=name,external_ai_classifications=[0])
role=Role.objects.create(organization=org,name='eval',capabilities=sorted(PERMISSIONS))
Membership.objects.create(user=user,organization=org,role=role)
ids={};docs={};versions={};groups={}
save()
try:
    for p in corpus['passages']:
        group=p.get('document',p['id'])
        if group not in groups:
            doc=Document.objects.create(organization=org,owner=user,title=group,processing='READY')
            text='\n'.join(x['text'] for x in corpus['passages'] if x.get('document',x['id'])==group)
            version=Version.objects.create(document=doc,original_name='synthetic-eval.txt',storage_key=name+'/'+str(doc.pk),
                sha256=hashlib.sha256(text.encode()).hexdigest(),size=len(text.encode()),media_type='text/plain',scan_status='CLEAN',
                extraction_stats={'numeric_accuracy_unverified':True} if p.get('numeric_accuracy_unverified') else {})
            doc.current_version=version;doc.save();groups[group]=(doc,version)
        doc,version=groups[group]
        chunk=Chunk.objects.create(version=version,ordinal=version.chunks.count(),locator='evaluation:'+p['id'],
            text=p['text'],normalized=normalize(p['text']),source_kind=p.get('source_kind','original'))
        ids[str(chunk.pk)]=p['id'];docs[p['id']]=str(doc.pk);versions[p['id']]=version
    from app.providers.routing import raw_call
    active={'case':'indexing','repetition':0}
    def observed_call(row,payload):
        if args.chat_timeout and row.operation=='chat':
            import copy
            row=copy.copy(row);row.timeout_seconds=args.chat_timeout
        start=time.monotonic();entry={'case':active['case'],'repetition':active['repetition'],'operation':row.operation,'model':row.remote_model}
        try:
            result=raw_call(row,payload)
            entry['success']=True
            entry['usage']=result.usage.model_dump() if getattr(result,'usage',None) else None
            if row.operation=='chat':
                # Structural diagnostics only: never copy provider prose or credentials.
                try:
                    import re
                    content=result.choices[0].message.content
                    reason=getattr(result.choices[0],'finish_reason',None)
                    entry['finish_reason']=reason if reason in (None,'stop','length','error','content_filter','tool_calls','function_call') else 'other'
                    entry['empty_content']=content is None or isinstance(content,str) and not content.strip()
                    entry['refusal_present']=bool(getattr(result.choices[0].message,'refusal',None))
                    fenced=re.fullmatch(r'\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\s*',content,re.DOTALL)
                    body=json.loads(fenced.group(1) if fenced else content)
                    claims=body.get('claims')
                    entry['claim_shape']={'present':'claims' in body,'is_null':claims is None,
                        'insufficient_evidence':body.get('insufficient_evidence'),
                        'citation_count':len(body.get('citations',[])) if isinstance(body.get('citations'),list) else None,
                        'is_list':isinstance(claims,list),'count':len(claims) if isinstance(claims,list) else None,
                        'invalid_fields':[[key for key in ('statement','scope','exceptions','basis','evidence_id','quote')
                            if not isinstance(claim,dict) or not isinstance(claim.get(key),str) or not claim[key].strip()]
                            for claim in claims] if isinstance(claims,list) else None}
                except (ValueError,TypeError,AttributeError,IndexError):
                    entry['claim_shape']={'unreadable':True}
            if row.operation=='rerank' and row.rerank_mode=='chat':
                from app.providers.chat_rerank import parse_ranking
                try:parse_ranking(result,len(payload['documents']));entry['valid_ranking']=True
                except ValueError:entry['valid_ranking']=False
            return result
        except Exception as exc:
            entry.update(success=False,error_type=type(exc).__name__,http_status=getattr(exc,'status_code',None))
            raise
        finally:
            entry['seconds']=round(time.monotonic()-start,3);report['provider_calls'].append(entry);save()
    from django.conf import settings
    with override_settings(SEMANTIC_SEARCH_ENABLED=args.hybrid,RERANK_ENABLED=args.hybrid,CHAT_QUEUE_ENABLED=False,
            CHAT_STRUCTURED_OUTPUT=args.structured_output or settings.CHAT_STRUCTURED_OUTPUT), patch('app.providers.routing.raw_call',side_effect=observed_call):
        if args.hybrid:
            from app.retrieval.semantic import index_version
            report['indexed_chunks']=sum(index_version(user,org.pk,v.pk) for d,v in groups.values());save()
        runs=[(repeat,c) for repeat in range(1,args.repetitions+1) for c in corpus['cases']]
        for index,(repeat,case) in enumerate(runs):
            active.update(case=case['id'],repetition=repeat)
            for arm in (['after'] if args.current_only else ['before','after'] if index%2==0 else ['after','before']):
                # Respect the application's circuit breaker between distinct test
                # cases. Never retry a timed-out generation automatically.
                from app.providers.models import AIConnectionState
                from django.utils import timezone
                for _ in range(24):
                    deadlines=list(AIConnectionState.objects.filter(connection__enabled=True,
                        connection__selected=True,cooldown_until__gt=timezone.now()).values_list('cooldown_until',flat=True))
                    if not deadlines:break
                    remaining=max((deadline-timezone.now()).total_seconds() for deadline in deadlines)
                    if remaining<=0:break
                    print(json.dumps({'waiting_for_provider_cooldown':round(remaining)}),flush=True)
                    time.sleep(min(5,remaining))
                conversation=None
                if case.get('history'):
                    history=case['history'];conversation=Conversation.objects.create(organization=org,owner=user,title='synthetic history')
                    message=Message.objects.create(conversation=conversation,question=history['question'],answer=history['answer'],status='DONE')
                    message.dependencies.set([versions[k] for k in history['sources']])
                previous_attempts=set(AIRequestAttempt.objects.filter(message__conversation__organization=org).values_list('pk',flat=True))
                started=time.monotonic();row={'case':case['id'],'arm':arm,'repetition':repeat,'category':case.get('category',case['id'])}
                try:
                    with ExitStack() as stack:
                        if arm=='before':
                            stack.enter_context(patch('app.chat.dialogue.retrieval_query',lambda q,prev:q+' '+(' '.join(m.question for m in prev[:2]) if prev else '')))
                            stack.enter_context(patch('app.chat.dialogue.missing_subject',return_value=False))
                            stack.enter_context(patch('app.chat.dialogue.DIALOGUE_POLICY',''))
                        result=ask(user,org.pk,case['question'],list(dict.fromkeys(docs[k] for k in case['scope'])),
                            conversation_id=str(conversation.pk) if conversation else None,
                            summary=case.get('summary',False),comparison=case.get('comparison',False))
                    row.update(answer=result['answer'],cited_passages=[ids[c] for c in result['citations']],
                        provider_answer_delivered=bool(result.get('message_id')),mode=result.get('mode'),
                        insufficient_evidence=result.get('insufficient_evidence',not result['citations']))
                    row['checks']=answer_checks(result['answer'],result['citations'],ids,case,row['insufficient_evidence'])
                except Exception as exc:
                    row.update(error_type=type(exc).__name__)
                row['seconds']=round(time.monotonic()-started,3)
                row['attempts']=list(AIRequestAttempt.objects.filter(message__conversation__organization=org).exclude(pk__in=previous_attempts).values('status','error_code','usage','diagnostics'))
                report['results'].append(row);save()
                print(json.dumps({'case':case['id'],'arm':arm,'pass':row.get('checks',{}).get('automatic_checks_passed',False),'error':row.get('error_type')}),flush=True)
    report['summary']={arm:{'cases':len(rows),'passes':sum(r.get('checks',{}).get('automatic_checks_passed',False) for r in rows),
        'errors':sum('error_type' in r for r in rows),'provider_delivered':sum(r.get('provider_answer_delivered',False) for r in rows),
        'latency':latency_summary([r['seconds'] for r in rows])} for arm in ['before','after'] if (rows:=[r for r in report['results'] if r['arm']==arm])}
    if not args.current_only:
        report['pairs']=[{'case':c['id'],'repetition':repeat,**{arm:next(r for r in report['results'] if r['case']==c['id'] and r['arm']==arm and r['repetition']==repeat).get('checks',{}).get('automatic_checks_passed',False) for arm in ['before','after']}} for repeat in range(1,args.repetitions+1) for c in corpus['cases']]
    save();print(json.dumps(report['summary']),flush=True)
finally:
    Conversation.objects.filter(organization=org).delete();Document.objects.filter(organization=org).delete()
    Membership.objects.filter(organization=org).delete();Role.objects.filter(organization=org).delete();org.delete();user.delete()
    report['fixture_cleaned']=True;save()
