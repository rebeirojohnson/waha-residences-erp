import calendar
from datetime import date
from decimal import Decimal
from hashlib import sha256

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.audit import write_audit_log
from accounts.models import AuditLog, User
from properties.models import Building
from rentals.exceptions import Conflict
from rentals.models import Agreement

from .models import DepositTransaction, Expense, ExpenseCategory, Payment, RentCharge
from .serializers import RecordId


def validated_id(value, field):
    try:
        return RecordId().run_validation(value)
    except ValidationError as exc:
        raise ValidationError({field: exc.detail}) from exc


def ensure_manager(actor):
    if actor.role != User.Role.MANAGER or not actor.is_active or actor.deleted_at is not None:
        raise PermissionDenied("Only an active manager can perform this operation.")


def monthly_due_dates(anchor_date, end_date):
    month_offset = 0
    while True:
        month_index = anchor_date.month - 1 + month_offset
        year = anchor_date.year + month_index // 12
        if year > end_date.year:
            break
        month = month_index % 12 + 1
        day = min(anchor_date.day, calendar.monthrange(year, month)[1])
        due_date = date(year, month, day)
        if due_date > end_date:
            break
        yield due_date
        month_offset += 1


def rent_charge_snapshot(charge):
    return {
        "chargeReference": charge.charge_reference,
        "agreementId": charge.agreement_id,
        "dueDate": str(charge.due_date),
        "amount": str(charge.amount),
        "cancelledAt": charge.cancelled_at.isoformat() if charge.cancelled_at else None,
    }


def generate_rent_charges(*, agreement, actor, request):
    if not agreement.actual_start_date:
        return []

    created_charges = []
    for due_date in monthly_due_dates(agreement.actual_start_date, agreement.end_date):
        charge, created = RentCharge.objects.get_or_create(
            agreement=agreement,
            due_date=due_date,
            defaults={
                "amount": agreement.monthly_rent,
                "created_by": actor,
                "updated_by": actor,
            },
        )
        if created:
            created_charges.append(charge)
            write_audit_log(
                request=request,
                actor=actor,
                action=AuditLog.Action.CREATE,
                table_name=RentCharge._meta.db_table,
                record_id=charge.id,
                after=rent_charge_snapshot(charge),
            )
    return created_charges


def cancel_future_rent_charges(*, agreement, checkout_date, actor, request):
    charges = list(
        RentCharge.objects.select_for_update()
        .filter(
            agreement=agreement,
            due_date__gt=checkout_date,
            cancelled_at__isnull=True,
        )
    )
    now = timezone.now()
    cancelled = []
    for charge in charges:
        if Payment.objects.filter(rent_charge=charge).exists():
            continue
        before = rent_charge_snapshot(charge)
        charge.cancelled_at = now
        charge.cancelled_by_manager = actor
        charge.cancellation_reason = "checkout"
        charge.updated_by = actor
        charge.save(
            update_fields=(
                "cancelled_at",
                "cancelled_by_manager",
                "cancellation_reason",
                "updated_by",
                "updated_at",
            )
        )
        cancelled.append(charge)
        write_audit_log(
            request=request,
            actor=actor,
            action=AuditLog.Action.UPDATE,
            table_name=RentCharge._meta.db_table,
            record_id=charge.id,
            before=before,
            after=rent_charge_snapshot(charge),
        )
    return cancelled


def locked_financial_building(*, building_id, actor, require_active=False):
    ensure_manager(actor)
    building = get_object_or_404(
        Building.objects.select_for_update(),
        pk=building_id,
        manager=actor,
    )
    if require_active and building.operational_status != Building.OperationalStatus.ACTIVE:
        raise ValidationError({"building": "This building is shut down."})
    return building


@transaction.atomic
def record_payment(*, charge_id, data, actor, request):
    ensure_manager(actor)
    charge_lookup = get_object_or_404(
        RentCharge.objects.select_related("agreement__room__building"),
        pk=validated_id(charge_id, "charge"),
        agreement__room__building__manager=actor,
    )
    locked_financial_building(
        building_id=charge_lookup.agreement.room.building_id,
        actor=actor,
    )
    charge = RentCharge.objects.select_for_update().get(pk=charge_lookup.pk)
    if charge.cancelled_at is not None:
        raise Conflict("A cancelled rent charge cannot receive payments.")

    existing = Payment.objects.filter(request_key=data["request_key"]).first()
    if existing:
        same_request = (
            existing.rent_charge_id == charge.id
            and existing.received_by_manager_id == actor.id
            and (existing.notes or "") == (data.get("notes") or "")
            and existing.amount == data["amount"]
            and existing.payment_date == data["payment_date"]
            and existing.payment_method == data["payment_method"]
        )
        if not same_request:
            raise Conflict("This request key was already used for a different payment.")
        return existing, False

    if data["amount"] <= 0:
        raise ValidationError({"amount": "Enter a positive amount."})
    if charge.due_date > timezone.localdate():
        raise ValidationError({"charge": "This rent charge is not due yet."})
    paid = Payment.objects.filter(rent_charge=charge).aggregate(total=Sum("amount"))["total"]
    remaining = charge.amount - (paid or Decimal("0"))
    if data["amount"] > remaining:
        raise ValidationError({"amount": f"Maximum remaining amount is {remaining:.2f}."})
    if data["payment_date"] > timezone.localdate():
        raise ValidationError({"payment_date": "Payment date cannot be in the future."})

    try:
        payment = Payment.objects.create(
            rent_charge=charge,
            payment_date=data["payment_date"],
            amount=data["amount"],
            payment_method=data["payment_method"],
            request_key=data["request_key"],
            received_by_manager=actor,
            notes=data.get("notes"),
            created_by=actor,
            updated_by=actor,
        )
    except IntegrityError as error:
        raise Conflict("A payment with this request key already exists.") from error

    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.CREATE,
        table_name=Payment._meta.db_table,
        record_id=payment.id,
        after={
            "paymentReference": payment.payment_reference,
            "rentChargeId": charge.id,
            "paymentDate": str(payment.payment_date),
            "amount": str(payment.amount),
            "paymentMethod": payment.payment_method,
            "receivedByManagerId": actor.id,
        },
    )
    return payment, True


