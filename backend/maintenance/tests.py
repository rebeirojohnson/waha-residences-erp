import json
from datetime import timedelta

from django.test import Client, TestCase
from django.utils import timezone

from accounts.models import User
from finance.models import Expense, ExpenseCategory
from properties.models import Building, Room
from rentals.models import Agreement, Tenant, TenantBuildingAssignment

from .models import MaintenanceRequest


class MaintenanceWorkflowTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="maintenance-owner",
            email="maintenance-owner@example.test",
            phone_number="+971540000001",
            role=User.Role.OWNER,
            password="test-password",
        )
        self.manager = User.objects.create_user(
            username="maintenance-manager",
            email="maintenance-manager@example.test",
            phone_number="+971540000002",
            role=User.Role.MANAGER,
            password="test-password",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.other_manager = User.objects.create_user(
            username="other-maintenance-manager",
            email="other-maintenance-manager@example.test",
            phone_number="+971540000003",
            role=User.Role.MANAGER,
            password="test-password",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.building = Building.objects.create(
            code="MNT-01",
            name="Maintenance Building",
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
            first_name="Maintenance",
            last_name="Tenant",
            phone_number="+971540000004",
            identity_type=Tenant.IdentityType.PASSPORT,
            identity_number="MAINTENANCE-PASSPORT",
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
            code="MAINTENANCE",
            name="Maintenance",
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

    def create_request(self, *, blocking, cost="500.00", client=None):
        return self.post_json(
            client or self.client,
            "/api/maintenance-requests/",
            {
                "room_id": self.room.id,
                "description": "Repair room plumbing",
                "priority": "high",
                "assignee": "Facilities team",
                "blocks_room": blocking,
                "estimated_cost": cost,
            },
        )

    def create_agreement(self, action="check_in"):
        today = timezone.localdate()
        response = self.post_json(
            self.client,
            "/api/agreements/",
            {
                "tenant_assignment_id": self.assignment.id,
                "room_id": self.room.id,
                "start_date": str(today),
                "end_date": str(today + timedelta(days=60)),
                "monthly_rent": "5000.00",
                "deposit": "1000.00",
                "action": action,
            },
        )
        self.assertEqual(response.status_code, 201)
        return response.json()

    def test_ordinary_repair_is_allowed_while_occupied(self):
        self.create_agreement()

        response = self.create_request(blocking=False)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(self.client.get(f"/api/rooms/{self.room.id}/").json()["status"], "occupied")

    def test_blocking_repair_requires_checkout_or_reservation_cancellation(self):
        agreement = self.create_agreement()
        occupied_response = self.create_request(blocking=True)
        self.assertEqual(occupied_response.status_code, 409)
        self.assertIn("check out", occupied_response.json()["detail"])

        self.assertEqual(
            self.post_json(
                self.client,
                f"/api/agreements/{agreement['id']}/checkout/",
                {},
            ).status_code,
            200,
        )
        self.assertEqual(self.create_request(blocking=True).status_code, 201)

    def test_blocking_request_prevents_assignment_and_completion_posts_one_expense(self):
        response = self.create_request(blocking=True)
        self.assertEqual(response.status_code, 201)
        request_id = response.json()["id"]
        self.assertEqual(
            self.client.get(f"/api/rooms/{self.room.id}/").json()["status"],
            "under_maintenance",
        )

        blocked_agreement = self.create_agreement_request_only()
        self.assertEqual(blocked_agreement.status_code, 409)

        first = self.post_json(
            self.client,
            f"/api/maintenance-requests/{request_id}/complete/",
            {"actual_cost": "650.00"},
        )
        retry = self.post_json(
            self.client,
            f"/api/maintenance-requests/{request_id}/complete/",
            {"actual_cost": "650.00"},
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(
            Expense.objects.filter(maintenance_request_id=request_id).count(),
            1,
        )
        self.assertEqual(self.client.get(f"/api/rooms/{self.room.id}/").json()["status"], "available")

    def create_agreement_request_only(self):
        today = timezone.localdate()
        return self.post_json(
            self.client,
            "/api/agreements/",
            {
                "tenant_assignment_id": self.assignment.id,
                "room_id": self.room.id,
                "start_date": str(today),
                "end_date": str(today + timedelta(days=60)),
                "monthly_rent": "5000.00",
                "deposit": "0.00",
                "action": "reserve",
            },
        )

    def test_zero_cost_completion_creates_no_expense(self):
        request_id = self.create_request(blocking=True).json()["id"]

        response = self.post_json(
            self.client,
            f"/api/maintenance-requests/{request_id}/complete/",
            {"actual_cost": "0.00"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Expense.objects.filter(maintenance_request_id=request_id).exists())

    def test_cross_manager_and_owner_mutations_are_forbidden(self):
        request_id = self.create_request(blocking=False).json()["id"]
        other_client = self.client_for(self.other_manager)
        owner_client = self.client_for(self.owner)

        self.assertEqual(
            other_client.get(f"/api/maintenance-requests/{request_id}/").status_code,
            404,
        )
        self.assertEqual(self.create_request(blocking=False, client=other_client).status_code, 404)
        self.assertEqual(self.create_request(blocking=False, client=owner_client).status_code, 403)
