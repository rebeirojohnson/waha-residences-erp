from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from uuid import uuid4

from django.db import connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone

from . import tests as workflows
from .models import Expense, Payment, RentCharge


class LedgerFixture:
    # Reuse the workflow's owner, managers, property and real check-in request.
    setUp = workflows.FinancialWorkflowTests.setUp
    client_for = workflows.FinancialWorkflowTests.client_for
    post_json = workflows.FinancialWorkflowTests.post_json
    check_in = workflows.FinancialWorkflowTests.check_in
    pay = workflows.FinancialWorkflowTests.pay


class LedgerTests(LedgerFixture, TestCase):
    def test_due_windows_and_receipts(self):
        today = timezone.localdate()
        agreement = self.check_in()
        current, future = RentCharge.objects.filter(agreement=agreement)[:2]
        prior = RentCharge.objects.create(
            agreement=agreement, amount="5000.00", due_date=today.replace(day=1) - timedelta(days=1),
            created_by=self.manager, updated_by=self.manager,
        )
        self.assertEqual(self.pay(future, "1.00").status_code, 400)
        self.assertEqual(self.pay(prior, "4999.99").status_code, 201)
        url = "/api/rent-charges/"
        scope = {"building": self.building.pk, "agreement": agreement.pk}
        overdue = self.client.get(url, {**scope, "payment_status": "overdue"}).json()
        self.assertEqual(overdue["count"], 1)
        self.assertEqual(overdue["results"][0]["remaining_amount"], "0.01")
        self.assertEqual(overdue["results"][0]["tenant_name"], "Finance Tenant")
        outstanding = self.client.get(url, {**scope, "payment_status": "outstanding"}).json()
        self.assertEqual([r["id"] for r in outstanding["results"]], [prior.pk, current.pk])
        month = today.strftime("%Y-%m")
        expected = self.client.get(url, {**scope, "month": month, "payment_status": "expected"}).json()
        self.assertEqual([r["id"] for r in expected["results"]], [current.pk])
        receipts = self.client.get("/api/payments/", {**scope, "month": month}).json()
        self.assertEqual(receipts["results"][0]["rent_charge"], prior.pk)
        self.assertEqual(receipts["results"][0]["tenant_name"], "Finance Tenant")
        other = self.client_for(self.other_manager)
        self.assertEqual(other.get("/api/payments/", scope).json()["count"], 0)
        self.assertEqual(other.get("/api/finance/outstanding/", scope).status_code, 404)

    def test_deposit_totals_ignore_pagination_and_replays(self):
        agreement = self.check_in()
        url = f"/api/agreements/{agreement.pk}/deposit-transactions/"
        data = {
            "transaction_date": str(timezone.localdate()), "transaction_type": "collected",
            "request_key": str(uuid4()), "amount": "100.00", "payment_method": "cash",
        }
        self.assertEqual(self.post_json(self.client, url, data).status_code, 201)
        self.assertEqual(self.post_json(self.client, url, data).status_code, 200)
        changed = {**data, "payment_method": "card"}
        self.assertEqual(self.post_json(self.client, url, changed).status_code, 409)
        for kind in ("refunded", "withheld"):
            payload = {**data, "transaction_type": kind, "amount": "20.00", "request_key": str(uuid4())}
            if kind == "withheld":
                del payload["payment_method"]
            self.assertEqual(self.post_json(self.client, url, payload).status_code, 201)
        path = f"/api/deposit-transactions/?agreement={agreement.pk}&page_size=1"
        result = self.client.get(path).json()
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(result["balances"]["held"], "60.00")
        self.assertEqual(result["balances"]["uncollected"], "900.00")
        self.assertEqual(self.client_for(self.other_manager).get(path).status_code, 404)

    def test_major_expense_across_months_and_retry_key(self):
        url = "/api/expenses/"
        today = timezone.localdate()
        data = {
            "building_id": self.building.pk, "category_id": self.category.pk,
            "expense_date": str(today.replace(day=1) - timedelta(days=1)),
            "amount": "5000.00", "description": "Utilities", "request_key": str(uuid4()),
        }
        self.assertEqual(self.post_json(self.client, url, data).status_code, 201)
        self.assertEqual(self.post_json(self.client, url, data).status_code, 200)
        self.assertEqual(self.post_json(self.client, url, {**data, "amount": "1"}).status_code, 409)
        forged = {**data, "maintenance_request": 9}
        self.assertEqual(self.post_json(self.client, url, forged).status_code, 400)
        self.assertEqual(Expense.objects.count(), 1)
        self.assertEqual(self.client.get(url, {"major": "true"}).json()["count"], 1)
        self.assertEqual(self.client.get(url, {"month": today.strftime("%Y-%m")}).json()["count"], 0)
        self.assertEqual(self.client.get(url, {"maintenance_request": 9}).json()["count"], 0)

    def test_bad_query_values(self):
        for path in (
            "expenses/?major=maybe", "expenses/?category=-1", "expenses/?maintenance_request=abc",
            "payments/?month=2026-1", "finance/summary/?building=x", "rent-charges/?due_before=x",
            "rent-charges/?agreement=99999999999999999999", "deposit-transactions/?agreement=0",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(f"/api/{path}").status_code, 400)


@skipUnlessDBFeature("has_select_for_update")
class ConcurrentPaymentTests(LedgerFixture, TransactionTestCase):
    def race(self, keys):
        charge = RentCharge.objects.filter(agreement=self.check_in()).first()
        path = f"/api/rent-charges/{charge.pk}/payments/"
        barrier = Barrier(2, timeout=15)

        def submit(key):
            try:
                client = self.client_for(self.manager)
                barrier.wait()
                return self.post_json(client, path, {
                    "payment_date": str(timezone.localdate()), "payment_method": "cash",
                    "request_key": str(key), "amount": "3000.00",
                }).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = sorted(pool.map(submit, keys))
        self.assertEqual(Payment.objects.filter(rent_charge=charge).count(), 1)
        return statuses

    def test_two_partial_payments_cannot_overpay(self):
        self.assertEqual(self.race([uuid4(), uuid4()]), [201, 400])

    def test_simultaneous_retries_return_one_receipt(self):
        self.assertEqual(self.race([uuid4()] * 2), [200, 201])
