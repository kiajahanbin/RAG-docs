from unittest.mock import patch
import base64
import time
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.contrib.sessions.middleware import SessionMiddleware
from django.test import TestCase, RequestFactory, override_settings
from django.utils import timezone
from app.accounts.security import begin_enrollment, consume_challenge, create_recovery_codes, issue_challenge, totp, verify_mfa
from app.core.models import Challenge, MFADevice, Membership, Organization, Role
from app.tenancy.services import change_member, create_role, transfer_ownership
from app.authorization.policy import PERMISSIONS
from django.core.exceptions import ValidationError


class SecurityTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('secure', password='valid-testing-pass-823!')

    def test_rfc_totp_known_vector(self):
        secret = base64.b32encode(b'12345678901234567890').decode()
        self.assertEqual(totp(secret, 1), '287082')

    def test_rotation_preserves_revocable_session_record(self):
        from app.accounts.security import complete_login, rotate_session
        from app.core.models import AccountSession
        request = RequestFactory().get('/')
        SessionMiddleware(lambda r: None).process_request(request)
        request.user = self.user
        complete_login(request, self.user)
        previous = request.session.session_key
        rotate_session(request)
        self.assertNotEqual(previous, request.session.session_key)
        self.assertFalse(AccountSession.objects.filter(session_key=previous).exists())
        self.assertTrue(AccountSession.objects.filter(user=self.user, session_key=request.session.session_key).exists())

    @override_settings(ADMIN_MFA_REQUIRED=True)
    def test_manager_requires_mfa_enrollment(self):
        org = Organization.objects.create(name='managed')
        role = Role.objects.create(organization=org, name='manager', capabilities=['members.manage'])
        Membership.objects.create(organization=org, user=self.user, role=role)
        self.client.force_login(self.user)
        response = self.client.get('/')
        self.assertRedirects(response, '/accounts/security/', fetch_redirect_response=False)

    def test_enrollment_replay_and_recovery_one_use(self):
        secret = begin_enrollment(self.user)
        self.assertNotIn(secret, MFADevice.objects.get(user=self.user).encrypted_secret)
        code = totp(secret, int(time.time()) // 30)
        self.assertTrue(verify_mfa(self.user, code, enrollment=True))
        self.assertFalse(verify_mfa(self.user, code))
        recovery = create_recovery_codes(self.user)[0]
        self.assertTrue(verify_mfa(self.user, recovery))
        self.assertFalse(verify_mfa(self.user, recovery))

    @patch("app.accounts.captcha.new_answer", return_value="AB3D7K")
    def test_challenge_action_session_expiry_and_replay(self, mocked):
        request = RequestFactory().get('/')
        SessionMiddleware(lambda r: None).process_request(request)
        identifier, question = issue_challenge(request, 'login')
        answer = 'AB3D7K'
        self.assertFalse(consume_challenge(request, identifier, answer, 'other'))
        stranger = RequestFactory().get('/')
        SessionMiddleware(lambda r: None).process_request(stranger)
        self.assertFalse(consume_challenge(stranger, identifier, answer, 'login'))
        self.assertTrue(consume_challenge(request, identifier, answer, 'login'))
        self.assertFalse(consume_challenge(request, identifier, answer, 'login'))
        identifier, _ = issue_challenge(request, 'login')
        Challenge.objects.filter(pk=identifier).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertFalse(consume_challenge(request, identifier, '0', 'login'))

    def test_last_owner_and_delegation(self):
        org = Organization.objects.create(name='test')
        owner_role = Role.objects.create(organization=org, name='owner', capabilities=sorted(PERMISSIONS))
        owner = Membership.objects.create(organization=org, user=self.user, role=owner_role, is_owner=True)
        limited = Role.objects.create(organization=org, name='limited', capabilities=['roles.manage'])
        peer = get_user_model().objects.create_user('peer')
        peer_member = Membership.objects.create(organization=org, user=peer, role=limited)
        with self.assertRaises(ValidationError):
            change_member(self.user, org.id, owner.id, owner_role.id, active=False)
        with self.assertRaises(ValidationError):
            create_role(peer, org.id, 'escalation', ['billing.manage'])
        transfer_ownership(self.user, org.id, peer_member.id)
        owner.refresh_from_db()
        peer_member.refresh_from_db()
        self.assertFalse(owner.is_owner)
        self.assertTrue(peer_member.is_owner)
