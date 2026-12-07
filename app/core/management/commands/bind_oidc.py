from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from app.core.models import ExternalIdentity


class Command(BaseCommand):
    help = 'Bind a verified IdP subject to an existing local account; no claim-based role escalation.'

    def add_arguments(self, parser):
        parser.add_argument('--username', required=True)
        parser.add_argument('--subject', required=True)

    def handle(self, *args, **options):
        if not settings.OIDC_ENABLED:
            raise CommandError('Configure OIDC first.')
        user = get_user_model().objects.get(username=options['username'], is_active=True)
        identity, created = ExternalIdentity.objects.get_or_create(issuer=settings.OIDC_ISSUER_URL,
            subject=options['subject'], defaults={'user': user})
        if identity.user_id != user.pk:
            raise CommandError('Subject is already bound to another account.')
        self.stdout.write('Identity binding present.')
