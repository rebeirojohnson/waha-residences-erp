import json
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.utils import timezone

from accounts.models import AuditLog, User
from properties.models import Building, Room

from .models import Agreement, AgreementRenewal, Tenant, TenantBuildingAssignment


class RentalLifecycleTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner-rentals",
            email="owner-rentals@example.test",
            phone_number="+971510000001",
            role=User.Role.OWNER,
            password="test-password",
        )
        self.manager_one = User.objects.create_user(
            username="rental-manager-one",
            email="rental-manager-one@example.test",
            phone_number="+971510000002",
            role=User.Role.MANAGER,
            password="test-password",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.manager_two = User.objects.create_user(
            username="rental-manager-two",
            email="rental-manager-two@example.test",
            phone_number="+971510000003",
            role=User.Role.MANAGER,
            password="test-password",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.building = Building.objects.create(
            code="RENT-01",
            name="Rental Test Building",
            address="Dubai, UAE",
            latitude="25.204849",
            longitude="55.270783",
            manager=self.manager_one,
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
        self.other_room = Room.objects.create(
            building=self.building,
            floor=1,
            number="102",
            created_by=self.owner,
            updated_by=self.owner,
        )

    def client_for(self, user):
        client = Client()
        client.force_login(user)
        return client

    def post_json(self, client, path, payload):
        return client.post(path, json.dumps(payload), content_type="application/json")

    def create_and_assign_tenant(self, client):
        tenant_response = self.post_json(
            client,
            "/api/tenants/",
            {
                "first_name": "Demo",
                "last_name": "Tenant",
                "email": "tenant@example.test",
                "phone_number": "+971520000001",
                "identity_type": "emirates_id",
                "identity_number": "784-0000-0000000-1",
            },
        )
        self.assertEqual(tenant_response.status_code, 201)
        tenant = tenant_response.json()
        assignment_response = self.post_json(
            client,
            f"/api/tenants/{tenant['id']}/assign/",
            {"buildingId": self.building.id},
        )
        self.assertEqual(assignment_response.status_code, 201)
        return tenant, assignment_response.json()

    def create_reservation(self, client, assignment_id, room_id=None):
        today = timezone.localdate()
        return self.post_json(
            client,
            "/api/agreements/",
            {
                "tenant_assignment_id": assignment_id,
                "room_id": room_id or self.room.id,
                "start_date": str(today),
                "end_date": str(today + timedelta(days=90)),
                "monthly_rent": "5000.00",
                "deposit": "1000.00",
                "action": "reserve",
            },
        )

    def test_complete_reservation_checkin_renewal_checkout_and_exit(self):
        client = self.client_for(self.manager_one)
        tenant, assignment = self.create_and_assign_tenant(client)

        reservation_response = self.create_reservation(client, assignment["id"])
        self.assertEqual(reservation_response.status_code, 201)
        agreement = reservation_response.json()
        self.assertEqual(agreement["status"], Agreement.Status.RESERVED)
        self.assertEqual(client.get(f"/api/rooms/{self.room.id}/").json()["status"], "reserved")

        second_response = self.create_reservation(client, assignment["id"])
        self.assertEqual(second_response.status_code, 409)

        checkin_response = self.post_json(
            client,
            f"/api/agreements/{agreement['id']}/check-in/",
            {},
        )
        self.assertEqual(checkin_response.status_code, 200)
        self.assertEqual(checkin_response.json()["status"], Agreement.Status.ACTIVE)
        self.assertEqual(client.get(f"/api/rooms/{self.room.id}/").json()["status"], "occupied")

        old_end = timezone.localdate() + timedelta(days=90)
        new_end = old_end + timedelta(days=30)
        renewal_response = self.post_json(
            client,
            f"/api/agreements/{agreement['id']}/renew/",
            {"new_end_date": str(new_end)},
        )
        self.assertEqual(renewal_response.status_code, 200)
        self.assertEqual(renewal_response.json()["end_date"], str(new_end))
        self.assertTrue(
            AgreementRenewal.objects.filter(
                agreement_id=agreement["id"],
                previous_end_date=old_end,
                new_end_date=new_end,
            ).exists()
        )

        checkout_response = self.post_json(
            client,
            f"/api/agreements/{agreement['id']}/checkout/",
            {},
        )
        self.assertEqual(checkout_response.status_code, 200)
        self.assertEqual(checkout_response.json()["status"], Agreement.Status.CHECKED_OUT)
        self.assertEqual(client.get(f"/api/rooms/{self.room.id}/").json()["status"], "available")

        exit_response = self.post_json(
            client,
            f"/api/tenant-assignments/{assignment['id']}/exit/",
            {},
        )
        self.assertEqual(exit_response.status_code, 200)
        assignment_record = TenantBuildingAssignment.objects.get(pk=assignment["id"])
        self.assertEqual(assignment_record.assigned_by_manager, self.manager_one)
        self.assertEqual(assignment_record.exited_by_manager, self.manager_one)
        self.assertTrue(AuditLog.objects.filter(actor=self.manager_one).exists())

    def test_cancelled_reservation_releases_room(self):
        client = self.client_for(self.manager_one)
        _, assignment = self.create_and_assign_tenant(client)
        agreement = self.create_reservation(client, assignment["id"]).json()

        response = self.post_json(
            client,
            f"/api/agreements/{agreement['id']}/cancel/",
            {},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], Agreement.Status.CANCELLED)
        self.assertEqual(client.get(f"/api/rooms/{self.room.id}/").json()["status"], "available")

    def test_owner_can_read_but_cannot_mutate_rentals(self):
        owner_client = self.client_for(self.owner)

        self.assertEqual(owner_client.get("/api/tenants/").status_code, 200)
        response = self.post_json(
            owner_client,
            "/api/tenants/",
            {
                "first_name": "Blocked",
                "last_name": "Owner",
                "phone_number": "+971520000099",
                "identity_type": "passport",
                "identity_number": "BLOCKED-OWNER",
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_cross_manager_access_stops_and_starts_after_building_transfer(self):
        manager_one_client = self.client_for(self.manager_one)
        manager_two_client = self.client_for(self.manager_two)
        tenant, assignment = self.create_and_assign_tenant(manager_one_client)
        agreement = self.create_reservation(manager_one_client, assignment["id"]).json()

        self.assertEqual(
            manager_two_client.get(f"/api/agreements/{agreement['id']}/").status_code,
            404,
        )
        self.assertEqual(manager_two_client.get(f"/api/tenants/{tenant['id']}/").status_code, 404)

        self.building.manager = self.manager_two
        self.building.updated_by = self.owner
        self.building.save(update_fields=("manager", "updated_by", "updated_at"))

        self.assertEqual(
            manager_one_client.get(f"/api/agreements/{agreement['id']}/").status_code,
            404,
        )
        self.assertEqual(
            manager_two_client.get(f"/api/agreements/{agreement['id']}/").status_code,
            200,
        )
        self.assertEqual(manager_two_client.get(f"/api/tenants/{tenant['id']}/").status_code, 200)

    def test_database_rejects_second_live_agreement_for_room(self):
        tenant = Tenant.objects.create(
            first_name="Constraint",
            last_name="Tenant",
            phone_number="+971520000002",
            identity_type=Tenant.IdentityType.PASSPORT,
            identity_number="CONSTRAINT-PASSPORT",
            created_by=self.manager_one,
            updated_by=self.manager_one,
        )
        assignment = TenantBuildingAssignment.objects.create(
            tenant=tenant,
            building=self.building,
            assigned_by_manager=self.manager_one,
            created_by=self.manager_one,
            updated_by=self.manager_one,
        )
        today = timezone.localdate()
        agreement_data = {
            "tenant_assignment": assignment,
            "room": self.room,
            "status": Agreement.Status.RESERVED,
            "start_date": today,
            "end_date": today + timedelta(days=30),
            "monthly_rent": "1000.00",
            "deposit": "0.00",
            "created_by": self.manager_one,
            "updated_by": self.manager_one,
        }
        Agreement.objects.create(**agreement_data)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Agreement.objects.create(**agreement_data)
