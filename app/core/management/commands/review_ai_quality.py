import json
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from app.retrieval.human_review import build_review
from app.retrieval.quality_gate import quality_gate


class Command(BaseCommand):
    help='Recompute answer-quality checks and prepare a hash-bound human review packet; no AI calls.'

    def add_arguments(self, parser):
        parser.add_argument('--dataset', required=True)
        parser.add_argument('--report', required=True)
        parser.add_argument('--output', required=True)
        parser.add_argument('--review')
        parser.add_argument('--require-accepted', action='store_true')

    def handle(self, *args, **options):
        try:
            corpus=json.loads(Path(options['dataset']).read_text(encoding='utf-8'))
            report=json.loads(Path(options['report']).read_text(encoding='utf-8'))
            review=json.loads(Path(options['review']).read_text(encoding='utf-8')) if options['review'] else None
            result=quality_gate(corpus,report,review)
            target=Path(options['output'])
            if target.resolve() in {Path(options[key]).resolve() for key in ('dataset','report','review') if options.get(key)}:
                raise ValueError('Output must not overwrite an input file.')
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            packet=target.with_name(target.stem+'-review.json')
            if not options['review'] and not packet.exists():
                packet.write_text(json.dumps(build_review(corpus,report),ensure_ascii=False,indent=2),encoding='utf-8')
            readable=target.with_name(target.stem+'-review.md')
            if not readable.exists():
                lines=['# برگهٔ بررسی کیفیت پاسخ','',
                    'این برگه تصمیم انسانی ثبت نمی‌کند. هر ادعا را با شواهد تطبیق دهید؛ پاسخ نادرست، ناقص یا امتناع نابجا را مشخص کنید.',
                    '',f"هش مجموعه: `{result['corpus_sha256']}`",'']
                for row in build_review(corpus,report)['cases']:
                    lines.extend([f"## {row['case']}",''])
                    for label,text in [('پرسش',row['question']),('پاسخ',row.get('answer') or row.get('error') or 'بدون پاسخ')]:
                        lines.extend([label+':',''])
                        lines.extend('    '+line for line in text.splitlines())
                        lines.append('')
                    lines.extend(['شواهد:',''])
                    for key,text in row['evidence'].items():
                        lines.extend([f'منبع `{key}`:',''])
                        lines.extend('    '+line for line in text.splitlines())
                        lines.append('')
                    lines.extend(['تصمیم داور: بررسی‌نشده',''])
                readable.write_text('\n'.join(lines),encoding='utf-8')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise CommandError(str(exc)) from None
        self.stdout.write(json.dumps(result,ensure_ascii=True))
        if options['require_accepted'] and not result['sample_accepted']:
            raise CommandError('Quality acceptance is incomplete; inspect failures and pending human reviews.')
