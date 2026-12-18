from datetime import date
from decimal import Decimal

from django.db.models import DecimalField, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from properties.models import Building
from rentals.models import Agreement

from .models import DepositTransaction, Expense, ExpenseCategory, Payment, RentCharge
from .serializers import (
    DepositTransactionSerializer,
    ExpenseCategorySerializer,
    ExpenseCreateSerializer,
    ExpenseSerializer,
    PaymentCreateSerializer,
    PaymentSerializer,
    RentChargeSerializer,
)
from .services import deposit_balances, record_expense, record_payment, validated_id


MONEY_FIELD = DecimalField(max_digits=14, decimal_places=2)


def query_id(request, field):
    raw = request.query_params.get(field, "").strip()
    return validated_id(raw, field) if raw else None


def filter_month(queryset, request, field):
    month = request.query_params.get("month", "").strip()
    if not month:
        return queryset
    start, end = parse_month(month)
    return queryset.filter(**{f"{field}__gte": start, f"{field}__lt": end})


def scoped_building_ids(user):
    queryset = Building.objects.all()
    if user.role != User.Role.OWNER:
        queryset = queryset.filter(manager=user)
    return queryset.values_list("id", flat=True)


def scoped_charges(user):
    queryset = RentCharge.objects.select_related(
        "agreement__room__building", "agreement__tenant_assignment__tenant"
    ).annotate(
        paid_amount=Coalesce(
            Sum("payments__amount", filter=Q(payments__deleted_at__isnull=True)),
            Value(Decimal("0")),
            output_field=MONEY_FIELD,
        )
    )
    return queryset.filter(agreement__room__building_id__in=scoped_building_ids(user))


