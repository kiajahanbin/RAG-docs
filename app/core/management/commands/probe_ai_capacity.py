"""Small opt-in provider probe; synthetic text only, no automatic retries."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

class Command(BaseCommand):
    help='Paid synthetic chat probe: four calls total, concurrency at most two. Not a production capacity certification.'
    def add_arguments(self, parser):
        parser.add_argument('--execute', action='store_true')
        parser.add_argument('--output', required=True)
    def handle(self, *args, **options):
        if not options['execute']:
            raise CommandError('Explicit --execute required; this probe incurs provider cost.')
        if settings.CHAT_MODEL not in settings.MODEL_ALLOWLIST:
            raise CommandError('Configured model is not allowed.')
        from openai import OpenAI, APIError
        def call(index):
            start=time.monotonic()
            row={'index':index}
            try:
                with OpenAI(base_url=settings.AVALAI_BASE_URL,api_key=settings.AVALAI_API_KEY,
                            timeout=30,max_retries=0) as client:
                    result=client.chat.completions.create(model=settings.CHAT_MODEL,max_tokens=32,
                        messages=[{'role':'user','content':'Synthetic connectivity check. Reply only with OK.'}])
                row.update(ok=bool(result.choices and result.choices[0].message.content.strip()=='OK'),
                    usage=result.usage.model_dump() if result.usage else None)
            except APIError as exc:
                row.update(ok=False,error_type=type(exc).__name__,http_status=getattr(exc,'status_code',None))
            row['seconds']=round(time.monotonic()-start,3)
            return row
        started=time.monotonic()
        rows=[call(1)]
        # Stop after an initial failure: do not amplify quota or configuration errors.
        if rows[0]['ok']:
            with ThreadPoolExecutor(max_workers=2) as pool:
                rows.extend(pool.map(call,[2,3]))
            if all(row['ok'] for row in rows):
                rows.append(call(4))
        report={'model':settings.CHAT_MODEL,'synthetic_only':True,'max_concurrency':2,
            'requests':rows,'successes':sum(row['ok'] for row in rows),
            'elapsed_seconds':round(time.monotonic()-started,3),
            'production_capacity_verified':False,'automatic_retries':0,
            'scope':'Direct chat provider sample only; excludes retrieval, organization budgets and application queue load.'}
        path=Path(options['output']);path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(report,indent=2),encoding='utf-8')
        self.stdout.write(json.dumps({'requests':len(rows),'successes':report['successes']}))
