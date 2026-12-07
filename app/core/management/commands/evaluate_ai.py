import hashlib,json,uuid,time
from pathlib import Path
from django.conf import settings
from django.utils import timezone
from django.core.management.base import BaseCommand
from django.core.management.base import CommandError
from django.contrib.auth import get_user_model
from app.authorization.policy import PERMISSIONS
from app.core.models import Organization,Role,Membership,Document,Version,Chunk,Message,Conversation,AIRequestAttempt
from app.retrieval.text import normalize
from app.retrieval.services import search
from app.retrieval.evaluation import retrieval_metrics,answer_checks,validate_corpus,latency_summary,response_metrics
from app.tenancy.context import database_context


class Command(BaseCommand):
    help='Evaluate an explicit fixture corpus and optional live AI responses in a disposable organization.'
    def add_arguments(self,parser):
        parser.add_argument('--dataset',default=str(settings.BASE_DIR/'app/evaluation/fa-smoke.json'))
        parser.add_argument('--output',default=str(settings.BASE_DIR/'var/verification/ai-quality.json'))
        parser.add_argument('--answers',action='store_true')
        parser.add_argument('--embeddings',action='store_true')
        parser.add_argument('--interval',type=float,default=3.0)
    def handle(self,*args,**options):
        output=Path(options['output'])
        if output.exists():
            raise CommandError('Report already exists; choose a new output to preserve prior evidence.')
        corpus=json.loads(Path(options['dataset']).read_text(encoding='utf-8'))
        corpus_hash=validate_corpus(corpus)
        name='quality-eval-'+uuid.uuid4().hex
        user=get_user_model().objects.create_user(name)
        org=Organization.objects.create(name=name,external_ai_classifications=[0])
        role=Role.objects.create(organization=org,name='eval',capabilities=sorted(PERMISSIONS))
        Membership.objects.create(user=user,organization=org,role=role)
        ids={};document_ids={};documents=[];grouped={};results=[];started=time.monotonic()
        try:
            for passage in corpus['passages']:
                group=passage.get('document',passage['id'])
                if group not in grouped:
                    doc=Document.objects.create(organization=org,owner=user,title=group,processing='READY')
                    content='\n'.join(p['text'] for p in corpus['passages'] if p.get('document',p['id'])==group).encode('utf-8')
                    version=Version.objects.create(document=doc,original_name='evaluation-extract.txt',storage_key=name+'/'+str(len(grouped)),sha256=hashlib.sha256(content).hexdigest(),size=len(content),media_type='text/plain',scan_status='CLEAN')
                    doc.current_version=version;doc.save()
                    grouped[group]=(doc,version,0)
                    documents.append(doc)
                doc,version,ordinal=grouped[group]
                chunk=Chunk.objects.create(version=version,ordinal=ordinal,locator='evaluation:'+str(ordinal),text=passage['text'],normalized=normalize(passage['text']))
                grouped[group]=(doc,version,ordinal+1)
                ids[str(chunk.pk)]=passage['id']
                document_ids[passage['id']]=str(doc.pk)
            if options['embeddings']:
                from app.retrieval.semantic import index_version
                for doc in documents:
                    index_version(user,org.pk,doc.current_version_id)
            for case in corpus['cases']:
                selected=list(dict.fromkeys(document_ids[key] for key in case['scope'])) if 'scope' in case else None
                case_started=time.monotonic()
                from app.retrieval.transactions import retrieval_transaction
                hits=retrieval_transaction(user,org.pk,lambda: search(user,org.pk,case['question'],selected))
                ranked=[ids[str(c.pk)] for c in hits]
                result={'case':case['id'],'category':case.get('category','unspecified'),'ranked':ranked,
                        'mode':next((m for m in ('comparison','summary','overview') if case.get(m)), 'question'),
                        'review_requirements':case.get('review_requirements',[]),
                        'retrieval_seconds':round(time.monotonic()-case_started,4),**retrieval_metrics(ranked[:8],case['relevant'])}
                if options['answers']:
                    from app.chat.services import ask,ChatError
                    answer_started=time.monotonic()
                    answer_started_at=timezone.now()
                    try:
                        answer=ask(user,org.pk,case['question'],selected,comparison=case.get('comparison',False),summary=case.get('summary',False),overview=case.get('overview',False))
                        result['provider_answer_delivered']=bool(answer.get('message_id'))
                        result['insufficient_evidence']=answer.get('insufficient_evidence',not answer['citations'])
                        result['answer_checks']=answer_checks(answer['answer'],answer['citations'],ids,case,result['insufficient_evidence'])
                        from app.chat.evidence_checks import evidence_review
                        cited_ids={ids[c] for c in answer['citations'] if c in ids}
                        result['numeric_evidence_review']=evidence_review(answer['answer'],
                            [p['text'] for p in corpus['passages'] if p['id'] in cited_ids])
                        result['answer']=answer['answer']
                        result['cited_passages']=[ids[key] for key in answer['citations'] if key in ids]
                        result['coverage']=answer.get('coverage',[])
                    except ChatError as exc:
                        result['error']=str(exc)
                        with database_context(org.pk,user.pk,'document.query'):
                            attempt=AIRequestAttempt.objects.filter(message__conversation__organization=org,message__created_at__gte=answer_started_at).order_by('-message__created_at').first()
                            result['provider_error_code']=attempt.error_code if attempt else ''
                            result['attempt_diagnostics']=attempt.diagnostics if attempt else {}
                    result['answer_seconds']=round(time.monotonic()-answer_started,4)
                    with database_context(org.pk,user.pk,'document.query'):
                        result['attempts']=list(AIRequestAttempt.objects.filter(
                            message__conversation__organization=org,message__created_at__gte=answer_started_at
                        ).order_by('created_at').values('status','error_code','diagnostics','usage'))
                    time.sleep(max(0,options['interval']))
                results.append(result)
                self.stdout.write(json.dumps({'case':case['id'],
                    'status':'error' if 'error' in result else 'evaluated',
                    'automatic_pass':result.get('answer_checks',{}).get('automatic_checks_passed')},ensure_ascii=True))
            recalls=[row['recall'] for row in results if row['recall'] is not None]
            report={'corpus':corpus['version'],'corpus_sha256':corpus_hash,'retrieval_mode':'hybrid' if settings.SEMANTIC_SEARCH_ENABLED else 'lexical',
                'source_kind':corpus.get('source_kind','synthetic'),'sources':corpus.get('sources',[]),
                'structured_output':settings.CHAT_STRUCTURED_OUTPUT,'citation_protocol':'short_aliases_v1',
                'rerank_enabled':settings.RERANK_ENABLED,'rerank_model':settings.RERANK_MODEL if settings.RERANK_ENABLED else None,
                'reference_retrieval_enabled':settings.REFERENCE_RETRIEVAL_ENABLED,'live_answers':options['answers'],'embedding_indexed':options['embeddings'],'model':settings.CHAT_MODEL if options['answers'] else None,
                'recall_at_8':sum(recalls)/len(recalls) if recalls else None,'mrr':sum(row['reciprocal_rank'] for row in results if row['reciprocal_rank'] is not None)/len(recalls) if recalls else None,
                'elapsed_seconds':round(time.monotonic()-started,2),'cases':results,
                'answer_successes':sum('answer_checks' in row for row in results),
                'provider_answers_delivered':sum(row.get('provider_answer_delivered',False) for row in results),
                'local_responses':sum('answer_checks' in row and not row.get('provider_answer_delivered',False) for row in results),
                'answer_errors':sum('error' in row for row in results),
                'automatic_answer_passes':sum(row.get('answer_checks',{}).get('automatic_checks_passed',False) for row in results),
                'retrieval_latency':latency_summary([row['retrieval_seconds'] for row in results]),
                'answer_latency':latency_summary([row['answer_seconds'] for row in results if 'answer_seconds' in row]),
                'response_cohorts':response_metrics(results),
                'production_quality_verified':False,
                'limits':'Development fixture corpus. Keyword/citation checks are not entailment, independent review or a production quality guarantee.'}
            report['by_mode']={mode:{'cases':len(rows),
                'automatic_passes':sum(r.get('answer_checks',{}).get('automatic_checks_passed',False) for r in rows),
                'errors':sum('error' in r for r in rows)}
                for mode in ('question','summary','comparison','overview')
                if (rows:=[r for r in results if r['mode']==mode])}
            output.parent.mkdir(parents=True,exist_ok=True)
            output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            self.stdout.write(json.dumps({k:v for k,v in report.items() if k!='cases'},ensure_ascii=True))
        finally:
            Conversation.objects.filter(organization=org).delete()
            Document.objects.filter(organization=org).delete()
            Membership.objects.filter(organization=org).delete()
            Role.objects.filter(organization=org).delete()
            org.delete();user.delete()
