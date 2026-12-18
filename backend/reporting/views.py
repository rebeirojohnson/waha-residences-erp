import re
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from finance.models import Expense, Payment, RentCharge
from maintenance.models import MaintenanceRequest
from properties.models import Building, Room
from rentals.models import Agreement


MONEY_FIELD = DecimalField(max_digits=14, decimal_places=2)
ZERO = Value(Decimal("0.00"), output_field=MONEY_FIELD)
ALERT_LIMIT = 20
MAJOR_EXPENSE_THRESHOLD = Decimal("5000.00")
LIVE_STATUSES = (Agreement.Status.ACTIVE, Agreement.Status.RESERVED)
OPEN_MAINTENANCE_STATUSES = (
    MaintenanceRequest.Status.OPEN,
    MaintenanceRequest.Status.IN_PROGRESS,
)


def parse_month(value):
    if not re.fullmatch(r"\d{4}-\d{2}", value or ""):
        raise ValidationError({"month": "Use YYYY-MM."})
    try:
        start = date(int(value[:4]), int(value[5:]), 1)
        end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    except ValueError:
        raise ValidationError({"month": "Use YYYY-MM."})
    return start, end


def scoped_buildings(user):
    queryset = Building.objects.select_related("manager")
    if user.role != User.Role.OWNER:
        queryset = queryset.filter(manager=user)
    return queryset


def requested_buildings(request, allow_filter=True):
    queryset = scoped_buildings(request.user)
    building_id = request.query_params.get("building", "").strip()
    if allow_filter and building_id:
        if not re.fullmatch(r'[1-9][0-9]{0,17}', building_id):
            raise ValidationError({'building': 'Choose a valid building.'})
        return queryset.filter(pk=get_object_or_404(queryset, pk=building_id).pk)
    return queryset


def grouped_counts(queryset, group_field):
    return {
        row[group_field]: row["total"]
        for row in queryset.values(group_field).annotate(total=Count("id"))
    }


def grouped_distinct_counts(queryset, group_field, count_field):
    return {
        row[group_field]: row["total"]
        for row in queryset.values(group_field).annotate(
            total=Count(count_field, distinct=True)
        )
    }


def grouped_sums(queryset, group_field, amount_field="amount"):
    return {
        row[group_field]: row["total"]
        for row in queryset.values(group_field).annotate(
            total=Coalesce(Sum(amount_field), ZERO, output_field=MONEY_FIELD)
        )
    }


def balances_by_building(building_ids, due_lookup, due_date):
    charge_filter = {
        "agreement__room__building_id__in": building_ids,
        "cancelled_at__isnull": True,
        due_lookup: due_date,
    }
    charges = RentCharge.objects.filter(**charge_filter)
    charged = grouped_sums(charges, "agreement__room__building_id")
    paid = grouped_sums(
        Payment.objects.filter(rent_charge__in=charges),
        "rent_charge__agreement__room__building_id",
    )
    return {
        building_id: charged.get(building_id, Decimal("0.00"))
        - paid.get(building_id, Decimal("0.00"))
        for building_id in building_ids
    }


