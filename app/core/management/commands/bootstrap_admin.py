import getpass
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from app.authorization.policy import PERMISSIONS
from app.core.models import Membership, Organization, Role


class Command(BaseCommand):
    help = 'Interactively create the first organization owner without a fixed password.'

    def handle(self, *args, **options):
        if get_user_model().objects.exists():
            raise CommandError('Bootstrap is only available on an empty user database.')
        username = input('Username: ').strip()
        email = input('Email: ').strip()
        name = input('Organization: ').strip()
        if not username or not name:
            raise CommandError('Username and organization are required.')
        password = getpass.getpass('Password (at least 12 characters): ')
        if password != getpass.getpass('Repeat password: '):
            raise CommandError('Passwords do not match.')
        user = get_user_model()(username=username, email=email)
        user.full_clean(exclude=['password'])
        validate_password(password, user)
        with transaction.atomic():
            user.set_password(password)
            user.save()
            org = Organization.objects.create(name=name)
            role = Role.objects.create(organization=org, name='مالک', capabilities=sorted(PERMISSIONS))
            Membership.objects.create(organization=org, role=role, user=user, is_owner=True, clearance=2)
            from app.tenancy.role_profiles import ensure_roles
            ensure_roles(org)
        self.stdout.write(self.style.SUCCESS('Owner and organization created. External AI remains denied.'))
