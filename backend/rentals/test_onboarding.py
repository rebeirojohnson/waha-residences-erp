from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.db import connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AuditLog, User
from finance.models import RentCharge
from properties.models import Building, Room

from .models import Agreement, Tenant, TenantBuildingAssignment


class OnboardingFixture:
    endpoint = "/api/agreements/onboard/"

    def setUp(self):
        super().setUp()
        self.owner = User.objects.create_user(
            username="owner", role=User.Role.OWNER, email="owner@example.test",
            phone_number="+971510000001",
        )
        audit = {"created_by": self.owner, "updated_by": self.owner}
        self.manager, self.other = [
            User.objects.create_user(
                username=f"manager{i}", role=User.Role.MANAGER, email=f"m{i}@example.test",
                phone_number=f"+97151000000{i}", **audit,
            ) for i in (2, 3)
        ]
        self.building = Building.objects.create(
            code="TEST-1", name="Test building", manager=self.manager, address="Dubai",
            latitude="25.204849", longitude="55.270783", **audit,
        )
        self.room = Room.objects.create(building=self.building, number="101", floor=1, **audit)
        self.today = timezone.localdate()
        self.profile = {
            "first_name": "Example", "last_name": "Tenant", "phone_number": "+971520000001",
            "identity_type": "passport", "identity_number": "TEST-0001",
        }
        self.terms = {
            "room_id": self.room.id, "start_date": str(self.today), "end_date": str(self.today),
            "monthly_rent": "1234.56", "deposit": "500.00", "action": "check_in",
        }
        self.client = APIClient()
        self.client.force_authenticate(self.manager)

    def post(self, path, **body):
        return self.client.post(path, body, format="json")


