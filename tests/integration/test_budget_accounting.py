from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.core.exceptions import ValidationError
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase

from app.billing.services import reserve, settle
from app.core.models import Budget, LedgerEntry, Organization, Reservation


class BudgetAccountingTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name='budget accounting')
        self.budget = Budget.objects.create(organization=self.org, limit_minor=100)

    def test_duplicate_reservation_still_validates_input(self):
        reserve(self.org.pk, 'one', 1)
        for amount in (True, 1.0, 0, -1):
            with self.assertRaises(ValidationError):
                reserve(self.org.pk, 'one', amount)
        for key in ('', ' ', 'x' * 161, None):
            with self.assertRaises(ValidationError):
                reserve(self.org.pk, key, 1)
        self.assertEqual(Reservation.objects.count(), 1)

    def test_conflicting_settlement_cannot_silently_succeed(self):
        item = reserve(self.org.pk, 'one', 80)
        settle(item.pk, actual_amount=60)
        settle(item.pk, actual_amount=60)
        for amount in (59, 61, None, True, 60.0):
            with self.assertRaises(ValidationError):
                settle(item.pk, actual_amount=amount)
        settle(item.pk, unknown=True)
        self.budget.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(item.status, 'SETTLED')
        self.assertEqual((self.budget.spent_minor, self.budget.reserved_minor), (60, 0))
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_unknown_retains_reservation_until_reconciled(self):
        item = reserve(self.org.pk, 'one', 80)
        with self.assertRaises(ValidationError):
            settle(item.pk, actual_amount=0, unknown=True)
        settle(item.pk, unknown=True)
        with self.assertRaises(ValidationError):
            reserve(self.org.pk, 'two', 21)
        settle(item.pk, actual_amount=0)
        settle(item.pk, actual_amount=0)
        reserve(self.org.pk, 'two', 100)
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.spent_minor, self.budget.reserved_minor), (0, 100))


class BudgetConcurrencyTests(TransactionTestCase):
    def setUp(self):
        if connection.vendor != 'postgresql':
            self.skipTest('Real PostgreSQL locking required')
        self.org = Organization.objects.create(name='concurrent budget')
        self.budget = Budget.objects.create(organization=self.org, limit_minor=100)

    def parallel(self, operation):
        barrier = Barrier(5)

        def run(index):
            try:
                barrier.wait(timeout=10)
                return operation(index)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(run, index) for index in range(5)]
            return [future.result(timeout=20) for future in futures]

    def test_parallel_reservations_cannot_overspend(self):
        def operation(index):
            try:
                reserve(self.org.pk, f'call-{index}', 60)
                return True
            except ValidationError:
                return False

        self.assertEqual(sum(self.parallel(operation)), 1)
        self.budget.refresh_from_db()
        self.assertEqual(self.budget.reserved_minor, 60)
        self.assertEqual(Reservation.objects.count(), 1)

    def test_parallel_settlement_charges_once(self):
        item = reserve(self.org.pk, 'one', 80)
        self.parallel(lambda index: settle(item.pk, actual_amount=50).pk)
        self.budget.refresh_from_db()
        self.assertEqual((self.budget.spent_minor, self.budget.reserved_minor), (50, 0))
        self.assertEqual(LedgerEntry.objects.count(), 1)
