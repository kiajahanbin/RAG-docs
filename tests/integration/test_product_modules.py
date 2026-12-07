import io
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from app.authorization.policy import PERMISSIONS
from app.core.models import Budget, Document, Invoice, LedgerEntry, Membership, Organization, Role, WorkflowDefinition
from app.billing.services import create_invoice, record_receipt, reserve, settle
from app.workflows.services import advance, publish_definition, start
from app.reports.services import export_bytes, safe_cell


@override_settings(BILLING_ENABLED=True)
class ProductModuleTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('operator')
        from app.accounts.security import begin_enrollment
        from app.core.models import MFADevice
        begin_enrollment(self.user)
        MFADevice.objects.filter(user=self.user).update(confirmed=True)
        self.org = Organization.objects.create(name='test')
        self.role = Role.objects.create(organization=self.org, name='operator', capabilities=sorted(PERMISSIONS))
        Membership.objects.create(organization=self.org, role=self.role, user=self.user)

    def test_reservations_hold_unknown_and_settle_once(self):
        Budget.objects.create(organization=self.org, limit_minor=100)
        reservation = reserve(self.org.id, 'generation-1', 80)
        self.assertEqual(reserve(self.org.id, 'generation-1', 80).id, reservation.id)
        with self.assertRaises(ValidationError):
            reserve(self.org.id, 'generation-2', 30)
        settle(reservation.id, unknown=True)
        self.assertEqual(Budget.objects.get(organization=self.org).reserved_minor, 80)
        settle(reservation.id, actual_amount=60)
        settle(reservation.id, actual_amount=60)
        budget = Budget.objects.get(organization=self.org)
        self.assertEqual((budget.spent_minor, budget.reserved_minor), (60, 0))
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_manual_receipt_duplicate_is_not_double_charged(self):
        invoice = create_invoice(self.user, self.org.id, 1000, 'IRR', 'اشتراک')
        record_receipt(self.user, self.org.id, invoice.id, 'bank-001')
        record_receipt(self.user, self.org.id, invoice.id, 'bank-001')
        self.assertEqual(LedgerEntry.objects.count(), 1)
        other = create_invoice(self.user, self.org.id, 2000, 'IRR', 'اشتراک دوم')
        with self.assertRaises(ValidationError):
            record_receipt(self.user, self.org.id, other.id, 'bank-001')

    def test_workflow_pinned_version_and_stale_transition(self):
        document = Document.objects.create(organization=self.org, owner=self.user, title='test')
        spec = {'states': ['draft', 'approved'], 'initial': 'draft', 'transitions': [
            {'from': 'draft', 'to': 'approved', 'permission': 'document.approve'}]}
        first = publish_definition(self.user, self.org.id, 'review', spec)
        instance = start(self.user, self.org.id, first.id, document.id)
        second = publish_definition(self.user, self.org.id, 'review', spec)
        self.assertEqual(second.version, 2)
        instance.refresh_from_db()
        self.assertEqual(instance.definition_id, first.id)
        advance(self.user, self.org.id, instance.id, 'approved', 1, 'reviewed')
        with self.assertRaises(ValidationError):
            advance(self.user, self.org.id, instance.id, 'approved', 1, 'repeat')

    def test_untrusted_workflow_expression_rejected(self):
        with self.assertRaises(ValidationError):
            publish_definition(self.user, self.org.id, 'unsafe', {'python': 'print(1)'})

    def test_exports_are_real_files_and_formula_safe(self):
        from openpyxl import load_workbook
        from docx import Document as WordDocument
        rows = [{'title': '=HYPERLINK("https://bad")', 'processing': 'READY'}]
        self.assertEqual(safe_cell(' =1+1'), "' =1+1")
        csv = export_bytes(rows, ['title'], 'csv').decode('utf-8-sig')
        self.assertIn("'=HYPERLINK", csv)
        workbook = load_workbook(io.BytesIO(export_bytes(rows, ['title'], 'xlsx')))
        self.assertEqual(workbook.active['A2'].data_type, 's')
        word = WordDocument(io.BytesIO(export_bytes(rows, ['title'], 'docx')))
        self.assertTrue(word.tables)

    def test_product_pages_render_and_finance_is_role_gated(self):
        from django.urls import reverse
        self.client.force_login(self.user)
        for name in ['organization-admin', 'workflows', 'billing', 'reports', 'collaboration', 'security']:
            args = [] if name == 'security' else [self.org.id]
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, name)
        self.role.capabilities = ['document.view_metadata']
        self.role.save()
        self.assertEqual(self.client.get(reverse('billing', args=[self.org.id])).status_code, 404)
