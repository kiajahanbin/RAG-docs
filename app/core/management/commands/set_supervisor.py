from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from app.core.models import PlatformSupervisor, PlatformAuditEvent, MFADevice


class Command(BaseCommand):
    help = 'Grant/revoke platform supervision for an existing account; never changes its password.'
    def add_arguments(self, parser):
        parser.add_argument('username')
        parser.add_argument('--revoke', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        # Serialize provisioning against user changes.
        roles = list(PlatformSupervisor.objects.select_for_update().filter(active=True, user__is_active=True).order_by('pk'))
        users = get_user_model().objects.select_for_update()
        user = users.filter(username=options['username'], is_active=True).first()
        if not user:
            raise CommandError('An existing active account is required.')
        if options['revoke']:
            if any(r.user_id == user.pk for r in roles) and len(roles) <= 1:
                raise CommandError('Cannot revoke the last active supervisor.')
            PlatformSupervisor.objects.filter(user=user).update(active=False)
        else:
            if not MFADevice.objects.filter(user=user, confirmed=True).exists():
                raise CommandError('Enroll MFA on this account first.')
            PlatformSupervisor.objects.update_or_create(user=user, defaults={'active': True})
        PlatformAuditEvent.objects.create(action='supervisor.revoke' if options['revoke'] else 'supervisor.grant',
            target=str(user.pk), reason='Explicit local management command')
        self.stdout.write('Supervisor role updated. Existing password and MFA are unchanged.')
