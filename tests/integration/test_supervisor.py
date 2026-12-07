import time
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.exceptions import ValidationError
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from app.core.models import PlatformSupervisor, PlatformAuditEvent, Organization, MFADevice, Document, Invoice, LedgerEntry
from app.accounts.security import begin_enrollment
from app.billing.services import create_invoice
from tests.integration.test_vertical_slice import VerticalSliceFixtures


class SupervisorTests(VerticalSliceFixtures, TestCase):
    def authorize(self):
        PlatformSupervisor.objects.create(user=self.owner)
        self.client.force_login(self.owner)
        session = self.client.session
        session['mfa_at'] = time.time()
        session.save()

    def test_owner_and_staff_cannot_enter_without_supervisor_role(self):
        self.owner.is_staff = self.owner.is_superuser = True
        self.owner.save()
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse('supervisor')).status_code, 404)

    def test_supervisor_requires_recent_mfa(self):
        PlatformSupervisor.objects.create(user=self.owner)
        self.client.force_login(self.owner)
        self.assertRedirects(self.client.get(reverse('supervisor')), reverse('security'), fetch_redirect_response=False)

    def test_panel_shows_operations_not_customer_content(self):
        doc = self.create_document()
        self.authorize()
        response = self.client.get(reverse('supervisor'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.org.name)
        self.assertNotContains(response, doc.title)
        PlatformSupervisor.objects.create(user=self.reader)
        from app.authorization.services import can
        self.assertFalse(can(self.reader, doc, 'document.read'))

    def test_suspend_resume_and_audit(self):
        self.authorize()
        url = reverse('supervisor')
        self.client.post(url, {'kind': 'organization', 'target': str(self.org.id), 'enabled': '0', 'reason': 'maintenance'})
        self.org.refresh_from_db()
        self.assertFalse(self.org.active)
        self.client.post(url, {'kind': 'organization', 'target': str(self.org.id), 'enabled': '1', 'reason': 'completed'})
        self.org.refresh_from_db()
        self.assertTrue(self.org.active)
        self.assertEqual(PlatformAuditEvent.objects.count(), 2)

    def test_cannot_suspend_self_or_supervisor_and_reason_required(self):
        self.authorize()
        for payload in [
            {'kind': 'user', 'target': self.owner.pk, 'enabled': '0', 'reason': 'test'},
            {'kind': 'user', 'target': self.reader.pk, 'enabled': '0', 'reason': ''}]:
            self.client.post(reverse('supervisor'), payload)
        self.owner.refresh_from_db(); self.reader.refresh_from_db()
        self.assertTrue(self.owner.is_active)
        self.assertTrue(self.reader.is_active)
        self.assertFalse(PlatformAuditEvent.objects.exists())

    def test_revocation_blocks_existing_session_and_last_role_is_protected(self):
        self.authorize()
        with self.assertRaises(CommandError):
            call_command('set_supervisor', self.owner.username, revoke=True)
        PlatformSupervisor.objects.filter(user=self.owner).update(active=False)
        self.assertEqual(self.client.get(reverse('supervisor')).status_code, 404)

    def test_supervisor_posts_require_csrf(self):
        self.authorize()
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(reverse('supervisor'), {'kind': 'organization'}).status_code, 403)

    @override_settings(BILLING_ENABLED=False)
    def test_disabled_billing_is_hidden_and_cannot_write(self):
        self.client.force_login(self.owner)
        url = reverse('billing', args=[self.org.id])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.client.post(url, {'action': 'create', 'amount': '10'}).status_code, 404)
        self.assertNotContains(self.client.get(reverse('library', args=[self.org.id])), url)
        with self.assertRaises(ValidationError):
            create_invoice(self.owner, self.org.id, 10, 'IRR', 'test')
        self.assertFalse(Invoice.objects.exists())
        self.assertFalse(LedgerEntry.objects.exists())

    def test_user_suspension_revokes_tracked_sessions(self):
        from django.contrib.sessions.backends.db import SessionStore
        from django.contrib.sessions.models import Session
        from app.core.models import AccountSession
        self.authorize()
        session = SessionStore()
        session['test'] = True
        session.save()
        record = AccountSession.objects.create(user=self.reader, session_key=session.session_key)
        self.client.post(reverse('supervisor'), {'kind': 'user', 'target': self.reader.pk,
            'enabled': '0', 'reason': 'suspend access'})
        self.reader.refresh_from_db(); record.refresh_from_db()
        self.assertFalse(self.reader.is_active)
        self.assertIsNotNone(record.revoked_at)
        self.assertFalse(Session.objects.filter(session_key=session.session_key).exists())
