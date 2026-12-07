import json
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from app.core.models import ProviderCapability


class Command(BaseCommand):
    help = 'Explicit synthetic AvalAI chat probe; incurs one provider request.'

    def handle(self, *args, **options):
        if not settings.AI_FEATURES_ENABLED:
            raise CommandError('AI is disabled. Set valid provider configuration first.')
        from openai import OpenAI
        client = OpenAI(api_key=settings.AVALAI_API_KEY, base_url=settings.AVALAI_BASE_URL,
                        timeout=30, max_retries=0)
        try:
            response = client.chat.completions.create(model=settings.CHAT_MODEL, max_tokens=100,
                messages=[{'role': 'user', 'content': 'Return only this JSON: {"answer":"سلام","citations":["synthetic-1"]}'}])
            payload = json.loads(response.choices[0].message.content)
            if payload != {'answer': 'سلام', 'citations': ['synthetic-1']}:
                raise ValueError('Probe contract mismatch')
        except Exception:
            raise CommandError('Provider probe failed. No capability was enabled; check configuration and provider status.') from None
        ProviderCapability.objects.update_or_create(model=settings.CHAT_MODEL, role='chat',
            defaults={'details': {'synthetic_probe': True, 'quality_evaluated': False, 'parameter': 'max_tokens'}})
        self.stdout.write(self.style.SUCCESS('Synthetic chat connectivity verified. Persian grounding quality is NOT verified.'))
