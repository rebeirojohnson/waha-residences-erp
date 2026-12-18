import calendar
import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import User
from finance.models import DepositTransaction, Expense, ExpenseCategory, Payment, RentCharge
from finance.services import monthly_due_dates
from maintenance.models import MaintenanceRequest
from properties.models import Building, Room
from rentals.models import Agreement, AgreementRenewal, Tenant, TenantBuildingAssignment


# Manager index, occupied rooms (including the walkthrough), arrears percentage.
PORTFOLIO = (
    ("Oasis Court", "Al Barsha", "25.113469", "55.200462", 0, 600, 3),
    ("Palm Terrace", "Al Nahda", "25.289563", "55.372145", 1, 560, 7),
    ("Dunes Residence", "Jumeirah Village Circle", "25.055420", "55.209122", 2, 520, 5),
    ("Creek Annex", "Al Jaddaf", "25.224174", "55.329582", 2, 480, 11),
    ("Marina View", "Dubai Marina", "25.080500", "55.140300", 0, 580, 4),
    ("Garden Heights", "Discovery Gardens", "25.040500", "55.142600", 1, 540, 6),
    ("Canal House", "Business Bay", "25.185400", "55.263100", 2, 500, 9),
    ("Cedar Place", "Mirdif", "25.216500", "55.423100", 0, 460, 15),
    ("Lagoon Court", "Dubai South", "24.950900", "55.172000", 1, 340, 38),
)
WALKTHROUGH = ("101", "102", "201", "202")
ROOM_NUMBERS = tuple(str(floor * 100 + unit) for floor in range(1, 27) for unit in range(1, 26))


def aware(day, hour=9):
    return timezone.make_aware(datetime.combine(day, time(hour=hour)))


def month_shift(day, offset):
    index = day.month - 1 + offset
    year = day.year + index // 12
    month = index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


