from decimal import Decimal
from django.test import TestCase
from django.http import Http404
from django.core.exceptions import ValidationError
from app.core.models import Budget,PlatformSupervisor,PlatformAuditEvent
from app.core.platform_budget import save_budget
from app.core.management_forms import OrganizationForm
from tests.integration.test_vertical_slice import VerticalSliceFixtures

class PlatformBudgetTests(VerticalSliceFixtures,TestCase):
 def setUp(self):
  super().setUp()
  PlatformSupervisor.objects.create(user=self.outsider)
 def test_independent_budgets_and_form_units(self):
  save_budget(self.outsider,self.org,Decimal('12.34'),'USD','test budget')
  save_budget(self.outsider,self.other,5000,'IRR','another budget')
  self.assertEqual(Budget.objects.get(organization=self.org).limit_minor,1234)
  self.assertEqual(Budget.objects.get(organization=self.other).limit_minor,5000)
  form=OrganizationForm(instance=self.org,editing=True)
  self.assertEqual(form.fields['budget_amount'].initial,Decimal('12.34'))
  self.assertEqual(PlatformAuditEvent.objects.filter(action='organization.budget.update').count(),2)
 def test_normal_owner_cannot_change_budget(self):
  with self.assertRaises(Http404):save_budget(self.owner,self.org,10,'USD','unauthorized')
  self.assertFalse(Budget.objects.filter(organization=self.org).exists())
 def test_reserved_money_and_currency_protected(self):
  budget=Budget.objects.create(organization=self.org,limit_minor=2000,spent_minor=500,reserved_minor=500,currency='USD')
  with self.assertRaises(ValidationError):save_budget(self.outsider,self.org,9,'USD','too low')
  with self.assertRaises(ValidationError):save_budget(self.outsider,self.org,100,'EUR','wrong currency')
  budget.refresh_from_db();self.assertEqual(budget.limit_minor,2000)
 def test_invalid_amounts_and_long_reason(self):
  for amount,currency in [(-1,'USD'),('NaN','USD'),('1.5','IRR'),(1,'BAD')]:
   with self.assertRaises(ValidationError):save_budget(self.outsider,self.org,amount,currency,'invalid budget')
  save_budget(self.outsider,self.org,0,'USD','x'*300)
