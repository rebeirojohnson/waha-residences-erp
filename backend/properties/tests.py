from django.test import Client, TestCase

from accounts.models import AuditLog, User

from .models import Building, Room


class ScopedPropertyApiTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner",
            email="owner@example.test",
            phone_number="+971500000001",
            role=User.Role.OWNER,
            password="test-password",
        )
        self.manager_one = User.objects.create_user(
            username="manager-one",
            email="manager-one@example.test",
            phone_number="+971500000002",
            role=User.Role.MANAGER,
            password="test-password",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.manager_two = User.objects.create_user(
            username="manager-two",
            email="manager-two@example.test",
            phone_number="+971500000003",
            role=User.Role.MANAGER,
            password="test-password",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.building_one = Building.objects.create(
            code="WR-01",
            name="Waha One",
            address="Dubai, UAE",
            latitude="25.204849",
            longitude="55.270783",
            manager=self.manager_one,
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.building_two = Building.objects.create(
            code="WR-02",
            name="Waha Two",
            address="Dubai, UAE",
            latitude="25.197197",
            longitude="55.274376",
            manager=self.manager_two,
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.room_one = Room.objects.create(
            building=self.building_one,
            floor=1,
            number="101",
            created_by=self.owner,
            updated_by=self.owner,
        )
        self.room_two = Room.objects.create(
            building=self.building_two,
            floor=1,
            number="101",
            created_by=self.owner,
            updated_by=self.owner,
        )

    def authenticated_client(self, user):
        client = Client()
        client.force_login(user)
        return client

    def test_manager_only_sees_assigned_building_and_rooms(self):
        client = self.authenticated_client(self.manager_one)

        buildings = client.get("/api/buildings/").json()["results"]
        rooms = client.get("/api/rooms/").json()["results"]

        self.assertEqual([building["id"] for building in buildings], [self.building_one.id])
        self.assertEqual([room["id"] for room in rooms], [self.room_one.id])
        self.assertEqual(client.get(f"/api/buildings/{self.building_two.id}/").status_code, 404)
        self.assertEqual(client.get(f"/api/rooms/{self.room_two.id}/").status_code, 404)

    def test_owner_sees_all_buildings_and_rooms(self):
        client = self.authenticated_client(self.owner)

        self.assertEqual(client.get("/api/buildings/").json()["count"], 2)
        self.assertEqual(client.get("/api/rooms/").json()["count"], 2)

    def test_manager_cannot_reassign_building(self):
        client = self.authenticated_client(self.manager_one)
        response = client.patch(
            f"/api/buildings/{self.building_one.id}/assignment/",
            {"managerId": self.manager_two.id},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)

    def test_transfer_updates_already_logged_in_manager_access(self):
        old_manager_client = self.authenticated_client(self.manager_one)
        new_manager_client = self.authenticated_client(self.manager_two)
        owner_client = self.authenticated_client(self.owner)

        self.assertEqual(
            old_manager_client.get(f"/api/buildings/{self.building_one.id}/").status_code,
            200,
        )
        self.assertEqual(
            new_manager_client.get(f"/api/buildings/{self.building_one.id}/").status_code,
            404,
        )

        response = owner_client.patch(
            f"/api/buildings/{self.building_one.id}/assignment/",
            {"managerId": self.manager_two.id},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            old_manager_client.get(f"/api/buildings/{self.building_one.id}/").status_code,
            404,
        )
        self.assertEqual(
            new_manager_client.get(f"/api/buildings/{self.building_one.id}/").status_code,
            200,
        )
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.REASSIGN,
                table_name=Building._meta.db_table,
                record_id=self.building_one.id,
            ).exists()
        )

    def test_owner_cannot_assign_owner_as_manager(self):
        client = self.authenticated_client(self.owner)
        response = client.patch(
            f"/api/buildings/{self.building_one.id}/assignment/",
            {"managerId": self.owner.id},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 404)
