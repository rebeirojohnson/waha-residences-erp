from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.audit import write_audit_log
from accounts.models import AuditLog, User
from finance.models import Expense, ExpenseCategory
from properties.models import Building, Room
from rentals.exceptions import Conflict
from rentals.models import Agreement

from .models import MaintenanceRequest


def ensure_manager(actor):
    if actor.role != User.Role.MANAGER or not actor.is_active or actor.deleted_at is not None:
        raise PermissionDenied("Only an active manager can perform this operation.")


def maintenance_snapshot(maintenance_request):
    return {
        "requestReference": maintenance_request.request_reference,
        "roomId": maintenance_request.room_id,
        "description": maintenance_request.description,
        "priority": maintenance_request.priority,
        "assignee": maintenance_request.assignee,
        "status": maintenance_request.status,
        "blocksRoom": maintenance_request.blocks_room,
        "estimatedCost": (
            str(maintenance_request.estimated_cost)
            if maintenance_request.estimated_cost is not None
            else None
        ),
        "actualCost": (
            str(maintenance_request.actual_cost)
            if maintenance_request.actual_cost is not None
            else None
        ),
    }


def locked_managed_room(*, room_id, actor):
    ensure_manager(actor)
    room_lookup = get_object_or_404(
        Room.objects.only("building_id"),
        pk=room_id,
        building__manager=actor,
    )
    building = get_object_or_404(
        Building.objects.select_for_update(),
        pk=room_lookup.building_id,
        manager=actor,
    )
    if building.operational_status != Building.OperationalStatus.ACTIVE:
        raise ValidationError({"building": "This building is shut down."})
    return get_object_or_404(
        Room.objects.select_for_update().select_related("building"),
        pk=room_lookup.pk, building=building,
    )


@transaction.atomic
def create_maintenance_request(*, data, actor, request):
    room = locked_managed_room(room_id=data["room_id"], actor=actor)
    if data["blocks_room"]:
        live_agreement = Agreement.objects.select_for_update().filter(
            room=room,
            status__in=[Agreement.Status.RESERVED, Agreement.Status.ACTIVE],
        ).first()
        if live_agreement:
            required_action = (
                "check out the active agreement"
                if live_agreement.status == Agreement.Status.ACTIVE
                else "cancel the reservation"
            )
            raise Conflict(f"You must {required_action} before blocking this room.")
        if MaintenanceRequest.objects.select_for_update().filter(
            room=room,
            blocks_room=True,
            status__in=[
                MaintenanceRequest.Status.OPEN,
                MaintenanceRequest.Status.IN_PROGRESS,
            ],
        ).exists():
            raise Conflict("This room already has an open blocking maintenance request.")

    try:
        maintenance_request = MaintenanceRequest.objects.create(
            room=room,
            description=data["description"],
            priority=data["priority"],
            assignee=data.get("assignee") or None,
            blocks_room=data["blocks_room"],
            estimated_cost=data.get("estimated_cost"),
            created_by=actor,
            updated_by=actor,
        )
    except IntegrityError as error:
        raise Conflict("A blocking request was created by another operation.") from error

    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.CREATE,
        table_name=MaintenanceRequest._meta.db_table,
        record_id=maintenance_request.id,
        after=maintenance_snapshot(maintenance_request),
    )
    return maintenance_request


def locked_scoped_request(*, request_id, actor):
    ensure_manager(actor)
    request_lookup = get_object_or_404(
        MaintenanceRequest.objects.only("room_id"),
        pk=request_id,
        room__building__manager=actor,
    )
    room = locked_managed_room(room_id=request_lookup.room_id, actor=actor)
    return get_object_or_404(
        MaintenanceRequest.objects.select_for_update().select_related("room__building"),
        pk=request_lookup.pk, room=room,
    )


@transaction.atomic
def start_maintenance_request(*, request_id, actor, request):
    maintenance_request = locked_scoped_request(request_id=request_id, actor=actor)
    if maintenance_request.status == MaintenanceRequest.Status.IN_PROGRESS:
        return maintenance_request
    if maintenance_request.status != MaintenanceRequest.Status.OPEN:
        raise Conflict("Only an open maintenance request can be started.")

    before = maintenance_snapshot(maintenance_request)
    maintenance_request.status = MaintenanceRequest.Status.IN_PROGRESS
    maintenance_request.started_at = timezone.now()
    maintenance_request.updated_by = actor
    maintenance_request.save(
        update_fields=("status", "started_at", "updated_by", "updated_at")
    )
    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        table_name=MaintenanceRequest._meta.db_table,
        record_id=maintenance_request.id,
        before=before,
        after=maintenance_snapshot(maintenance_request),
    )
    return maintenance_request


@transaction.atomic
def complete_maintenance_request(*, request_id, actual_cost, actor, request):
    maintenance_request = locked_scoped_request(request_id=request_id, actor=actor)
    if maintenance_request.status == MaintenanceRequest.Status.COMPLETED:
        if maintenance_request.actual_cost != actual_cost:
            raise Conflict("This request was already completed with a different actual cost.")
        return maintenance_request, False

    before = maintenance_snapshot(maintenance_request)
    now = timezone.now()
    if actual_cost > 0:
        category = get_object_or_404(
            ExpenseCategory.objects.select_for_update(),
            code="MAINTENANCE",
            is_active=True,
        )
        summary = f"Maintenance {maintenance_request.request_reference}: {maintenance_request.description}"
        limit = Expense._meta.get_field("description").max_length
        expense, expense_created = Expense.objects.get_or_create(
            maintenance_request=maintenance_request,
            defaults={
                "building": maintenance_request.room.building,
                "category": category,
                "expense_date": timezone.localdate(now),
                "amount": actual_cost,
                "description": summary if len(summary) <= limit else summary[:limit - 3] + "...",
                "recorded_by_manager": actor,
                "created_by": actor,
                "updated_by": actor,
            },
        )
        if expense_created:
            write_audit_log(
                request=request,
                actor=actor,
                action=AuditLog.Action.CREATE,
                table_name=Expense._meta.db_table,
                record_id=expense.id,
                after={
                    "expenseReference": expense.expense_reference,
                    "buildingId": expense.building_id,
                    "categoryId": expense.category_id,
                    "maintenanceRequestId": maintenance_request.id,
                    "expenseDate": str(expense.expense_date),
                    "amount": str(expense.amount),
                },
            )

    maintenance_request.status = MaintenanceRequest.Status.COMPLETED
    maintenance_request.actual_cost = actual_cost
    maintenance_request.completed_at = now
    maintenance_request.completed_by_manager = actor
    maintenance_request.updated_by = actor
    if maintenance_request.started_at is None:
        maintenance_request.started_at = now
    maintenance_request.save(
        update_fields=(
            "status",
            "actual_cost",
            "started_at",
            "completed_at",
            "completed_by_manager",
            "updated_by",
            "updated_at",
        )
    )
    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        table_name=MaintenanceRequest._meta.db_table,
        record_id=maintenance_request.id,
        before=before,
        after=maintenance_snapshot(maintenance_request),
    )
    return maintenance_request, True