class OnboardingTests(OnboardingFixture, TestCase):
    def test_check_in_and_renewal_history_are_scoped_and_paginated(self):
        response = self.post(self.endpoint, tenant=self.profile, **self.terms)
        self.assertEqual(response.status_code, 201, response.data)
        lease = response.json()
        self.assertEqual(lease["status"], "active")
        self.assertEqual(str(RentCharge.objects.get(agreement_id=lease["id"]).amount), "1234.56")
        path = f"/api/agreements/{lease['id']}/"
        for days in (1, 2):
            renewed = self.post(path + "renew/", new_end_date=str(self.today + timedelta(days=days)))
            self.assertEqual(renewed.status_code, 200, renewed.data)
        history = self.client.get(path + "renewals/?page_size=1&page=2").json()
        self.assertEqual(history["count"], 2)
        self.assertEqual(history["results"][0]["previous_end_date"], str(self.today))
        filters = {
            "building": self.building.id, "room": self.room.id, "tenant": lease["tenant"]["id"],
            "status": "active", "ending_before": str(self.today + timedelta(days=2)),
        }
        self.assertEqual(self.client.get("/api/agreements/", filters).json()["count"], 1)
        filters["ending_before"] = str(self.today)
        self.assertEqual(self.client.get("/api/agreements/", filters).json()["count"], 0)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(path + "renewals/").status_code, 404)

    def test_reserve_reuse_assignment_exit_and_reassign(self):
        tenant = self.post("/api/tenants/", **self.profile).json()
        terms = dict(self.terms, action="reserve", tenant_id=tenant["id"])
        first = self.post(self.endpoint, **terms)
        self.assertEqual(first.status_code, 201, first.data)
        self.assertFalse(RentCharge.objects.exists())
        assignment = first.json()["tenant_assignment"]
        exit_path = f"/api/tenant-assignments/{assignment}/exit/"
        self.assertEqual(self.post(exit_path).status_code, 409)
        self.post(f"/api/agreements/{first.json()['id']}/cancel/")
        second = self.post(self.endpoint, **terms).json()
        self.assertEqual(second["tenant_assignment"], assignment)
        self.post(f"/api/agreements/{second['id']}/cancel/")
        self.assertEqual(self.post(exit_path).status_code, 200)
        self.assertEqual(self.post(self.endpoint, **terms).status_code, 201)
        history = self.client.get(
            "/api/tenant-assignments/", {"tenant": tenant["id"], "page_size": 1, "page": 2},
        ).json()
        self.assertEqual(history["count"], 2)
        self.assertIsNotNone(history["results"][0]["ended_at"])
        tenants = self.client.get("/api/tenants/", {"building": self.building.id}).json()
        self.assertEqual(tenants["count"], 1)
        self.assertEqual(tenants["results"][0]["current_building"], self.building.id)

    def test_late_date_failure_rolls_back_profile_assignment_and_audit(self):
        before = AuditLog.objects.count()
        response = self.post(
            self.endpoint, tenant=self.profile, actual_start_date=str(self.today + timedelta(days=1)),
            **self.terms,
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Tenant.objects.exists())
        self.assertFalse(TenantBuildingAssignment.objects.exists())
        self.assertFalse(Agreement.objects.exists())
        self.assertFalse(RentCharge.objects.exists())
        self.assertEqual(AuditLog.objects.count(), before)

    def test_unassigned_tenant_id_cannot_be_claimed_by_another_manager(self):
        self.client.force_authenticate(self.other)
        tenant = self.post("/api/tenants/", **self.profile).json()
        self.assertEqual(self.post(self.endpoint, tenant_id=tenant["id"], **self.terms).status_code, 404)
        self.client.force_authenticate(self.manager)
        path = f"/api/tenants/{tenant['id']}/assign/"
        self.assertEqual(self.post(path, buildingId=self.building.id).status_code, 404)
        self.assertEqual(self.post(self.endpoint, tenant_id=tenant["id"], **self.terms).status_code, 404)
        self.assertFalse(TenantBuildingAssignment.objects.exists())

    def test_transfer_revokes_historical_scope_even_for_tenant_creator(self):
        tenant = self.post("/api/tenants/", **self.profile).json()
        path = f"/api/tenants/{tenant['id']}/assign/"
        assignment = self.post(path, buildingId=self.building.id).json()
        self.post(f"/api/tenant-assignments/{assignment['id']}/exit/")
        Building.objects.filter(pk=self.building.pk).update(manager=self.other)
        own = Building.objects.create(
            code="TEST-2", name="Second building", manager=self.manager, address="Dubai",
            latitude="25.204849", longitude="55.270783", created_by=self.owner, updated_by=self.owner,
        )
        self.assertEqual(self.post(path, buildingId=own.id).status_code, 404)
        self.assertEqual(self.client.get("/api/tenants/", {"building": self.building.id}).json()["count"], 0)
        self.assertEqual(self.post(self.endpoint, tenant_id=tenant["id"], **self.terms).status_code, 404)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.post(self.endpoint, tenant_id=tenant["id"], **self.terms).status_code, 201)

    def test_requires_exactly_one_tenant_and_manager_role(self):
        self.assertEqual(self.post(self.endpoint, **self.terms).status_code, 400)
        self.assertEqual(self.post(self.endpoint, tenant_id=1, tenant=self.profile, **self.terms).status_code, 400)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.post(self.endpoint, tenant=self.profile, **self.terms).status_code, 403)
        self.assertFalse(Tenant.objects.exists())


class ConcurrentOnboardingTests(OnboardingFixture, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_only_one_room_claim_commits(self):
        start = Barrier(2, timeout=10)

        def claim(number):
            try:
                client = APIClient()
                client.force_authenticate(User.objects.get(pk=self.manager.pk))
                tenant = dict(self.profile, identity_number=f"RACE-{number}")
                start.wait()
                return client.post(self.endpoint, {**self.terms, "tenant": tenant}, format="json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(claim, (1, 2)), [201, 409])
        for model in (Tenant, TenantBuildingAssignment, Agreement, RentCharge):
            self.assertEqual(model.objects.count(), 1)
