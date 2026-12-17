import calendar
import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from finance.models import DepositTransaction, Expense, ExpenseCategory, Payment, RentCharge
from maintenance.models import MaintenanceRequest
from properties.models import Building, Room
from rentals.models import Agreement, AgreementRenewal, Tenant, TenantBuildingAssignment


def aware(day, hour=9):
    return timezone.make_aware(datetime.combine(day, time(hour=hour)))


def month_shift(day, offset):
    index = day.month - 1 + offset
    year = day.year + index // 12
    month = index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


class Command(BaseCommand):
    help = "Create or refresh the repeatable Waha assessment demonstration dataset."

    def add_arguments(self, parser):
        parser.add_argument("--confirm", action="store_true")

    def handle(self, *args, **options):
        if not options["confirm"]:
            raise CommandError("Demo seeding writes business data. Re-run with --confirm.")
        owner_password = os.getenv("DEMO_OWNER_PASSWORD", "")
        manager_password = os.getenv("DEMO_MANAGER_PASSWORD", "")
        if len(owner_password) < 12 or len(manager_password) < 12:
            raise CommandError(
                "Set DEMO_OWNER_PASSWORD and DEMO_MANAGER_PASSWORD to at least 12 characters."
            )
        if owner_password == manager_password:
            raise CommandError("Owner and manager demo passwords must be different.")

        with transaction.atomic():
            records = self.seed(owner_password, manager_password)

        self.stdout.write(self.style.SUCCESS("Demo dataset is ready."))
        self.stdout.write("Owner: owner@waha.demo (Omar Al Waha)")
        self.stdout.write("Managers: aisha@waha.demo, bilal@waha.demo, celine@waha.demo")
        self.stdout.write(
            "Created/updated: " + ", ".join(f"{key}={value}" for key, value in records.items())
        )

    def user(self, *, username, email, phone, first, last, role, password, creator=None):
        user, _ = User.all_objects.update_or_create(
            username=username,
            defaults={
                "email": email,
                "phone_number": phone,
                "first_name": first,
                "last_name": last,
                "role": role,
                "is_active": True,
                "is_staff": role == User.Role.OWNER,
                "deleted_at": None,
                "deleted_by": None,
                "created_by": creator,
                "updated_by": creator,
            },
        )
        user.set_password(password)
        if creator is None:
            user.created_by = user
            user.updated_by = user
        user.save()
        return user

    def seed(self, owner_password, manager_password):
        today = timezone.localdate()
        month_start = today.replace(day=1)
        prior_month = month_shift(month_start, -1)
        next_month = month_shift(month_start, 1)

        owner = self.user(
            username="owner@waha.demo", email="owner@waha.demo", phone="+971550100001",
            first="Omar", last="Al Waha", role=User.Role.OWNER, password=owner_password,
        )
        aisha = self.user(
            username="aisha@waha.demo", email="aisha@waha.demo", phone="+971550100002",
            first="Aisha", last="Rahman", role=User.Role.MANAGER, password=manager_password,
            creator=owner,
        )
        bilal = self.user(
            username="bilal@waha.demo", email="bilal@waha.demo", phone="+971550100003",
            first="Bilal", last="Khan", role=User.Role.MANAGER, password=manager_password,
            creator=owner,
        )
        celine = self.user(
            username="celine@waha.demo", email="celine@waha.demo", phone="+971550100004",
            first="Celine", last="Joseph", role=User.Role.MANAGER, password=manager_password,
            creator=owner,
        )

        def building(code, name, address, latitude, longitude, manager, status="active"):
            value, _ = Building.all_objects.update_or_create(
                code=code,
                defaults={
                    "name": name, "address": address, "latitude": latitude,
                    "longitude": longitude, "operational_status": status, "manager": manager,
                    "created_by": owner, "updated_by": owner, "deleted_at": None, "deleted_by": None,
                },
            )
            return value

        oasis = building("WAHA-01", "Oasis Court", "Al Barsha, Dubai, UAE", "25.113469", "55.200462", aisha)
        palms = building("WAHA-02", "Palm Terrace", "Al Nahda, Dubai, UAE", "25.289563", "55.372145", bilal)
        dunes = building("WAHA-03", "Dunes Residence", "Jumeirah Village Circle, Dubai, UAE", "25.055420", "55.209122", celine)
        archive = building("WAHA-04", "Creek Annex", "Al Jaddaf, Dubai, UAE", "25.224174", "55.329582", celine, "shutdown")

        def room(building_value, floor, number):
            value, _ = Room.all_objects.update_or_create(
                building=building_value, number=number,
                defaults={"floor": floor, "created_by": owner, "updated_by": owner, "deleted_at": None, "deleted_by": None},
            )
            return value

        rooms = {
            key: room(*args)
            for key, args in {
                "o101": (oasis, 1, "101"), "o102": (oasis, 1, "102"),
                "o201": (oasis, 2, "201"), "o202": (oasis, 2, "202"),
                "p101": (palms, 1, "101"), "p102": (palms, 1, "102"),
                "p201": (palms, 2, "201"), "p202": (palms, 2, "202"),
                "d101": (dunes, 1, "101"), "d102": (dunes, 1, "102"),
                "d201": (dunes, 2, "201"), "d202": (dunes, 2, "202"),
                "x101": (archive, 1, "101"),
            }.items()
        }

        categories = {}
        for code, name in [
            ("MAINTENANCE", "Maintenance"), ("UTILITIES", "Utilities"),
            ("CLEANING", "Cleaning"), ("SECURITY", "Security"),
            ("ADMINISTRATION", "Administration"), ("OTHER", "Other"),
        ]:
            categories[code], _ = ExpenseCategory.all_objects.update_or_create(
                code=code,
                defaults={"name": name, "description": f"{name} operating costs", "is_active": True, "created_by": owner, "updated_by": owner, "deleted_at": None, "deleted_by": None},
            )

        tenant_specs = [
            ("TEN-DEMO-001", "Nadia", "Hassan", "+971551000001", "784-1988-1000001-1"),
            ("TEN-DEMO-002", "Ravi", "Menon", "+971551000002", "784-1990-1000002-2"),
            ("TEN-DEMO-003", "Sara", "Ahmed", "+971551000003", "784-1994-1000003-3"),
            ("TEN-DEMO-004", "Daniel", "George", "+971551000004", "P-DEMO-0004"),
            ("TEN-DEMO-005", "Maya", "Thomas", "+971551000005", "P-DEMO-0005"),
            ("TEN-DEMO-006", "Imran", "Ali", "+971551000006", "P-DEMO-0006"),
        ]
        tenants = {}
        for reference, first, last, phone, identity in tenant_specs:
            identity_type = Tenant.IdentityType.EMIRATES_ID if identity.startswith("784") else Tenant.IdentityType.PASSPORT
            tenants[reference], _ = Tenant.all_objects.update_or_create(
                tenant_reference=reference,
                defaults={"first_name": first, "last_name": last, "email": f"{first.lower()}@example.test", "phone_number": phone, "identity_type": identity_type, "identity_number": identity, "created_by": owner, "updated_by": owner, "deleted_at": None, "deleted_by": None},
            )

        def assignment(reference, tenant, building_value, manager, started, ended=None, exited_by=None):
            value, _ = TenantBuildingAssignment.all_objects.update_or_create(
                tenant=tenant, building=building_value, started_at=started,
                defaults={"assigned_by_manager": manager, "ended_at": ended, "exited_by_manager": exited_by, "created_by": manager, "updated_by": manager, "deleted_at": None, "deleted_by": None},
            )
            return value

        assignments = {
            "nadia": assignment("ASG-1", tenants["TEN-DEMO-001"], oasis, aisha, aware(prior_month)),
            "ravi": assignment("ASG-2", tenants["TEN-DEMO-002"], oasis, aisha, aware(today - timedelta(days=5))),
            "sara": assignment("ASG-3", tenants["TEN-DEMO-003"], palms, bilal, aware(prior_month)),
            "daniel": assignment("ASG-4", tenants["TEN-DEMO-004"], palms, bilal, aware(prior_month - timedelta(days=180))),
            "maya": assignment("ASG-5", tenants["TEN-DEMO-005"], dunes, celine, aware(prior_month)),
        }
        movement_tenant = tenants["TEN-DEMO-005"]
        old_movement = TenantBuildingAssignment.all_objects.filter(tenant=movement_tenant, building=oasis).first()
        if not old_movement:
            assignment("ASG-HISTORY", movement_tenant, oasis, aisha, aware(prior_month - timedelta(days=365)), aware(prior_month - timedelta(days=30)), aisha)

        def agreement(reference, assignment_value, room_value, status, start, end, manager, actual_start=None, actual_end=None):
            now = timezone.now()
            defaults = {
                "tenant_assignment": assignment_value, "room": room_value, "status": status,
                "start_date": start, "end_date": end, "actual_start_date": actual_start,
                "actual_end_date": actual_end, "monthly_rent": Decimal("5000.00"),
                "deposit": Decimal("1000.00"), "checked_in_by_manager": manager if actual_start else None,
                "cancelled_by_manager": manager if status == Agreement.Status.CANCELLED else None,
                "checked_out_by_manager": manager if status == Agreement.Status.CHECKED_OUT else None,
                "cancelled_at": now if status == Agreement.Status.CANCELLED else None,
                "checked_out_at": now if status == Agreement.Status.CHECKED_OUT else None,
                "created_by": manager, "updated_by": manager, "deleted_at": None, "deleted_by": None,
            }
            value, _ = Agreement.all_objects.update_or_create(agreement_reference=reference, defaults=defaults)
            return value

        agreements = {
            "nadia": agreement("AGR-DEMO-ACTIVE", assignments["nadia"], rooms["o101"], Agreement.Status.ACTIVE, prior_month, month_shift(month_start, 5), aisha, prior_month),
            "ravi": agreement("AGR-DEMO-RESERVED", assignments["ravi"], rooms["o102"], Agreement.Status.RESERVED, next_month, month_shift(next_month, 5), aisha),
            "sara": agreement("AGR-DEMO-EXPIRING", assignments["sara"], rooms["p101"], Agreement.Status.ACTIVE, prior_month, today + timedelta(days=20), bilal, prior_month),
            "daniel": agreement("AGR-DEMO-CHECKEDOUT", assignments["daniel"], rooms["p102"], Agreement.Status.CHECKED_OUT, prior_month - timedelta(days=180), prior_month, bilal, prior_month - timedelta(days=180), prior_month + timedelta(days=10)),
            "maya": agreement("AGR-DEMO-RENEWED", assignments["maya"], rooms["d101"], Agreement.Status.ACTIVE, prior_month, month_shift(month_start, 8), celine, prior_month),
        }
        AgreementRenewal.all_objects.update_or_create(
            agreement=agreements["maya"], new_end_date=month_shift(month_start, 8),
            defaults={"previous_end_date": month_shift(month_start, 5), "monthly_rent": agreements["maya"].monthly_rent, "renewed_by_manager": celine, "renewed_at": timezone.now(), "created_by": celine, "updated_by": celine, "deleted_at": None, "deleted_by": None},
        )

        def charge(reference, agreement_value, due, amount="5000.00", cancelled=False, manager=None):
            value, _ = RentCharge.all_objects.update_or_create(
                agreement=agreement_value, due_date=due,
                defaults={"charge_reference": reference, "amount": Decimal(amount), "cancelled_at": timezone.now() if cancelled else None, "cancelled_by_manager": manager if cancelled else None, "cancellation_reason": "checkout" if cancelled else None, "created_by": manager or owner, "updated_by": manager or owner, "deleted_at": None, "deleted_by": None},
            )
            return value

        charges = {
            "paid": charge("RCH-DEMO-PAID", agreements["nadia"], month_start, manager=aisha),
            "partial": charge("RCH-DEMO-PARTIAL", agreements["sara"], month_start, manager=bilal),
            "overdue": charge("RCH-DEMO-OVERDUE", agreements["daniel"], prior_month, manager=bilal),
            "unpaid": charge("RCH-DEMO-UNPAID", agreements["maya"], month_start, manager=celine),
            "cancelled": charge("RCH-DEMO-CANCELLED", agreements["daniel"], next_month, cancelled=True, manager=bilal),
        }

        def payment(reference, key, charge_value, amount, manager):
            Payment.all_objects.update_or_create(
                request_key=UUID(key),
                defaults={"payment_reference": reference, "rent_charge": charge_value, "payment_date": today, "amount": Decimal(amount), "payment_method": Payment.Method.BANK_TRANSFER, "received_by_manager": manager, "notes": "Demo receipt", "created_by": manager, "updated_by": manager, "deleted_at": None, "deleted_by": None},
            )
        payment("PAY-DEMO-FULL", "10000000-0000-0000-0000-000000000001", charges["paid"], "5000.00", aisha)
        payment("PAY-DEMO-PARTIAL", "10000000-0000-0000-0000-000000000002", charges["partial"], "2000.00", bilal)

        DepositTransaction.all_objects.update_or_create(
            request_key=UUID("20000000-0000-0000-0000-000000000001"),
            defaults={"transaction_reference": "DEP-DEMO-COLLECTED", "agreement": agreements["nadia"], "transaction_type": DepositTransaction.Type.COLLECTED, "transaction_date": today, "amount": Decimal("1000.00"), "payment_method": Payment.Method.BANK_TRANSFER, "processed_by_manager": aisha, "notes": "Demo deposit", "created_by": aisha, "updated_by": aisha, "deleted_at": None, "deleted_by": None},
        )

        for reference, building_value, category, amount, description, manager in [
            ("EXP-DEMO-UTIL", oasis, "UTILITIES", "1800.00", "Monthly utilities", aisha),
            ("EXP-DEMO-CLEAN", palms, "CLEANING", "850.00", "Common area cleaning", bilal),
            ("EXP-DEMO-MAJOR", dunes, "SECURITY", "6500.00", "Security access upgrade", celine),
        ]:
            Expense.all_objects.update_or_create(
                expense_reference=reference,
                defaults={"building": building_value, "category": categories[category], "expense_date": today, "amount": Decimal(amount), "description": description, "recorded_by_manager": manager, "maintenance_request": None, "created_by": manager, "updated_by": manager, "deleted_at": None, "deleted_by": None},
            )

        def maintenance(reference, room_value, manager, status, blocks, priority, actual=None):
            now = timezone.now()
            value, _ = MaintenanceRequest.all_objects.update_or_create(
                request_reference=reference,
                defaults={"room": room_value, "description": f"Demo {priority} repair", "priority": priority, "assignee": "Waha Facilities", "status": status, "blocks_room": blocks, "estimated_cost": Decimal("800.00"), "actual_cost": Decimal(actual) if actual is not None else None, "started_at": now if status != MaintenanceRequest.Status.OPEN else None, "completed_at": now if status == MaintenanceRequest.Status.COMPLETED else None, "completed_by_manager": manager if status == MaintenanceRequest.Status.COMPLETED else None, "created_by": manager, "updated_by": manager, "deleted_at": None, "deleted_by": None},
            )
            return value

        maintenance("MNT-DEMO-OCCUPIED", rooms["o101"], aisha, MaintenanceRequest.Status.IN_PROGRESS, False, MaintenanceRequest.Priority.MEDIUM)
        maintenance("MNT-DEMO-BLOCKING", rooms["d202"], celine, MaintenanceRequest.Status.OPEN, True, MaintenanceRequest.Priority.URGENT)
        maintenance("MNT-DEMO-ZERO", rooms["p201"], bilal, MaintenanceRequest.Status.COMPLETED, False, MaintenanceRequest.Priority.LOW, "0.00")
        cost_request = maintenance("MNT-DEMO-COST", rooms["p202"], bilal, MaintenanceRequest.Status.COMPLETED, False, MaintenanceRequest.Priority.HIGH, "1200.00")
        Expense.all_objects.update_or_create(
            maintenance_request=cost_request,
            defaults={"expense_reference": "EXP-DEMO-MAINT", "building": palms, "category": categories["MAINTENANCE"], "expense_date": today, "amount": Decimal("1200.00"), "description": "Completed demo maintenance", "recorded_by_manager": bilal, "created_by": bilal, "updated_by": bilal, "deleted_at": None, "deleted_by": None},
        )

        return {
            "users": 4, "buildings": 4, "rooms": len(rooms), "tenants": len(tenants),
            "agreements": len(agreements), "charges": len(charges), "categories": len(categories),
        }
