from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone as dt_timezone
from threading import Barrier
from unittest.mock import patch, Mock
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from app.billing.periods import advance, advance_due, current_month
from app.billing.services import reserve, settle
from app.billing.reconciliation import reconcile
from app.billing.metering import metered_call, BudgetError
from app.core.models import Budget, BudgetPeriod, Organization, PlatformSupervisor, LedgerEntry, Reservation
from app.tenancy.context import database_context

JAN = date(2027, 1, 1)
FEB = date(2027, 2, 1)


class BudgetPeriodTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='monthly budget')
        self.budget = Budget.objects.create(organization=self.org, limit_minor=100,
            spent_minor=25, period_start=JAN, currency='IRR')

    def test_tehran_boundary_ignores_active_timezone(self):
        with patch('app.billing.periods.timezone.now', return_value=datetime(2027, 1, 31, 20, 29, tzinfo=dt_timezone.utc)):
            self.assertEqual(current_month(), JAN)
        with patch('app.billing.periods.timezone.now', return_value=datetime(2027, 1, 31, 20, 30, tzinfo=dt_timezone.utc)):
            self.assertEqual(current_month(), FEB)

    def test_rollover_preserves_open_holds_and_archives_once(self):
        with patch('app.billing.periods.current_month', return_value=JAN):
            item = reserve(self.org.pk, 'open', 60)
            settle(item.pk, unknown=True)
        with patch('app.billing.periods.current_month', return_value=FEB):
            advance(self.org.pk)
            advance(self.org.pk)
            reserve(self.org.pk, 'new', 40)
            with self.assertRaises(ValidationError):
                reserve(self.org.pk, 'exceeds', 1)
        old = BudgetPeriod.objects.get()
        self.assertEqual((old.period_start, old.spent_minor, old.reserved_minor), (JAN, 25, 60))
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.period_start, self.budget.spent_minor, self.budget.reserved_minor), (FEB, 0, 100))
        item.refresh_from_db()
        self.assertEqual(item.status, 'UNKNOWN')

    def test_late_settlement_charges_new_month_once(self):
        with patch('app.billing.periods.current_month', return_value=JAN):
            item = reserve(self.org.pk, 'late', 60)
        with patch('app.billing.periods.current_month', return_value=FEB):
            settle(item.pk, actual_amount=45)
            settle(item.pk, actual_amount=45)
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.spent_minor, self.budget.reserved_minor), (45, 0))
        self.assertEqual(BudgetPeriod.objects.get().spent_minor, 25)
        self.assertEqual(LedgerEntry.objects.get().amount_minor, 45)

    def test_late_manual_overage_blocks_new_month_spend(self):
        actor = get_user_model().objects.create_user(username='monthly-supervisor')
        PlatformSupervisor.objects.create(user=actor, active=True)
        with patch('app.billing.periods.current_month', return_value=JAN):
            item = reserve(self.org.pk, 'unknown', 60)
            settle(item.pk, unknown=True)
        with patch('app.billing.periods.current_month', return_value=FEB):
            reconcile(actor, item.pk, 120, 'IRR', 'provider-1', 'Confirmed cost')
            with self.assertRaises(ValidationError):
                reserve(self.org.pk, 'next', 1)
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.spent_minor, self.budget.reserved_minor), (120, 0))
        self.assertEqual(BudgetPeriod.objects.get().spent_minor, 25)

    def test_scheduler_handles_missed_months_and_year_boundary(self):
        self.budget.period_start = date(2026, 12, 1)
        self.budget.save()
        with patch('app.billing.periods.current_month', return_value=FEB):
            self.assertEqual(advance_due(), 1)
            self.assertEqual(advance_due(), 0)
        self.assertEqual(list(BudgetPeriod.objects.order_by('period_start').values_list('spent_minor', flat=True)), [25, 0])

    def test_adoption_keeps_legacy_spend_and_backward_clock_is_rejected(self):
        self.budget.period_start = None
        self.budget.save()
        with patch('app.billing.periods.current_month', return_value=FEB):
            advance(self.org.pk)
        self.budget.refresh_from_db()
        self.assertEqual(self.budget.spent_minor, 25)
        self.assertFalse(BudgetPeriod.objects.exists())
        with patch('app.billing.periods.current_month', return_value=JAN):
            with self.assertRaises(ValidationError):
                advance(self.org.pk)

    def test_rollover_does_not_unblock_unknown_provider_cost(self):
        user = get_user_model().objects.create_user(username='monthly-owner')
        with patch('app.billing.periods.current_month', return_value=JAN):
            item = reserve(self.org.pk, 'unknown', 60)
            settle(item.pk, unknown=True)
        callback = Mock()
        rates = {'chat:test': {'currency':'IRR','reservation_minor':10,'input_per_million':'1','output_per_million':'1'}}
        with patch('app.billing.periods.current_month', return_value=FEB), override_settings(AI_BUDGET_ENFORCEMENT=True, AI_TARIFFS=rates):
            advance(self.org.pk)
            with self.assertRaises(BudgetError):
                metered_call(user, self.org.pk, 'chat', 'test', callback)
        callback.assert_not_called()

    def test_runtime_and_worker_can_close_but_history_is_tenant_scoped(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL RLS required')
        actor = get_user_model().objects.create_user(username='period-supervisor')
        PlatformSupervisor.objects.create(user=actor, active=True)
        with connection.cursor() as cursor:
            cursor.execute('SET LOCAL ROLE danasand_runtime')
        try:
            with database_context(None, actor.pk, platform=True), patch('app.billing.periods.current_month', return_value=FEB):
                advance(self.org.pk)
                self.assertEqual(BudgetPeriod.objects.count(), 1)
            with database_context(None, actor.pk, platform=False):
                self.assertEqual(BudgetPeriod.objects.count(), 0)
            with connection.cursor() as cursor:
                cursor.execute("SELECT has_table_privilege(current_user, 'core_budgetperiod', 'UPDATE'), has_table_privilege(current_user, 'core_budgetperiod', 'DELETE')")
                self.assertEqual(cursor.fetchone(), (False, False))
        finally:
            with connection.cursor() as cursor:
                cursor.execute('RESET ROLE')
        with connection.cursor() as cursor:
            cursor.execute('SET LOCAL ROLE danasand_worker')
        try:
            with patch('app.billing.periods.current_month', return_value=date(2027, 3, 1)):
                self.assertEqual(advance_due(), 1)
        finally:
            with connection.cursor() as cursor:
                cursor.execute('RESET ROLE')


class BudgetPeriodConcurrencyTests(TransactionTestCase):
    def test_five_first_requests_cannot_reset_each_others_spend(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL locks required')
        org = Organization.objects.create(name='month race')
        Budget.objects.create(organization=org, period_start=JAN, limit_minor=100, spent_minor=100)
        barrier = Barrier(5)
        def run(index):
            try:
                barrier.wait(timeout=10)
                try:
                    reserve(org.pk, f'new-{index}', 60)
                    return True
                except ValidationError:
                    return False
            finally:
                connections.close_all()
        with patch('app.billing.periods.current_month', return_value=FEB), ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(run, range(5)))
        self.assertEqual(sum(results), 1)
        self.assertEqual(BudgetPeriod.objects.count(), 1)
        self.assertEqual(Budget.objects.get(organization=org).reserved_minor, 60)
        self.assertEqual(Reservation.objects.count(), 1)