def metrics_by_building(building_ids, start, end):
    building_ids = list(building_ids)
    rooms = Room.objects.filter(building_id__in=building_ids)
    live_agreements = Agreement.objects.filter(
        room__building_id__in=building_ids,
        status__in=LIVE_STATUSES,
    )
    active_agreements = live_agreements.filter(status=Agreement.Status.ACTIVE)
    reserved_agreements = live_agreements.filter(status=Agreement.Status.RESERVED)
    blocking_repairs = MaintenanceRequest.objects.filter(
        room__building_id__in=building_ids,
        status__in=OPEN_MAINTENANCE_STATUSES,
        blocks_room=True,
    )
    available_rooms = rooms.exclude(
        id__in=live_agreements.values("room_id")
    ).exclude(id__in=blocking_repairs.values("room_id"))

    total_rooms = grouped_counts(rooms, "building_id")
    occupied = grouped_distinct_counts(
        active_agreements, "room__building_id", "room_id"
    )
    reserved = grouped_distinct_counts(
        reserved_agreements, "room__building_id", "room_id"
    )
    under_maintenance = grouped_distinct_counts(
        blocking_repairs, "room__building_id", "room_id"
    )
    available = grouped_counts(available_rooms, "building_id")
    unresolved = grouped_counts(
        MaintenanceRequest.objects.filter(
            room__building_id__in=building_ids,
            status__in=OPEN_MAINTENANCE_STATUSES,
        ),
        "room__building_id",
    )
    expected_rent = grouped_sums(
        RentCharge.objects.filter(
            agreement__room__building_id__in=building_ids,
            due_date__gte=start,
            due_date__lt=end,
            cancelled_at__isnull=True,
        ),
        "agreement__room__building_id",
    )
    collections = grouped_sums(
        Payment.objects.filter(
            rent_charge__agreement__room__building_id__in=building_ids,
            payment_date__gte=start,
            payment_date__lt=end,
        ),
        "rent_charge__agreement__room__building_id",
    )
    expenses = grouped_sums(
        Expense.objects.filter(
            building_id__in=building_ids,
            expense_date__gte=start,
            expense_date__lt=end,
        ),
        "building_id",
    )
    today = timezone.localdate()
    outstanding = balances_by_building(building_ids, "due_date__lte", today)
    overdue = balances_by_building(building_ids, "due_date__lt", today)

    result = {}
    zero = Decimal("0.00")
    for building_id in building_ids:
        room_count = total_rooms.get(building_id, 0)
        occupied_count = occupied.get(building_id, 0)
        collected = collections.get(building_id, zero)
        spent = expenses.get(building_id, zero)
        result[building_id] = {
            "totalRooms": room_count,
            "occupied": occupied_count,
            "available": available.get(building_id, 0),
            "reserved": reserved.get(building_id, 0),
            "underMaintenance": under_maintenance.get(building_id, 0),
            "occupancyPercent": round(
                occupied_count * 100 / room_count if room_count else 0, 2
            ),
            "expectedRent": f"{expected_rent.get(building_id, zero):.2f}",
            "collections": f"{collected:.2f}",
            "currentOutstanding": f"{outstanding.get(building_id, zero):.2f}",
            "overdue": f"{overdue.get(building_id, zero):.2f}",
            "expenses": f"{spent:.2f}",
            "estimatedCashOperatingProfit": f"{collected - spent:.2f}",
            "unresolvedMaintenance": unresolved.get(building_id, 0),
        }
    return result


def portfolio_metrics(metrics):
    integer_fields = (
        "totalRooms",
        "occupied",
        "available",
        "reserved",
        "underMaintenance",
        "unresolvedMaintenance",
    )
    money_fields = (
        "expectedRent",
        "collections",
        "currentOutstanding",
        "overdue",
        "expenses",
        "estimatedCashOperatingProfit",
    )
    result = {field: sum(row[field] for row in metrics.values()) for field in integer_fields}
    result.update(
        {
            field: f"{sum((Decimal(row[field]) for row in metrics.values()), Decimal('0.00')):.2f}"
            for field in money_fields
        }
    )
    result["occupancyPercent"] = round(
        result["occupied"] * 100 / result["totalRooms"]
        if result["totalRooms"]
        else 0,
        2,
    )
    return result


def report_context(request, allow_filter=True):
    month = request.query_params.get("month") or timezone.localdate().strftime("%Y-%m")
    start, end = parse_month(month)
    buildings = list(requested_buildings(request, allow_filter=allow_filter))
    metrics = metrics_by_building([building.id for building in buildings], start, end)
    return month, buildings, metrics


class DashboardView(APIView):
    def get(self, request):
        month, buildings, metrics = report_context(request)
        totals = portfolio_metrics(metrics)
        totals.pop("unresolvedMaintenance")
        return Response({"month": month, **totals})


class BuildingsReportView(APIView):
    def get(self, request):
        month, buildings, metrics = report_context(request, allow_filter=False)
        rows = []
        for building in buildings:
            rows.append(
                {
                    "id": building.id,
                    "code": building.code,
                    "name": building.name,
                    "manager": {
                        "id": building.manager_id,
                        "name": building.manager.get_full_name()
                        or building.manager.username,
                        "username": building.manager.username,
                    },
                    **metrics[building.id],
                }
            )
        groups = {}
        for building in buildings:
            groups.setdefault(building.manager_id, {})[building.id] = metrics[building.id]
        managers = [
            {"id": manager_id, "buildingCount": len(group), **portfolio_metrics(group)}
            for manager_id, group in groups.items()
        ]
        return Response({"month": month, "buildings": rows, "managers": managers,
                         "totals": portfolio_metrics(metrics)})


def alert_section(queryset, serializer, link):
    return {
        "count": queryset.count(),
        "items": [serializer(item) for item in queryset[:ALERT_LIMIT]],
        "link": link,
        "limit": ALERT_LIMIT,
    }