class Command(BaseCommand):
    help = "Add missing Waha demo inventory without refreshing existing history or passwords."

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

        try:
            with transaction.atomic():
                records = self.seed(owner_password, manager_password)
        except IntegrityError as exc:
            raise CommandError("Demo data constraint conflict. No changes committed.") from exc

        self.stdout.write(self.style.SUCCESS("Demo dataset is ready."))
        self.stdout.write("Owner: owner@waha.demo (Omar Al Waha)")
        self.stdout.write("Managers: aisha@waha.demo, bilal@waha.demo, celine@waha.demo")
        self.stdout.write(
            "Demo inventory: " + ", ".join(f"{key}={value}" for key, value in records.items())
        )

    def user(self, *, username, email, phone, first, last, role, password, creator=None):
        matches = list(User.all_objects.select_for_update().filter(
            Q(username__iexact=username) | Q(email__iexact=email) | Q(phone_number=phone)
        ))
        if matches:
            user = matches[0]
            if (len(matches) != 1 or user.username != username or user.email != email
                    or user.phone_number != phone or user.role != role or not user.is_active
                    or user.deleted_at or user.created_by_id != (creator or user).pk):
                raise CommandError(f"Cannot safely reuse demo identity {username}.")
            return user
        user = User(
            username=username, email=email, phone_number=phone, first_name=first, last_name=last,
            role=role, is_staff=role == User.Role.OWNER, created_by=creator, updated_by=creator,
        )
        user.set_password(password)
        user.save()
        if creator is None:
            user.created_by = user
            user.updated_by = user
            user.save(update_fields=["created_by", "updated_by"])
        return user

    def seed(self, owner_password, manager_password):
        today = timezone.localdate()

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

        managers = (aisha, bilal, celine)
        categories = {}
        for code, name in [
            ("MAINTENANCE", "Maintenance"), ("UTILITIES", "Utilities"),
            ("CLEANING", "Cleaning"), ("SECURITY", "Security"),
            ("ADMINISTRATION", "Administration"), ("OTHER", "Other"),
        ]:
            categories[code], _ = ExpenseCategory.all_objects.get_or_create(
                code=code,
                defaults=dict(name=name, description=f"{name} operating costs", created_by=owner, updated_by=owner),
            )

        buildings = []
        new_rooms = {}
        for index, spec in enumerate(PORTFOLIO, 1):
            name, district, lat, lon, manager_index, occupied, arrears = spec
            code = f"WAHA-{index:02}"
            manager = managers[manager_index]
            building, created = Building.all_objects.select_for_update().get_or_create(
                code=code, defaults=dict(
                    name=name, address=f"{district}, Dubai, UAE", latitude=lat, longitude=lon,
                    manager=manager, created_by=owner, updated_by=owner,
                ),
            )
            if building.created_by_id != owner.pk:
                raise CommandError(f"Building code {code} is already in use outside the demo.")
            buildings.append(building)
            existing = set(Room.all_objects.filter(building=building).values_list("number", flat=True))
            # Only the old seed's single-room Creek Annex was intentionally shut down.
            if (index == 4 and building.operational_status == "shutdown" and not building.deleted_at
                    and building.name == name and building.address == f"{district}, Dubai, UAE"
                    and building.latitude == Decimal(lat) and building.longitude == Decimal(lon)
                    and building.manager_id == manager.pk and building.updated_by_id == owner.pk
                    and existing == {"101"} and Room.objects.filter(
                        building=building, number="101", floor=1, created_by=owner).exists()):
                building.operational_status = Building.OperationalStatus.ACTIVE
                building.save(update_fields=["operational_status", "updated_at"])
            if building.deleted_at or building.operational_status != Building.OperationalStatus.ACTIVE:
                continue
            if not created and (len(existing) >= 650 or building.name != name):
                continue
            if building.manager_id not in {user.pk for user in managers}:
                continue
            missing = [number for number in ROOM_NUMBERS if number not in existing][:650 - len(existing)]
            rooms = Room.objects.bulk_create([
                Room(building=building, number=number, floor=int(number) // 100,
                     created_by=owner, updated_by=owner) for number in missing
            ], batch_size=500)
            new_rooms[index] = {room.number: room for room in rooms}
            if not categories["MAINTENANCE"].is_active or categories["MAINTENANCE"].deleted_at:
                raise CommandError("Cannot post demo expenses against an inactive maintenance category.")
            self.populate(building, new_rooms[index], index, occupied, arrears, today, owner, categories)

        # Never attach fixture history to pre-existing rooms, even vacant ones.
        if all(set(WALKTHROUGH) <= new_rooms.get(i, {}).keys() for i in (1, 2, 3)):
            rooms = {prefix + n: new_rooms[i][n] for i, prefix in enumerate("opd", 1) for n in WALKTHROUGH}
            self.walkthrough(today, owner, managers, buildings[:3], categories, rooms)
        return {
            "users": 4,
            "buildings": Building.objects.filter(
                pk__in=[b.pk for b in buildings], operational_status="active",
            ).count(),
            "rooms": Room.objects.filter(building__in=buildings, building__deleted_at=None).count(),
            "new_rooms": sum(map(len, new_rooms.values())),
        }

    def populate(self, building, rooms, index, occupied, arrears, today, owner, categories):
        # The assignment and ledger belong to the room's initial insert only. Bulk
        # insert in FK order, one building at a time to bound memory use.
        manager = building.manager
        audit = dict(created_by=manager, updated_by=manager)
        month = today.replace(day=1)
        now = timezone.now()
        first_names = "Leila Yusuf Priya Noah Hana Omar Fatima Arjun Sofia Zain Lina Amir Mia Amina".split()
        surnames = "Aziz Patel Santos Nair Haddad Ibrahim Malik Silva Chen Saleh Costa Das Rahim".split()
        active = occupied - int(index <= 3)
        numbers = [n for n in ROOM_NUMBERS if n not in WALKTHROUGH]
        # A coprime stride spreads vacancies across floors without random state.
        slots = [numbers[(137 * i + index * 31) % len(numbers)] for i in range(len(numbers))]
        tenants, assignments, agreements, renewals = [], [], [], []
        charges, receipts, deposits, repairs, expenses = [], [], [], [], []
        if slots[0] in rooms:
            for category, amount, description in (
                ("UTILITIES", 24500 + 900 * index, "Common area electricity and water"),
                ("CLEANING", 12600 + 300 * index, "Monthly housekeeping contract"),
            ):
                if categories[category].is_active and not categories[category].deleted_at:
                    expenses.append(Expense(
                        expense_reference=f"EXP-DEMO-{index:02}-{category}", building=building,
                        category=categories[category], expense_date=today, amount=amount,
                        description=description, recorded_by_manager=manager, **audit,
                    ))
        for rank, number in enumerate(slots):
            if number not in rooms:
                continue
            room = rooms[number]
            key = f"{index:02}-{number}"
            # Twenty holds, five previous occupants and ten blocked vacancies.
            offset = rank - active
            blocked = 25 <= offset < 35
            completed = 35 <= offset < 38
            if blocked or completed or (offset < 0 and rank % 75 == 0):
                status = MaintenanceRequest.Status
                priority = MaintenanceRequest.Priority
                cost = 350 + 25 * index if completed else None
                repair = MaintenanceRequest(
                    request_reference=f"MNT-DEMO-{key}", room=room,
                    description=("Replace leaking supply valve" if blocked else "Service air conditioner"),
                    assignee="Waha Facilities", estimated_cost=650, blocks_room=blocked,
                    priority=priority.HIGH if blocked else priority.MEDIUM,
                    status=status.COMPLETED if completed else status.OPEN if blocked else status.IN_PROGRESS,
                    started_at=None if blocked else now, completed_at=now if completed else None,
                    actual_cost=cost, completed_by_manager=manager if completed else None, **audit,
                )
                repairs.append(repair)
                if completed:
                    expenses.append(Expense(
                        expense_reference=f"EXP-DEMO-{key}", building=building, maintenance_request=repair,
                        category=categories["MAINTENANCE"], expense_date=today, amount=cost,
                        description=repair.description, recorded_by_manager=manager, **audit,
                    ))
            if offset >= 25:
                continue

            serial = index * 10000 + int(number)
            tenant = Tenant(
                tenant_reference=f"TEN-DEMO-{key}", first_name=first_names[serial % len(first_names)],
                last_name=surnames[serial % len(surnames)], email=f"resident{serial}@example.test",
                phone_number=f"+97156{serial:07}", identity_type=Tenant.IdentityType.PASSPORT,
                identity_number=f"P-DEMO-{key}", created_by=owner, updated_by=owner,
            )
            tenants.append(tenant)
            reserved = 0 <= offset < 20
            closed = 20 <= offset < 25
            start = month_shift(month, -1 - rank % 3) + timedelta(days=rank % 14)
            end = month_shift(start, 6) - timedelta(days=1)
            if reserved:
                start = today + timedelta(days=offset + 1)
                end = month_shift(start, 6) - timedelta(days=1)
            elif not closed and rank % 20 == 0:
                end = today + timedelta(days=(rank // 20) % 35 - 5)
            checkout = month - timedelta(days=1) if closed else None
            assignment = TenantBuildingAssignment(
                tenant=tenant, building=building, assigned_by_manager=manager,
                started_at=now if reserved else aware(start), ended_at=aware(checkout, 14) if closed else None,
                exited_by_manager=manager if closed else None, **audit,
            )
            assignments.append(assignment)
            status = Agreement.Status
            rent = Decimal(3200 + (serial % 9) * 250 + room.floor * 25)
            agreement = Agreement(
                agreement_reference=f"AGR-DEMO-{key}", tenant_assignment=assignment, room=room,
                status=status.RESERVED if reserved else status.CHECKED_OUT if closed else status.ACTIVE,
                start_date=start, end_date=end, monthly_rent=rent, deposit=1000,
                actual_start_date=None if reserved else start, actual_end_date=checkout,
                checked_in_by_manager=None if reserved else manager,
                checked_out_by_manager=manager if closed else None,
                checked_out_at=aware(checkout, 12) if closed else None, **audit,
            )
            agreements.append(agreement)
            if reserved:
                continue
            if not closed and rank % 20 == 1:
                renewals.append(AgreementRenewal(
                    agreement=agreement, previous_end_date=month_shift(start, 3) - timedelta(days=1),
                    new_end_date=end, monthly_rent=rent, renewed_by_manager=manager, **audit,
                ))
            method = (Payment.Method.BANK_TRANSFER, Payment.Method.CARD, Payment.Method.CASH)[rank % 3]
            for kind, day in [("collected", start), ("refunded", checkout)]:
                if day:
                    ref = f"DEP-DEMO-{key}-{kind[0].upper()}"
                    deposits.append(DepositTransaction(
                        transaction_reference=ref, request_key=uuid5(NAMESPACE_URL, ref), agreement=agreement,
                        transaction_type=kind, transaction_date=day, amount=1000, payment_method=method,
                        processed_by_manager=manager, **audit,
                    ))
            for installment, due in enumerate(monthly_due_dates(start, end)):
                suffix = f"{key}-{installment}"
                cancelled = closed and due > checkout
                charge = RentCharge(
                    charge_reference=f"RCH-DEMO-{suffix}", agreement=agreement, due_date=due, amount=rent,
                    cancelled_at=agreement.checked_out_at if cancelled else None,
                    cancelled_by_manager=manager if cancelled else None,
                    cancellation_reason="checkout" if cancelled else None, **audit,
                )
                charges.append(charge)
                if cancelled or due > today:
                    continue
                paid = rent
                if installment == 0 and (closed or (rank * 37) % 100 < arrears):
                    if not closed and rank % 2:
                        continue
                    paid -= 500 if closed else 1500
                elif due >= month and rank % 7 == 0:
                    continue
                ref = f"PAY-DEMO-{suffix}"
                receipts.append(Payment(
                    payment_reference=ref, request_key=uuid5(NAMESPACE_URL, ref), rent_charge=charge,
                    payment_date=min(today, due + timedelta(days=rank % 4)), amount=paid,
                    payment_method=method, received_by_manager=manager, **audit,
                ))

        for model, rows in (
            (Tenant, tenants), (TenantBuildingAssignment, assignments), (Agreement, agreements),
            (AgreementRenewal, renewals), (RentCharge, charges), (Payment, receipts),
            (DepositTransaction, deposits), (MaintenanceRequest, repairs), (Expense, expenses),
        ):
            model.objects.bulk_create(rows, batch_size=500)

    def walkthrough(self, today, owner, managers, buildings, categories, rooms):
        aisha, bilal, celine = managers
        oasis, palms, dunes = buildings
        month_start = today.replace(day=1)
        prior_month = month_shift(month_start, -1)
        next_month = month_shift(month_start, 1)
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
            tenants[reference] = Tenant.objects.create(
                tenant_reference=reference, first_name=first, last_name=last,
                email=f"{first.lower()}@example.test", phone_number=phone, identity_type=identity_type,
                identity_number=identity, created_by=owner, updated_by=owner,
            )

        def assignment(reference, tenant, building_value, manager, started, ended=None, exited_by=None):
            return TenantBuildingAssignment.objects.create(
                tenant=tenant, building=building_value, started_at=started,
                assigned_by_manager=manager, ended_at=ended, exited_by_manager=exited_by,
                created_by=manager, updated_by=manager,
            )

        assignments = {
            "nadia": assignment("ASG-1", tenants["TEN-DEMO-001"], oasis, aisha, aware(prior_month)),
            "ravi": assignment("ASG-2", tenants["TEN-DEMO-002"], oasis, aisha, aware(today - timedelta(days=5))),
            "sara": assignment("ASG-3", tenants["TEN-DEMO-003"], palms, bilal, aware(prior_month)),
            "daniel": assignment("ASG-4", tenants["TEN-DEMO-004"], palms, bilal, aware(prior_month - timedelta(days=180))),
            "maya": assignment("ASG-5", tenants["TEN-DEMO-005"], dunes, celine, aware(prior_month)),
        }
        movement_tenant = tenants["TEN-DEMO-005"]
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
            return Agreement.objects.create(agreement_reference=reference, **defaults)

        agreements = {
            "nadia": agreement("AGR-DEMO-ACTIVE", assignments["nadia"], rooms["o101"], Agreement.Status.ACTIVE, prior_month, month_shift(month_start, 5), aisha, prior_month),
            "ravi": agreement("AGR-DEMO-RESERVED", assignments["ravi"], rooms["o102"], Agreement.Status.RESERVED, next_month, month_shift(next_month, 5), aisha),
            "sara": agreement("AGR-DEMO-EXPIRING", assignments["sara"], rooms["p101"], Agreement.Status.ACTIVE, prior_month, today + timedelta(days=20), bilal, prior_month),
            "daniel": agreement("AGR-DEMO-CHECKEDOUT", assignments["daniel"], rooms["p102"], Agreement.Status.CHECKED_OUT, prior_month - timedelta(days=180), prior_month, bilal, prior_month - timedelta(days=180), prior_month + timedelta(days=10)),
            "maya": agreement("AGR-DEMO-RENEWED", assignments["maya"], rooms["d101"], Agreement.Status.ACTIVE, prior_month, month_shift(month_start, 8), celine, prior_month),
        }
        AgreementRenewal.objects.create(
            agreement=agreements["maya"], new_end_date=month_shift(month_start, 8),
            previous_end_date=month_shift(month_start, 5), monthly_rent=agreements["maya"].monthly_rent,
            renewed_by_manager=celine, created_by=celine, updated_by=celine,
        )

        def charge(reference, agreement_value, due, amount="5000.00", cancelled=False, manager=None):
            return RentCharge.objects.create(
                agreement=agreement_value, due_date=due, charge_reference=reference, amount=Decimal(amount),
                cancelled_at=timezone.now() if cancelled else None, cancelled_by_manager=manager if cancelled else None,
                cancellation_reason="checkout" if cancelled else None, created_by=manager, updated_by=manager,
            )

        charges = {
            "paid": charge("RCH-DEMO-PAID", agreements["nadia"], month_start, manager=aisha),
            "partial": charge("RCH-DEMO-PARTIAL", agreements["sara"], month_start, manager=bilal),
            "overdue": charge("RCH-DEMO-OVERDUE", agreements["daniel"], prior_month, manager=bilal),
            "unpaid": charge("RCH-DEMO-UNPAID", agreements["maya"], month_start, manager=celine),
            "cancelled": charge("RCH-DEMO-CANCELLED", agreements["daniel"], next_month, cancelled=True, manager=bilal),
        }

        def payment(reference, key, charge_value, amount, manager):
            Payment.objects.create(
                request_key=UUID(key), payment_reference=reference, rent_charge=charge_value,
                payment_date=today, amount=Decimal(amount), payment_method=Payment.Method.BANK_TRANSFER,
                received_by_manager=manager, notes="Demo receipt", created_by=manager, updated_by=manager,
            )
        payment("PAY-DEMO-FULL", "10000000-0000-0000-0000-000000000001", charges["paid"], "5000.00", aisha)
        payment("PAY-DEMO-PARTIAL", "10000000-0000-0000-0000-000000000002", charges["partial"], "2000.00", bilal)

        DepositTransaction.objects.create(
            request_key=UUID("20000000-0000-0000-0000-000000000001"),
            transaction_reference="DEP-DEMO-COLLECTED", agreement=agreements["nadia"],
            transaction_type=DepositTransaction.Type.COLLECTED, transaction_date=today,
            amount=Decimal("1000.00"), payment_method=Payment.Method.BANK_TRANSFER,
            processed_by_manager=aisha, notes="Demo deposit", created_by=aisha, updated_by=aisha,
        )

        for reference, building_value, category, amount, description, manager in [
            ("EXP-DEMO-UTIL", oasis, "UTILITIES", "1800.00", "Monthly utilities", aisha),
            ("EXP-DEMO-CLEAN", palms, "CLEANING", "850.00", "Common area cleaning", bilal),
            ("EXP-DEMO-MAJOR", dunes, "SECURITY", "6500.00", "Security access upgrade", celine),
        ]:
            Expense.objects.create(
                expense_reference=reference, building=building_value, category=categories[category],
                expense_date=today, amount=Decimal(amount), description=description,
                recorded_by_manager=manager, created_by=manager, updated_by=manager,
            )

        def maintenance(reference, room_value, manager, status, blocks, priority, actual=None):
            now = timezone.now()
            completed = status == MaintenanceRequest.Status.COMPLETED
            return MaintenanceRequest.objects.create(
                request_reference=reference, room=room_value, description=f"Demo {priority} repair",
                priority=priority, assignee="Waha Facilities", status=status, blocks_room=blocks,
                estimated_cost=800, actual_cost=Decimal(actual) if actual is not None else None,
                started_at=now if status != MaintenanceRequest.Status.OPEN else None,
                completed_at=now if completed else None, completed_by_manager=manager if completed else None,
                created_by=manager, updated_by=manager,
            )

        maintenance("MNT-DEMO-OCCUPIED", rooms["o101"], aisha, MaintenanceRequest.Status.IN_PROGRESS, False, MaintenanceRequest.Priority.MEDIUM)
        maintenance("MNT-DEMO-BLOCKING", rooms["d202"], celine, MaintenanceRequest.Status.OPEN, True, MaintenanceRequest.Priority.URGENT)
        maintenance("MNT-DEMO-ZERO", rooms["p201"], bilal, MaintenanceRequest.Status.COMPLETED, False, MaintenanceRequest.Priority.LOW, "0.00")
        cost_request = maintenance("MNT-DEMO-COST", rooms["p202"], bilal, MaintenanceRequest.Status.COMPLETED, False, MaintenanceRequest.Priority.HIGH, "1200.00")
        Expense.objects.create(
            maintenance_request=cost_request, expense_reference="EXP-DEMO-MAINT", building=palms,
            category=categories["MAINTENANCE"], expense_date=today, amount=1200,
            description="Completed demo maintenance", recorded_by_manager=bilal, created_by=bilal, updated_by=bilal,
        )
