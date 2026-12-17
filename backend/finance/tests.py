import json
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

from django.test import Client, TestCase
from django.utils import timezone

from accounts.models import User
from properties.models import Building, Room
from rentals.models import Agreement, Tenant, TenantBuildingAssignment

from .models import DepositTransaction, Expense, ExpenseCategory, Payment, RentCharge
from .services import monthly_due_dates


class MonthlyScheduleTests(TestCase):
    def test_month_end_anchor_does_not_drift(self):
        self.assertEqual(
            list(monthly_due_dates(date(2027, 1, 31), date(2027, 4, 30))),
            [
                date(2027, 1, 31),
                date(2027, 2, 28),
                date(2027, 3, 31),
                date(2027, 4, 30),
            ],
        )

    def test_leap_year_and_inclusive_end_date(self):
        self.assertEqual(
            list(monthly_due_dates(date(2028, 1, 30), date(2028, 3, 30))),
            [date(2028, 1, 30), date(2028, 2, 29), date(2028, 3, 30)],
        )


class FinancialWorkflowTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="finance-owner",
            email="finance-owner@example.test",
            phone_number="+971530000001",
            role=User.Role.OWNER,
            password="test-password",
        )
        self.manager = User.objects.create_user(
            username="finance-manager",
            email="finance-manager@example.test",
            phone_number="+971530000002",
            role=User.Role.MANAGER,
            password="test-password",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.other_manager = User.objects.create_user(
            username="other-finance-manager",
            email="other-finance-manager@example.test",
            phone_number="+971530000003",
            role=User.Role.MANAGER,
            password="test-password",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.building = Building.objects.create(
            code="FIN-01",
            name="Finance Building",
            address="Dubai, UAE",
            latitude="25.204849",
            longitude="55.270783",
            manager=self.manager,
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.room = Room.objects.create(
            building=self.building,
            floor=1,
            number="101",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.tenant = Tenant.objects.create(
            first_name="Finance",
            last_name="Tenant",
            phone_number="+971530000004",
            identity_type=Tenant.IdentityType.PASSPORT,
            identity_number="FINANCE-PASSPORT",
            created_by=self.manager,
            updated_by=self.manager,
        )
        self.assignment = TenantBuildingAssignment.objects.create(
            tenant=self.tenant,
            building=self.building,
            assigned_by_manager=self.manager,
            created_by=self.manager,
            updated_by=self.manager,
        )
        self.category = ExpenseCategory.objects.create(
            code="UTILITIES",
            name="Utilities",
            is_active=True,
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.client = self.client_for(self.manager)

    def client_for(self, user):
        client = Client()
        client.force_login(user)
        return client

    def post_json(self, client, path, payload):
        return client.post(path, json.dumps(payload), content_type="application/json")

    def check_in(self):
        today = timezone.localdate()
        response = self.post_json(
            self.client,
            "/api/agreements/",
            {
                "tenant_assignment_id": self.assignment.id,
                "room_id": self.room.id,
                "start_date": str(today),
                "end_date": str(today + timedelta(days=75)),
                "monthly_rent": "5000.00",
                "deposit": "1000.00",
                "action": "check_in",
            },
        )
        self.assertEqual(response.status_code, 201)
        return Agreement.objects.get(pk=response.json()["id"])

    def pay(self, charge, amount, request_key=None):
        return self.post_json(
            self.client,
            f"/api/rent-charges/{charge.id}/payments/",
            {
                "payment_date": str(timezone.localdate()),
                "amount": str(amount),
                "payment_method": "bank_transfer",
                "request_key": str(request_key or uuid4()),
            },
        )

    def test_checkin_generates_charges_and_payment_is_idempotent(self):
        agreement = self.check_in()
        charges = list(RentCharge.objects.filter(agreement=agreement).order_by("due_date"))
        self.assertGreaterEqual(len(charges), 3)
        self.assertEqual(charges[0].due_date, agreement.actual_start_date)

        request_key = uuid4()
        first = self.pay(charges[0], "2000.00", request_key)
        retry = self.pay(charges[0], "2000.00", request_key)
        overpayment = self.pay(charges[0], "3000.01")
        final = self.pay(charges[0], "3000.00")

        self.assertEqual(first.status_code, 201)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(first.json()["id"], retry.json()["id"])
        self.assertEqual(overpayment.status_code, 400)
        self.assertEqual(final.status_code, 201)
        self.assertEqual(Payment.objects.filter(rent_charge=charges[0]).count(), 2)

    def test_checkout_cancels_future_unpaid_charges_and_allows_old_debt_payment(self):
        agreement = self.check_in()
        charges = list(RentCharge.objects.filter(agreement=agreement).order_by("due_date"))
        current_charge = charges[0]
        self.assertEqual(self.pay(current_charge, "4500.00").status_code, 201)

        checkout = self.post_json(
            self.client,
            f"/api/agreements/{agreement.id}/checkout/",
            {},
        )

        self.assertEqual(checkout.status_code, 200)
        self.assertEqual(
            RentCharge.objects.filter(
                agreement=agreement,
                due_date__gt=timezone.localdate(),
                cancelled_at__isnull=False,
            ).count(),
            len(charges) - 1,
        )
        self.assertEqual(self.pay(current_charge, "500.00").status_code, 201)

    def test_deposit_balance_rules_and_summary_exclusion(self):
        agreement = self.check_in()
        collected_key = uuid4()
        collected = self.post_json(
            self.client,
            f"/api/agreements/{agreement.id}/deposit-transactions/",
            {
                "transaction_type": "collected",
                "transaction_date": str(timezone.localdate()),
                "amount": "1000.00",
                "payment_method": "cash",
                "request_key": str(collected_key),
            },
        )
        refunded = self.post_json(
            self.client,
            f"/api/agreements/{agreement.id}/deposit-transactions/",
            {
                "transaction_type": "refunded",
                "transaction_date": str(timezone.localdate()),
                "amount": "400.00",
                "payment_method": "cash",
                "request_key": str(uuid4()),
            },
        )
        excessive = self.post_json(
            self.client,
            f"/api/agreements/{agreement.id}/deposit-transactions/",
            {
                "transaction_type": "withheld",
                "transaction_date": str(timezone.localdate()),
                "amount": "600.01",
                "request_key": str(uuid4()),
            },
        )

        self.assertEqual(collected.status_code, 201)
        self.assertEqual(refunded.status_code, 201)
        self.assertEqual(excessive.status_code, 400)
        self.assertEqual(DepositTransaction.objects.filter(agreement=agreement).count(), 2)
        summary = self.client.get(
            f"/api/finance/summary/?month={timezone.localdate():%Y-%m}"
        ).json()
        self.assertEqual(summary["collections"], "0.00")

    def test_expense_and_monthly_summary_reconcile(self):
        agreement = self.check_in()
        current_charge = RentCharge.objects.get(
            agreement=agreement,
            due_date=timezone.localdate(),
        )
        self.assertEqual(self.pay(current_charge, "5000.00").status_code, 201)
        expense = self.post_json(
            self.client,
            "/api/expenses/",
            {
                "building_id": self.building.id,
                "category_id": self.category.id,
                "expense_date": str(timezone.localdate()),
                "amount": "750.00",
                "description": "Monthly utilities",
            },
        )

        self.assertEqual(expense.status_code, 201)
        summary = self.client.get(
            f"/api/finance/summary/?month={timezone.localdate():%Y-%m}"
        ).json()
        self.assertEqual(summary["expectedRent"], "5000.00")
        self.assertEqual(summary["collections"], "5000.00")
        self.assertEqual(summary["expenses"], "750.00")
        self.assertEqual(summary["estimatedCashOperatingProfit"], "4250.00")

    def test_cross_manager_and_owner_mutations_are_forbidden(self):
        agreement = self.check_in()
        charge = RentCharge.objects.filter(agreement=agreement).first()
        other_client = self.client_for(self.other_manager)
        owner_client = self.client_for(self.owner)

        self.assertEqual(other_client.get(f"/api/rent-charges/{charge.id}/").status_code, 404)
        owner_payment = self.post_json(
            owner_client,
            f"/api/rent-charges/{charge.id}/payments/",
            {
                "payment_date": str(timezone.localdate()),
                "amount": "1.00",
                "payment_method": "cash",
                "request_key": str(uuid4()),
            },
        )
        owner_expense = self.post_json(
            owner_client,
            "/api/expenses/",
            {
                "building_id": self.building.id,
                "category_id": self.category.id,
                "expense_date": str(timezone.localdate()),
                "amount": "1.00",
                "description": "Forbidden",
            },
        )
        self.assertEqual(owner_payment.status_code, 403)
        self.assertEqual(owner_expense.status_code, 403)