def deposit_balances(agreement):
    totals = DepositTransaction.objects.filter(agreement=agreement).values(
        "transaction_type"
    ).annotate(total=Sum("amount"))
    amounts = {row["transaction_type"]: row["total"] for row in totals}
    collected = amounts.get(DepositTransaction.Type.COLLECTED, Decimal("0"))
    refunded = amounts.get(DepositTransaction.Type.REFUNDED, Decimal("0"))
    withheld = amounts.get(DepositTransaction.Type.WITHHELD, Decimal("0"))
    return {
        "collected": collected, "refunded": refunded, "withheld": withheld,
        "held": collected - refunded - withheld, "uncollected": agreement.deposit - collected,
    }


@transaction.atomic
def record_deposit_transaction(*, agreement_id, data, actor, request):
    ensure_manager(actor)
    agreement_lookup = get_object_or_404(
        Agreement.objects.select_related("room__building"),
        pk=validated_id(agreement_id, "agreement"),
        room__building__manager=actor,
    )
    locked_financial_building(
        building_id=agreement_lookup.room.building_id,
        actor=actor,
    )
    agreement = Agreement.objects.select_for_update().get(pk=agreement_lookup.pk)

    existing = DepositTransaction.objects.filter(request_key=data["request_key"]).first()
    if existing:
        same_request = (
            existing.agreement_id == agreement.id
            and existing.processed_by_manager_id == actor.id
            and existing.payment_method == data.get("payment_method")
            and (existing.notes or "") == (data.get("notes") or "")
            and existing.transaction_type == data["transaction_type"]
            and existing.amount == data["amount"]
            and existing.transaction_date == data["transaction_date"]
        )
        if not same_request:
            raise Conflict("This request key was already used for another transaction.")
        return existing, False

    balances = deposit_balances(agreement)
    held = balances["held"]
    transaction_type = data["transaction_type"]
    if transaction_type == DepositTransaction.Type.COLLECTED:
        if agreement.status == Agreement.Status.CANCELLED:
            raise Conflict("Cannot collect a deposit on a cancelled agreement.")
        if data["amount"] > balances["uncollected"]:
            raise ValidationError(
                {"amount": f"Collection cannot exceed agreed deposit {agreement.deposit:.2f}."}
            )
    elif data["amount"] > held:
        raise ValidationError({"amount": f"Maximum held deposit is {held:.2f}."})
    if data["transaction_date"] > timezone.localdate():
        raise ValidationError({"transaction_date": "Date cannot be in the future."})

    try:
        deposit_transaction = DepositTransaction.objects.create(
            agreement=agreement,
            transaction_type=transaction_type,
            transaction_date=data["transaction_date"],
            amount=data["amount"],
            payment_method=data.get("payment_method"),
            request_key=data["request_key"],
            processed_by_manager=actor,
            notes=data.get("notes"),
            created_by=actor,
            updated_by=actor,
        )
    except IntegrityError as error:
        raise Conflict("A deposit transaction with this request key already exists.") from error

    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.CREATE,
        table_name=DepositTransaction._meta.db_table,
        record_id=deposit_transaction.id,
        after={
            "transactionReference": deposit_transaction.transaction_reference,
            "agreementId": agreement.id,
            "type": transaction_type,
            "date": str(deposit_transaction.transaction_date),
            "amount": str(deposit_transaction.amount),
            "processedByManagerId": actor.id,
        },
    )
    return deposit_transaction, True


@transaction.atomic
def record_expense(*, data, actor, request):
    building = locked_financial_building(
        building_id=data["building_id"],
        actor=actor,
        require_active=True,
    )
    # Reuse the unique reference as a durable retry key for manual entries.
    reference = {}
    if key := data.get("request_key"):
        digest = sha256(f"{actor.pk}:{key}".encode()).hexdigest()
        reference["expense_reference"] = f"EXP-{digest[:20].upper()}"
        existing = Expense.objects.filter(recorded_by_manager=actor, **reference).first()
        if existing:
            if any(getattr(existing, name) != data[name] for name in (
                "building_id", "category_id", "expense_date", "amount", "description"
            )):
                raise Conflict("This request key was already used for another expense.")
            return existing, False
    category = get_object_or_404(
        ExpenseCategory.objects.select_for_update(),
        pk=data["category_id"],
        is_active=True,
    )
    if data["expense_date"] > timezone.localdate():
        raise ValidationError({"expense_date": "Expense date cannot be in the future."})

    try:
        expense = Expense.objects.create(
            **reference,
            building=building,
            category=category,
            expense_date=data["expense_date"],
            amount=data["amount"],
            description=data["description"],
            recorded_by_manager=actor,
            created_by=actor,
            updated_by=actor,
        )
    except IntegrityError as error:
        if not reference:
            raise
        raise Conflict("An expense with this request key already exists.") from error
    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.CREATE,
        table_name=Expense._meta.db_table,
        record_id=expense.id,
        after={
            "expenseReference": expense.expense_reference,
            "buildingId": building.id,
            "categoryId": category.id,
            "expenseDate": str(expense.expense_date),
            "amount": str(expense.amount),
            "recordedByManagerId": actor.id,
        },
    )
    return expense, True
