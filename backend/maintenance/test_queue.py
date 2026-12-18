from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient, APITestCase

from accounts.models import User
from finance.models import Expense, ExpenseCategory
from properties.models import Building, Room


class PropertyQueueTests(APITestCase):
    queue = "/api/maintenance-requests/"

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            username="owner", role="owner", email="owner@example.test", phone_number="+971540000001",
        )
        audit = {"created_by": cls.owner, "updated_by": cls.owner}
        cls.manager, cls.other = [
            User.objects.create_user(
                username=f"manager{i}", role="manager", email=f"manager{i}@example.test",
                phone_number=f"+97154000000{i}", **audit,
            ) for i in (2, 3)
        ]
        cls.building = Building.objects.create(
            code="Q-01", name="Queue", manager=cls.manager, latitude="25", longitude="55",
            address="Dubai", **audit,
        )
        cls.room = Room.objects.create(building=cls.building, floor=2, number="205", **audit)
        ExpenseCategory.objects.create(code="MAINTENANCE", name="Maintenance", is_active=True, **audit)

    def setUp(self):
        self.client.force_login(self.manager)

    def create_request(self, **overrides):
        data = {"room_id": self.room.id, "priority": "high", "description": "Inspect pipes"}
        response = self.client.post(self.queue, {**data, **overrides}, format="json")
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def test_combined_queue_filters_and_pagination(self):
        urgent = self.create_request(priority="urgent", blocks_room=True)
        self.create_request(priority="low")
        self.create_request()
        self.client.post(f"{self.queue}{urgent['id']}/start/", {}, format="json")
        filters = {
            "building": self.building.id, "room": self.room.id, "important": "true",
            "unresolved": "true", "blocking": "true", "search": self.room.number,
        }
        results = self.client.get(self.queue, filters).json()["results"]
        self.assertEqual([r["id"] for r in results], [urgent["id"]])
        self.assertEqual(results[0]["status"], "in_progress")
        self.assertEqual(self.client.get(self.queue, {"important": "false"}).json()["count"], 1)
        second = self.client.get(self.queue, {"important": "true", "page_size": 1, "page": 2})
        self.assertEqual(second.json()["results"][0]["id"], urgent["id"])
        with CaptureQueriesContext(connection) as one:
            self.client.get(self.queue, {"page_size": 1})
        with CaptureQueriesContext(connection) as many:
            self.client.get(self.queue)
        self.assertEqual(len(one), len(many))

    def test_long_description_posts_one_bounded_expense(self):
        description = "x" * 1000
        repair = self.create_request(description=description, blocks_room=True)
        url = f"{self.queue}{repair['id']}/complete/"
        for _ in range(2):
            response = self.client.post(url, {"actual_cost": "12.34"}, format="json")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["description"], description)
            expense = Expense.objects.get(maintenance_request_id=repair["id"])
            self.assertEqual(response.json()["expense_id"], expense.id)
            self.assertLessEqual(len(expense.description), 500)
            self.assertIn(repair["request_reference"], expense.description)
        self.assertEqual(self.client.get(self.queue, {"unresolved": "true"}).json()["count"], 0)
        self.assertEqual(self.client.get(f"/api/rooms/{self.room.id}/").json()["status"], "available")

    def test_invalid_filters_and_untrusted_building(self):
        for url in (
            "/api/rooms/?building=no", "/api/rooms/?floor=201", "/api/buildings/?manager=x",
            f"{self.queue}?room=-1", f"{self.queue}?important=maybe", f"{self.queue}?blocking=2",
            f"{self.queue}?unresolved=all", f"{self.queue}?building=99999999999999999999",
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 400)
        response = self.client.post(self.queue, {
            "room_id": self.room.id, "building_id": self.building.id + 1,
            "priority": "high", "description": "Wrong building",
        }, format="json")
        self.assertEqual(response.status_code, 400)

    def test_transfer_rechecks_manager_and_invalidates_old_scope(self):
        repair = self.create_request()
        url = f"/api/buildings/{self.building.id}/assignment/"
        owner = APIClient()
        owner.force_login(self.owner)
        self.assertEqual(owner.patch(url, {"managerId": "bad"}, format="json").status_code, 400)
        payload = {"managerId": self.other.id, "previousManagerId": self.manager.id}
        self.assertEqual(owner.patch(url, payload, format="json").status_code, 200)
        self.assertEqual(owner.patch(url, payload, format="json").status_code, 409)
        self.assertEqual(self.client.get(self.queue).json()["count"], 0)
        self.assertEqual(self.client.post(f"{self.queue}{repair['id']}/start/").status_code, 404)
        self.assertEqual(owner.get("/api/buildings/", {"manager": self.other.id}).json()["count"], 1)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.queue).json()["count"], 1)
        self.building.soft_delete(actor=self.owner)
        self.assertEqual(self.client.get(self.queue).json()["count"], 0)
        self.assertEqual(self.client.get(f"/api/rooms/{self.room.id}/").status_code, 404)