class RentChargeViewSet(viewsets.ReadOnlyModelViewSet):
    lookup_value_regex = "[0-9]{1,18}"
    serializer_class = RentChargeSerializer

    def get_queryset(self):
        queryset = scoped_charges(self.request.user)
        building_id = query_id(self.request, "building")
        agreement_id = query_id(self.request, "agreement")
        queryset = filter_month(queryset, self.request, "due_date")
        due_before = self.request.query_params.get("due_before", "").strip()
        payment_status = self.request.query_params.get("payment_status", "").strip()
        if building_id:
            queryset = queryset.filter(agreement__room__building_id=building_id)
        if agreement_id:
            queryset = queryset.filter(agreement_id=agreement_id)
        if due_before:
            try:
                due_before = date.fromisoformat(due_before)
            except ValueError as exc:
                raise ValidationError({"due_before": "Use YYYY-MM-DD."}) from exc
            queryset = queryset.filter(due_date__lte=due_before)
        if payment_status in ("overdue", "outstanding"):
            lookup = "due_date__lt" if payment_status == "overdue" else "due_date__lte"
            queryset = queryset.filter(
                paid_amount__lt=F("amount"), cancelled_at__isnull=True,
                **{lookup: timezone.localdate()},
            )
        elif payment_status == "expected":
            queryset = queryset.filter(cancelled_at__isnull=True)
        elif payment_status == "unpaid":
            queryset = queryset.filter(paid_amount=0, cancelled_at__isnull=True)
        elif payment_status == "partially_paid":
            queryset = queryset.filter(
                paid_amount__gt=0,
                paid_amount__lt=F("amount"),
                cancelled_at__isnull=True,
            )
        elif payment_status == "paid":
            queryset = queryset.filter(paid_amount=F("amount"), cancelled_at__isnull=True)
        elif payment_status == "cancelled":
            queryset = queryset.filter(cancelled_at__isnull=False)
        elif payment_status:
            raise ValidationError(
                {"payment_status": "Use expected, outstanding, overdue, unpaid, partially_paid, paid or cancelled."}
            )
        return queryset.order_by("due_date", "id")

    @action(detail=True, methods=("post",))
    def payments(self, request, pk=None):
        input_serializer = PaymentCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        payment, created = record_payment(
            charge_id=pk,
            data=input_serializer.validated_data,
            actor=request.user,
            request=request,
        )
        return Response(
            PaymentSerializer(payment).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer

    def get_queryset(self):
        queryset = Payment.objects.select_related(
            "rent_charge__agreement__room__building", "received_by_manager",
            "rent_charge__agreement__tenant_assignment__tenant",
        ).filter(
            rent_charge__agreement__room__building_id__in=scoped_building_ids(self.request.user)
        )
        building_id = query_id(self.request, "building")
        if agreement := query_id(self.request, "agreement"):
            queryset = queryset.filter(rent_charge__agreement_id=agreement)
        if charge := query_id(self.request, "rent_charge"):
            queryset = queryset.filter(rent_charge_id=charge)
        if building_id:
            queryset = queryset.filter(
                rent_charge__agreement__room__building_id=building_id
            )
        queryset = filter_month(queryset, self.request, "payment_date")
        return queryset.order_by("-payment_date", "-id")


class DepositTransactionViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = DepositTransactionSerializer

    def get_queryset(self):
        queryset = DepositTransaction.objects.select_related(
            "agreement__room__building", "processed_by_manager"
        )
        queryset = queryset.filter(agreement__room__building_id__in=scoped_building_ids(self.request.user))
        if building := query_id(self.request, "building"):
            queryset = queryset.filter(agreement__room__building_id=building)
        agreement_id = query_id(self.request, "agreement")
        if agreement_id:
            queryset = queryset.filter(agreement_id=agreement_id)
        return queryset.order_by("-transaction_date", "-id")

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        if agreement_id := query_id(request, "agreement"):
            agreement = get_object_or_404(
                Agreement.objects.filter(room__building_id__in=requested_buildings(request)),
                pk=agreement_id,
            )
            response.data["balances"] = {
                name: f"{value:.2f}" for name, value in deposit_balances(agreement).items()
            }
        return response


class ExpenseCategoryViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = ExpenseCategorySerializer
    pagination_class = None

    def get_queryset(self):
        queryset = ExpenseCategory.objects.all()
        if self.request.user.role != User.Role.OWNER:
            queryset = queryset.filter(is_active=True)
        return queryset.order_by("name", "id")


class ExpenseViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ExpenseSerializer

    def get_queryset(self):
        queryset = Expense.objects.select_related(
            "building", "category", "recorded_by_manager"
        )
        queryset = queryset.filter(building_id__in=scoped_building_ids(self.request.user))
        building_id = query_id(self.request, "building")
        category_id = query_id(self.request, "category")
        if source := query_id(self.request, "maintenance_request"):
            queryset = queryset.filter(maintenance_request_id=source)
        major = self.request.query_params.get("major", "").lower()
        if major == "true":
            from reporting.views import MAJOR_EXPENSE_THRESHOLD

            queryset = queryset.filter(amount__gte=MAJOR_EXPENSE_THRESHOLD)
        elif major not in ("", "false"):
            raise ValidationError({"major": "Use true or false."})
        if building_id:
            queryset = queryset.filter(building_id=building_id)
        if category_id:
            queryset = queryset.filter(category_id=category_id)
        queryset = filter_month(queryset, self.request, "expense_date")
        return queryset.order_by("-expense_date", "-id")

    def create(self, request, *args, **kwargs):
        input_serializer = ExpenseCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        expense, created = record_expense(
            data=input_serializer.validated_data,
            actor=request.user,
            request=request,
        )
        return Response(self.get_serializer(expense).data, status=201 if created else 200)


def parse_month(value):
    if not isinstance(value, str) or len(value) != 7:
        raise ValidationError({"month": "Use YYYY-MM."})
    try:
        year_text, month_text = value.split("-", 1)
        year = int(year_text)
        month = int(month_text)
        start = date(year, month, 1)
        if start.isoformat()[:7] != value:
            raise ValueError
        end = date(year + (month == 12), month % 12 + 1, 1)
    except (TypeError, ValueError):
        raise ValidationError({"month": "Use YYYY-MM."})
    return start, end


def requested_buildings(request):
    building_ids = scoped_building_ids(request.user)
    building_id = query_id(request, "building")
    if building_id:
        building = get_object_or_404(Building.objects.filter(id__in=building_ids), pk=building_id)
        return [building.id]
    return building_ids


def money_total(queryset, field="amount"):
    return queryset.aggregate(
        total=Coalesce(Sum(field), Value(Decimal("0")), output_field=MONEY_FIELD)
    )["total"]


class FinancialSummaryView(APIView):
    def get(self, request):
        month = request.query_params.get("month") or timezone.localdate().strftime("%Y-%m")
        start, end = parse_month(month)
        buildings = requested_buildings(request)
        expected_rent = money_total(
            RentCharge.objects.filter(
                agreement__room__building_id__in=buildings,
                due_date__gte=start,
                due_date__lt=end,
                cancelled_at__isnull=True,
            )
        )
        collections = money_total(
            Payment.objects.filter(
                rent_charge__agreement__room__building_id__in=buildings,
                payment_date__gte=start,
                payment_date__lt=end,
            )
        )
        expenses = money_total(
            Expense.objects.filter(
                building_id__in=buildings,
                expense_date__gte=start,
                expense_date__lt=end,
            )
        )
        return Response(
            {
                "month": month,
                "expectedRent": f"{expected_rent:.2f}",
                "collections": f"{collections:.2f}",
                "expenses": f"{expenses:.2f}",
                "estimatedCashOperatingProfit": f"{collections - expenses:.2f}",
            }
        )


def outstanding_balance(*, buildings, due_before, inclusive):
    lookup = "due_date__lte" if inclusive else "due_date__lt"
    charge_filter = {
        "agreement__room__building_id__in": buildings,
        lookup: due_before,
        "cancelled_at__isnull": True,
    }
    charges = RentCharge.objects.filter(**charge_filter)
    charge_total = money_total(charges)
    paid_total = money_total(Payment.objects.filter(rent_charge__in=charges))
    return charge_total - paid_total


class OutstandingView(APIView):
    def get(self, request):
        buildings = requested_buildings(request)
        today = timezone.localdate()
        outstanding = outstanding_balance(
            buildings=buildings,
            due_before=today,
            inclusive=True,
        )
        overdue = outstanding_balance(
            buildings=buildings,
            due_before=today,
            inclusive=False,
        )
        return Response(
            {
                "asOf": str(today),
                "currentOutstanding": f"{outstanding:.2f}",
                "overdue": f"{overdue:.2f}",
            }
        )
