from datetime import date
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import Count, F, Sum
from django.test import TestCase, override_settings

from accounts.models import User
from finance.models import DepositTransaction, Expense, ExpenseCategory, Payment, RentCharge
from maintenance.models import MaintenanceRequest
from properties.models import Building, Room
from rentals.management.commands import seed_demo
from rentals.models import Agreement, AgreementRenewal, Tenant, TenantBuildingAssignment


def seed(day):
    with patch.dict("os.environ", DEMO_OWNER_PASSWORD=uuid4().hex, DEMO_MANAGER_PASSWORD=uuid4().hex), \
            patch.object(seed_demo.timezone, "localdate", return_value=day):
        call_command("seed_demo", "--confirm", stdout=StringIO())


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DemoSeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed(date(2028, 2, 29))

    def test_portfolio(self):
        self.assertEqual(User.objects.count(), 4)
        self.assertEqual(ExpenseCategory.objects.count(), 6)
        buildings = Building.objects.filter(operational_status="active").annotate(
            capacity=Count("rooms__number", distinct=True),
        ).order_by("code")
        self.assertEqual(list(buildings.values_list("code", "capacity")), [
            (f"WAHA-{i:02}", 650) for i in range(1, 10)
        ])
        for manager in ("aisha", "bilal", "celine"):
            self.assertEqual(buildings.filter(manager__username=f"{manager}@waha.demo").count(), 3)
        self.assertEqual(Room.objects.count(), 5850)
        self.assertEqual(Tenant.objects.count(), 4808)
        self.assertEqual(AgreementRenewal.objects.count(), 230)
        self.assertEqual(DepositTransaction.objects.count(), 4668)
        self.assertEqual(Expense.objects.count(), 49)
        active = Agreement.objects.filter(status="active")
        self.assertEqual(list(active.values("room__building__code").annotate(n=Count("pk")).order_by(
            "room__building__code").values_list("n", flat=True)), [600, 560, 520, 480, 580, 540, 500, 460, 340])
        self.assertTrue(active.filter(end_date__lt=date(2028, 2, 29)).exists())
        self.assertEqual(Agreement.objects.filter(status="checked_out").count(), 46)
        holds = Agreement.objects.filter(status="reserved")
        self.assertEqual(holds.count(), 181)
        self.assertFalse(RentCharge.objects.filter(agreement__in=holds).exists())
        self.assertFalse(Agreement.objects.exclude(room__building=F("tenant_assignment__building")).exists())
        blocked = MaintenanceRequest.objects.filter(blocks_room=True).exclude(status="completed")
        self.assertEqual(blocked.count(), 91)
        self.assertFalse(blocked.filter(room__agreements__status__in=["active", "reserved"]).exists())
        self.assertEqual(Expense.objects.filter(maintenance_request__isnull=False).count(), 28)
        self.assertFalse(Payment.objects.filter(rent_charge__cancelled_at__isnull=False).exists())
        self.assertFalse(Payment.objects.filter(amount__gt=F("rent_charge__amount")).exists())
        self.assertTrue(Payment.objects.filter(
            rent_charge__agreement__status="checked_out", amount=F("rent_charge__amount") - 500,
        ).exists())
        debt = RentCharge.objects.filter(
            due_date__lt=date(2028, 2, 29), cancelled_at=None,
        ).values("agreement__room__building__code").annotate(
            balance=Sum("amount") - Sum("payments__amount"),
        ).order_by("-balance")
        self.assertEqual(debt[0]["agreement__room__building__code"], "WAHA-09")

    def test_rerun_preserves_edits_and_history_across_months(self):
        models = (User, Building, Room, Tenant, TenantBuildingAssignment, Agreement, AgreementRenewal,
                  RentCharge, Payment, DepositTransaction, MaintenanceRequest, Expense, ExpenseCategory)
        counts = [model.all_objects.count() for model in models]
        user = User.objects.get(username="aisha@waha.demo")
        user.set_password(uuid4().hex)
        user.save()
        Building.objects.filter(code="WAHA-04").update(manager=user, operational_status="shutdown")
        Tenant.objects.filter(tenant_reference="TEN-DEMO-001").update(first_name="Edited")
        Room.objects.get(building__code="WAHA-01", number="201").soft_delete(actor=user)
        paid = Payment.objects.get(payment_reference="PAY-DEMO-FULL")
        seed(date(2029, 1, 1))
        self.assertEqual([model.all_objects.count() for model in models], counts)
        self.assertEqual(User.objects.get(pk=user.pk).password, user.password)
        self.assertTrue(Building.objects.filter(code="WAHA-04", manager=user, operational_status="shutdown").exists())
        self.assertFalse(Room.objects.filter(building__code="WAHA-01", number="201").exists())
        self.assertEqual(Tenant.objects.get(tenant_reference="TEN-DEMO-001").first_name, "Edited")
        self.assertEqual(Payment.objects.get(pk=paid.pk).payment_date, date(2028, 2, 29))


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DemoUpgradeTests(TestCase):
    def test_upgrade_original_four_buildings(self):
        with patch.object(seed_demo, "PORTFOLIO", seed_demo.PORTFOLIO[:3]), \
                patch.object(seed_demo, "ROOM_NUMBERS", seed_demo.WALKTHROUGH), \
                patch.object(seed_demo.Command, "populate"):
            seed(date(2025, 12, 31))
        owner = User.objects.get(role="owner")
        annex = Building.objects.create(
            code="WAHA-04", name="Creek Annex", address="Al Jaddaf, Dubai, UAE",
            latitude="25.224174", longitude="55.329582", operational_status="shutdown",
            manager=User.objects.get(username="celine@waha.demo"), created_by=owner, updated_by=owner,
        )
        room = Room.objects.create(building=annex, number="101", floor=1, created_by=owner, updated_by=owner)
        self.assertEqual(Room.objects.count(), 13)
        old_renewal = AgreementRenewal.objects.get()
        with patch.object(seed_demo.Command, "populate") as populate:
            seed(date(2026, 2, 1))
        self.assertEqual(sum(len(call.args[1]) for call in populate.call_args_list), 5837)
        self.assertEqual(Room.objects.count(), 5850)
        self.assertTrue(Room.objects.filter(pk=room.pk, building__operational_status="active").exists())
        self.assertEqual(AgreementRenewal.objects.get().new_end_date, old_renewal.new_end_date)
        self.assertEqual(TenantBuildingAssignment.objects.count(), 6)

    def test_identity_collision_rolls_back_instead_of_resetting_password(self):
        unrelated = User.objects.create(
            username="bilal@waha.demo", email="other@example.test", phone_number="+971501234567",
            role="owner", password=uuid4().hex,
        )
        with self.assertRaises(CommandError):
            seed(date(2026, 2, 1))
        self.assertEqual(User.all_objects.count(), 1)
        self.assertEqual(User.objects.get().password, unrelated.password)
        self.assertFalse(Building.objects.exists())

    def test_foreign_building_code_is_not_adopted(self):
        unrelated = User.objects.create(
            username="other", email="other@example.test", phone_number="+971501234567", role="manager",
        )
        Building.objects.create(
            code="WAHA-01", name="Other", address="Other", latitude=0, longitude=0,
            manager=unrelated, created_by=unrelated, updated_by=unrelated,
        )
        with self.assertRaises(CommandError):
            seed(date(2026, 2, 1))
        self.assertEqual(Building.objects.get().name, "Other")
        self.assertFalse(Room.objects.exists())
