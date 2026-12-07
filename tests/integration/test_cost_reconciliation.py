from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import Http404
from django.test import TestCase
from django.db import connection
from app.billing.reconciliation import reconcile
from app.billing.services import reserve, settle
from app.core.models import Budget, Organization, PlatformSupervisor, PlatformAuditEvent, LedgerEntry


class ReconciliationTests(TestCase):
    def test_quote_conversion_never_settles_a_reservation(self):
        import time
        from unittest.mock import patch
        from app.accounts.security import begin_enrollment
        from app.core.models import MFADevice
        begin_enrollment(self.actor)
        MFADevice.objects.filter(user=self.actor).update(confirmed=True)
        self.client.force_login(self.actor)
        session=self.client.session; session['mfa_at']=time.time(); session.save()
        quote={'usdt_toman':'100000','usdt_usd':'0.999','fetched_epoch':time.time(),'fetched_at':'2026-11-23T00:00:00Z'}
        with patch('app.billing.reconciliation_views.current_quote', return_value=quote):
            response=self.client.post('/supervisor/ai-costs/', {'action':'convert','amount':'2','currency':'USDT'})
        self.assertContains(response, '200000.00')
        self.assertContains(response, '1.99800000')
        self.assertFalse(LedgerEntry.objects.exists())
        # An invalid conversion action must not fall through into settlement.
        self.client.post(f'/supervisor/ai-costs/{self.item.pk}/', {'action':'convert', 'amount':90,
            'currency':'IRR','reference':'report-1','reason':'Verified report','confirmed':'on'})
        self.item.refresh_from_db()
        self.assertEqual(self.item.status, 'UNKNOWN')
        self.assertFalse(LedgerEntry.objects.exists())

    def setUp(self):
        self.actor = get_user_model().objects.create_user(username='cost-supervisor')
        PlatformSupervisor.objects.create(user=self.actor, active=True)
        self.org = Organization.objects.create(name='reconciliation')
        self.budget = Budget.objects.create(organization=self.org, limit_minor=100, currency='IRR')
        self.item = reserve(self.org.pk, 'provider-call', 80)
        settle(self.item.pk, unknown=True)

    def apply(self, amount=120, currency='IRR', reference='provider-report-1'):
        return reconcile(self.actor, self.item.pk, amount, currency, reference, 'Confirmed provider statement')

    def test_overage_is_recorded_once_and_blocks_new_spend(self):
        self.apply()
        self.apply()
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.spent_minor, self.budget.reserved_minor), (120, 0))
        self.assertEqual(LedgerEntry.objects.count(), 1)
        self.assertEqual(PlatformAuditEvent.objects.filter(action='ai.cost.reconcile').count(), 1)
        with self.assertRaises(ValidationError):
            reserve(self.org.pk, 'next', 1)
        with self.assertRaises(ValidationError):
            self.apply(119)

    def test_wrong_currency_invalid_amount_and_missing_reference_leave_hold(self):
        for kwargs in ({'currency':'USD'}, {'amount':True}, {'amount':-1}, {'reference':''}):
            with self.assertRaises(ValidationError):
                self.apply(**kwargs)
        self.budget.refresh_from_db()
        self.assertEqual(self.budget.reserved_minor, 80)
        self.assertFalse(LedgerEntry.objects.exists())

    def test_non_supervisor_cannot_reconcile_or_view(self):
        PlatformSupervisor.objects.filter(user=self.actor).delete()
        with self.assertRaises(Http404):
            self.apply()
        self.client.force_login(self.actor)
        self.assertEqual(self.client.get('/supervisor/ai-costs/').status_code, 404)

    def test_zero_confirmed_cost_releases_reservation(self):
        self.assertEqual(self.apply(0).status, 'RELEASED')
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.spent_minor, self.budget.reserved_minor), (0, 0))

    def test_runtime_role_can_reconcile_with_platform_context(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL RLS required')
        from scripts.database_grants import RUNTIME_READ, RUNTIME_AUTH_WRITE
        with connection.cursor() as cursor:
            for table in RUNTIME_READ:
                cursor.execute('GRANT SELECT ON ' + table + ' TO danasand_runtime')
            for table, permissions in RUNTIME_AUTH_WRITE.items():
                cursor.execute('GRANT ' + permissions + ' ON ' + table + ' TO danasand_runtime')
            cursor.execute('GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO danasand_runtime')
            cursor.execute('SET LOCAL ROLE danasand_runtime')
        try:
            self.assertEqual(self.apply(90).status, 'SETTLED')
        finally:
            with connection.cursor() as cursor:
                cursor.execute('RESET ROLE')

    def test_supervisor_requires_recent_mfa(self):
        self.client.force_login(self.actor)
        response = self.client.post(f'/supervisor/ai-costs/{self.item.pk}/', {
            'amount': 90, 'currency': 'IRR', 'reference': 'report-1',
            'reason': 'Verified report', 'confirmed': 'on'})
        self.assertEqual(response.status_code, 302)
        self.assertIn('security', response.url)
        self.assertFalse(LedgerEntry.objects.exists())

    def test_confirmed_supervisor_form_requires_confirmation_then_records_charge(self):
        import time
        from app.accounts.security import begin_enrollment
        from app.core.models import MFADevice
        begin_enrollment(self.actor)
        MFADevice.objects.filter(user=self.actor).update(confirmed=True)
        self.client.force_login(self.actor)
        session = self.client.session
        session['mfa_at'] = time.time()
        session.save()
        url = f'/supervisor/ai-costs/{self.item.pk}/'
        self.assertContains(self.client.get(url), 'مصرف قطعی')
        data = {'amount': 90, 'currency':'IRR', 'reference':'provider-1', 'reason':'Verified statement'}
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertFalse(LedgerEntry.objects.exists())
        data['confirmed'] = 'on'
        self.assertRedirects(self.client.post(url, data), '/supervisor/ai-costs/')
        self.assertEqual(LedgerEntry.objects.get().amount_minor, 90)
