from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase
from django.utils import timezone

from accounts.models import User
from finance.models import Expense, ExpenseCategory, Payment, RentCharge
from maintenance.models import MaintenanceRequest
from properties.models import Building, Room
from rentals.models import Agreement, Tenant, TenantBuildingAssignment


class ReportingApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = cls.user("report-owner", User.Role.OWNER, "+971500001001")
        cls.manager_one = cls.user(
            "report-manager-one", User.Role.MANAGER, "+971500001002"
        )
        cls.manager_two = cls.user(
            "report-manager-two", User.Role.MANAGER, "+971500001003"
        )
        cls.building_one = cls.building("RPT-1", cls.manager_one)
        cls.building_two = cls.building("RPT-2", cls.manager_two)

        rooms_one = [cls.room(cls.building_one, str(number)) for number in range(1, 5)]
        rooms_two = [cls.room(cls.building_two, str(number)) for number in range(1, 3)]
        active = cls.agreement(rooms_one[0], Agreement.Status.ACTIVE, cls.manager_one)
        cls.agreement(rooms_one[1], Agreement.Status.RESERVED, cls.manager_one)
        cls.agreement(rooms_two[0], Agreement.Status.ACTIVE, cls.manager_two)
        MaintenanceRequest.objects.create(
            room=rooms_one[2],
            description="Blocked room repair",
            priority=MaintenanceRequest.Priority.URGENT,
            blocks_room=True,
            created_by=cls.manager_one,
            updated_by=cls.manager_one,
        )

        today = timezone.localdate()
        charge = RentCharge.objects.create(
            agreement=active,
            due_date=today,
            amount=Decimal("1000.00"),
            created_by=cls.manager_one,
            updated_by=cls.manager_one,
        )
        Payment.objects.create(
            rent_charge=charge,
            payment_date=today,
            amount=Decimal("400.00"),
            payment_method=Payment.Method.CARD,
            request_key=uuid4(),
            received_by_manager=cls.manager_one,
            created_by=cls.manager_one,
            updated_by=cls.manager_one,
        )
        category = ExpenseCategory.objects.create(
            code="REPORTING",
            name="Reporting test",
            created_by=cls.owner,
            updated_by=cls.owner,
        )
        Expense.objects.create(
            building=cls.building_one,
            category=category,
            expense_date=today,
            amount=Decimal("100.00"),
            description="Monthly operating expense",
            recorded_by_manager=cls.manager_one,
            created_by=cls.manager_one,
            updated_by=cls.manager_one,
        )
        Expense.objects.create(
            building=cls.building_two,
            category=category,
            expense_date=today,
            amount=Decimal("6000.00"),
            description="Other manager major expense",
            recorded_by_manager=cls.manager_two,
            created_by=cls.manager_two,
            updated_by=cls.manager_two,
        )

    @classmethod
    def user(cls, username, role, phone):
        return User.objects.create_user(
            username=username,
            email=f"{username}@example.test",
            phone_number=phone,
            role=role,
            password="test-password",
        )

    @classmethod
    def building(cls, code, manager):
        return Building.objects.create(
            code=code,
            name=f"Building {code}",
            address="Dubai, UAE",
            latitude=Decimal("25.204849"),
            longitude=Decimal("55.270783"),
            manager=manager,
            created_by=cls.owner,
            updated_by=cls.owner,
        )

    @classmethod
    def room(cls, building, number):
        return Room.objects.create(
            building=building,
            floor=1,
            number=number,
            created_by=cls.owner,
            updated_by=cls.owner,
        )

    @classmethod
    def agreement(cls, room, status, manager):
        tenant = Tenant.objects.create(
            first_name="Report",
            last_name=f"Tenant {room.building.code} {room.number}",
            phone_number=f"+9715{room.building_id:04d}{room.id:04d}",
            identity_type=Tenant.IdentityType.PASSPORT,
            identity_number=f"REPORT-{room.id}",
            created_by=manager,
            updated_by=manager,
        )
        assignment = TenantBuildingAssignment.objects.create(
            tenant=tenant,
            building=room.building,
            assigned_by_manager=manager,
            created_by=manager,
            updated_by=manager,
        )
        today = timezone.localdate()
        values = {
            "tenant_assignment": assignment,
            "room": room,
            "status": status,
            "start_date": today,
            "end_date": today + timedelta(days=20),
            "monthly_rent": Decimal("1000.00"),
            "created_by": manager,
            "updated_by": manager,
        }
        if status == Agreement.Status.ACTIVE:
            values.update(actual_start_date=today, checked_in_by_manager=manager)
        return Agreement.objects.create(**values)

    def login(self, user):
        self.client.force_login(user)

    def test_manager_reports_and_alerts_only_include_current_buildings(self):
        self.login(self.manager_one)
        dashboard = self.client.get("/api/reporting/dashboard/")
        buildings = self.client.get("/api/reporting/buildings/")
        alerts = self.client.get("/api/reporting/alerts/")

        self.assertEqual(dashboard.status_code, 200)
        self.assertEqual(dashboard.json()["totalRooms"], 4)
        self.assertEqual(dashboard.json()["occupied"], 1)
        self.assertEqual(dashboard.json()["reserved"], 1)
        self.assertEqual(dashboard.json()["underMaintenance"], 1)
        self.assertEqual(dashboard.json()["available"], 1)
        self.assertEqual(
            [row["id"] for row in buildings.json()["buildings"]],
            [self.building_one.id],
        )
        self.assertEqual(alerts.status_code, 200)
        self.assertEqual(alerts.json()["majorExpenses"]["count"], 0)
        for section in alerts.json().values():
            if isinstance(section, dict) and "items" in section:
                self.assertTrue(
                    all(
                        item["buildingId"] == self.building_one.id
                        for item in section["items"]
                    )
                )

        self.building_one.manager = self.manager_two
        self.building_one.updated_by = self.owner
        self.building_one.save(update_fields=("manager", "updated_by", "updated_at"))
        self.assertEqual(
            self.client.get("/api/reporting/dashboard/").json()["totalRooms"], 0
        )

    def test_owner_dashboard_reconciles_to_building_comparison(self):
        self.login(self.owner)
        dashboard = self.client.get("/api/reporting/dashboard/").json()
        response = self.client.get("/api/reporting/buildings/")
        self.assertEqual(response.status_code, 200)
        rows = response.json()["buildings"]
        self.assertEqual(response.json()['totals']['currentOutstanding'], '600.00')
        self.assertEqual(len(response.json()['managers']), 2)
        self.assertEqual(sum(item['totalRooms'] for item in response.json()['managers']), 6)
        self.assertEqual({row["id"] for row in rows}, {self.building_one.id, self.building_two.id})

        integer_fields = (
            "totalRooms",
            "occupied",
            "available",
            "reserved",
            "underMaintenance",
        )
        money_fields = (
            "expectedRent",
            "collections",
            "currentOutstanding",
            "overdue",
            "expenses",
            "estimatedCashOperatingProfit",
        )
        for field in integer_fields:
            self.assertEqual(dashboard[field], sum(row[field] for row in rows))
        for field in money_fields:
            self.assertEqual(
                Decimal(dashboard[field]), sum(Decimal(row[field]) for row in rows)
            )
        expected_occupancy = round(
            dashboard["occupied"] * 100 / dashboard["totalRooms"], 2
        )
        self.assertEqual(dashboard["occupancyPercent"], expected_occupancy)
        self.assertEqual(
            Decimal(dashboard["estimatedCashOperatingProfit"]),
            Decimal(dashboard["collections"]) - Decimal(dashboard["expenses"]),
        )

    def test_dashboard_building_filter_cannot_escape_manager_scope(self):
        self.login(self.manager_one)
        response = self.client.get(
            f"/api/reporting/dashboard/?building={self.building_two.id}"
        )
        self.assertEqual(response.status_code, 404)

        self.login(self.owner)
        response = self.client.get(
            f"/api/reporting/dashboard/?building={self.building_two.id}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["totalRooms"], 2)

    def test_invalid_month_is_rejected(self):
        self.login(self.owner)
        self.assertEqual(self.client.get('/api/reporting/dashboard/?building=abc').status_code, 400)
        self.assertEqual(self.client.get('/api/reporting/dashboard/?month=9999-12').status_code, 400)
        response = self.client.get("/api/reporting/dashboard/?month=2026-1")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["month"], "Use YYYY-MM.")