class AlertsView(APIView):
    def get(self, request):
        building_ids = list(scoped_buildings(request.user).values_list("id", flat=True))
        today = timezone.localdate()
        expiry_limit = today + timedelta(days=30)

        overdue = (
            RentCharge.objects.filter(
                agreement__room__building_id__in=building_ids,
                due_date__lt=today,
                cancelled_at__isnull=True,
            )
            .select_related("agreement__room__building")
            .annotate(
                paid_amount=Coalesce(
                    Sum(
                        "payments__amount",
                        filter=Q(payments__deleted_at__isnull=True),
                    ),
                    ZERO,
                    output_field=MONEY_FIELD,
                )
            )
            .annotate(
                balance=ExpressionWrapper(
                    F("amount") - F("paid_amount"), output_field=MONEY_FIELD
                )
            )
            .filter(balance__gt=0)
            .order_by("due_date", "id")
        )
        expirations = (
            Agreement.objects.filter(
                room__building_id__in=building_ids,
                status=Agreement.Status.ACTIVE,
                end_date__lte=expiry_limit,
            )
            .select_related("room__building", "tenant_assignment__tenant")
            .order_by("end_date", "id")
        )
        live_room_ids = Agreement.objects.filter(
            room__building_id__in=building_ids, status__in=LIVE_STATUSES
        ).values("room_id")
        blocked_room_ids = MaintenanceRequest.objects.filter(
            room__building_id__in=building_ids,
            status__in=OPEN_MAINTENANCE_STATUSES,
            blocks_room=True,
        ).values("room_id")
        vacant = (
            Room.objects.filter(building_id__in=building_ids)
            .exclude(id__in=live_room_ids)
            .exclude(id__in=blocked_room_ids)
            .select_related("building")
            .order_by("building__code", "floor", "number", "id")
        )
        repairs = (
            MaintenanceRequest.objects.filter(
                room__building_id__in=building_ids,
                status__in=OPEN_MAINTENANCE_STATUSES,
                priority__in=(
                    MaintenanceRequest.Priority.HIGH,
                    MaintenanceRequest.Priority.URGENT,
                ),
            )
            .select_related("room__building")
            .order_by("-created_at", "-id")
        )
        major_expenses = (
            Expense.objects.filter(
                building_id__in=building_ids, amount__gte=MAJOR_EXPENSE_THRESHOLD
            )
            .select_related("building", "category")
            .order_by("-expense_date", "-id")
        )

        return Response(
            {
                "asOf": str(today),
                "overdueCharges": alert_section(
                    overdue,
                    lambda item: {
                        "id": item.id,
                        "chargeReference": item.charge_reference,
                        "buildingId": item.agreement.room.building_id,
                        "buildingCode": item.agreement.room.building.code,
                        "agreementId": item.agreement_id,
                        "dueDate": str(item.due_date),
                        "balance": f"{item.balance:.2f}",
                        "link": f"/api/rent-charges/{item.id}/",
                    },
                    f"/api/rent-charges/?due_before={today - timedelta(days=1)}",
                ),
                "expirations": {
                    **alert_section(
                        expirations,
                        lambda item: {
                            "id": item.id,
                            "agreementReference": item.agreement_reference,
                            "buildingId": item.room.building_id,
                            "buildingCode": item.room.building.code,
                            "roomId": item.room_id,
                            "tenantId": item.tenant_assignment.tenant_id,
                            "endDate": str(item.end_date),
                            "timing": (
                                "past" if item.end_date < today else "within30Days"
                            ),
                            "link": f"/api/agreements/{item.id}/",
                        },
                        f"/api/agreements/?status=active&ending_before={expiry_limit}",
                    ),
                    "pastCount": expirations.filter(end_date__lt=today).count(),
                    "within30DaysCount": expirations.filter(
                        end_date__gte=today
                    ).count(),
                },
                "vacantRooms": alert_section(
                    vacant,
                    lambda item: {
                        "id": item.id,
                        "buildingId": item.building_id,
                        "buildingCode": item.building.code,
                        "floor": item.floor,
                        "number": item.number,
                        "link": f"/api/rooms/{item.id}/",
                    },
                    "/api/rooms/?status=available",
                ),
                "unresolvedRepairs": alert_section(
                    repairs,
                    lambda item: {
                        "id": item.id,
                        "requestReference": item.request_reference,
                        "buildingId": item.room.building_id,
                        "buildingCode": item.room.building.code,
                        "roomId": item.room_id,
                        "priority": item.priority,
                        "status": item.status,
                        "link": f"/api/maintenance-requests/{item.id}/",
                    },
                    "/api/maintenance-requests/",
                ),
                "majorExpenses": {
                    **alert_section(
                        major_expenses,
                        lambda item: {
                            "id": item.id,
                            "expenseReference": item.expense_reference,
                            "buildingId": item.building_id,
                            "buildingCode": item.building.code,
                            "expenseDate": str(item.expense_date),
                            "amount": f"{item.amount:.2f}",
                            "category": item.category.name,
                            "link": f"/api/expenses/{item.id}/",
                        },
                        "/api/expenses/",
                    ),
                    "threshold": f"{MAJOR_EXPENSE_THRESHOLD:.2f}",
                },
            }
        )
