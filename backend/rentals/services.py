from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.audit import write_audit_log
from accounts.models import AuditLog, User
from properties.models import Building, Room

from .exceptions import Conflict
from .models import Agreement, AgreementRenewal, Tenant, TenantBuildingAssignment


def ensure_manager(actor):
    if actor.role != User.Role.MANAGER or not actor.is_active or actor.deleted_at is not None:
        raise PermissionDenied("Only an active manager can perform this operation.")


def scoped_tenants(user):
    tenants = Tenant.objects.all()
    if user.role == User.Role.OWNER:
        return tenants
    history = TenantBuildingAssignment.all_objects.filter(tenant_id=OuterRef('pk'))
    visible = history.filter(deleted_at__isnull=True, building__manager=user)
    return tenants.filter(Exists(visible) | (Q(created_by=user) & ~Exists(history)))


def tenant_snapshot(tenant):
    return {
        "tenantReference": tenant.tenant_reference,
        "firstName": tenant.first_name,
        "lastName": tenant.last_name,
        "email": tenant.email,
        "phoneNumber": tenant.phone_number,
        "identityType": tenant.identity_type,
        "identityNumber": tenant.identity_number,
    }


def agreement_snapshot(agreement):
    return {
        "status": agreement.status,
        "startDate": str(agreement.start_date),
        "endDate": str(agreement.end_date),
        "actualStartDate": str(agreement.actual_start_date) if agreement.actual_start_date else None,
        "actualEndDate": str(agreement.actual_end_date) if agreement.actual_end_date else None,
        "monthlyRent": str(agreement.monthly_rent),
        "deposit": str(agreement.deposit),
        "roomId": agreement.room_id,
        "tenantAssignmentId": agreement.tenant_assignment_id,
    }


def locked_managed_building(*, building_id, actor, require_active=True):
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
def register_tenant(*, data, actor, request):
    ensure_manager(actor)
    try:
        tenant = Tenant.objects.create(**data, created_by=actor, updated_by=actor)
    except IntegrityError as error:
        raise Conflict('This tenant identity is already registered.') from error
    write_audit_log(
        request=request, actor=actor, action=AuditLog.Action.CREATE,
        table_name=Tenant._meta.db_table, record_id=tenant.id, after=tenant_snapshot(tenant),
    )
    return tenant


def locked_tenant(tenant_id, actor):
    tenant = get_object_or_404(scoped_tenants(actor).select_for_update(), pk=tenant_id)
    # Recheck visibility after waiting for a concurrent assignment or transfer.
    get_object_or_404(scoped_tenants(actor), pk=tenant.pk)
    return tenant


@transaction.atomic
def assign_tenant_to_building(*, tenant_id, building_id, actor, request):
    building = locked_managed_building(building_id=building_id, actor=actor)
    tenant = locked_tenant(tenant_id, actor)
    return start_assignment(tenant, building, actor, request)


def start_assignment(tenant, building, actor, request):
    if TenantBuildingAssignment.objects.select_for_update().filter(
        tenant=tenant,
        ended_at__isnull=True,
    ).exists():
        raise Conflict("The tenant already has a current building assignment.")

    try:
        assignment = TenantBuildingAssignment.objects.create(
            tenant=tenant,
            building=building,
            assigned_by_manager=actor,
            created_by=actor,
            updated_by=actor,
        )
    except IntegrityError as error:
        raise Conflict("The tenant was assigned by another request.") from error

    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.CREATE,
        table_name=TenantBuildingAssignment._meta.db_table,
        record_id=assignment.id,
        after={
            "tenantId": tenant.id,
            "buildingId": building.id,
            "assignedByManagerId": actor.id,
            "startedAt": assignment.started_at.isoformat(),
        },
    )
    return assignment


@transaction.atomic
def exit_tenant_assignment(*, assignment_id, actor, request):
    ensure_manager(actor)
    lookup = get_object_or_404(TenantBuildingAssignment.objects, pk=assignment_id, building__manager=actor)
    building = locked_managed_building(building_id=lookup.building_id, actor=actor, require_active=False)
    assignment = get_object_or_404(
        TenantBuildingAssignment.objects.select_for_update(),
        pk=assignment_id,
        building=building,
    )
    if assignment.ended_at is not None:
        raise Conflict("This building assignment has already ended.")
    if Agreement.objects.select_for_update().filter(
        tenant_assignment=assignment,
        status__in=[Agreement.Status.RESERVED, Agreement.Status.ACTIVE],
    ).exists():
        raise Conflict("Cancel or check out the tenant's live agreement first.")

    before = {"endedAt": None, "exitedByManagerId": None}
    assignment.ended_at = timezone.now()
    assignment.exited_by_manager = actor
    assignment.updated_by = actor
    assignment.save(
        update_fields=("ended_at", "exited_by_manager", "updated_by", "updated_at")
    )
    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        table_name=TenantBuildingAssignment._meta.db_table,
        record_id=assignment.id,
        before=before,
        after={
            "endedAt": assignment.ended_at.isoformat(),
            "exitedByManagerId": actor.id,
        },
    )
    return assignment


def locked_room(room_id, actor):
    ensure_manager(actor)
    room_lookup = get_object_or_404(
        Room.objects, pk=room_id, building__manager=actor,
    )
    building = locked_managed_building(building_id=room_lookup.building_id, actor=actor)
    room = get_object_or_404(
        Room.objects.select_for_update(),
        pk=room_lookup.id,
        building=building,
    )
    from maintenance.models import MaintenanceRequest

    if MaintenanceRequest.objects.select_for_update().filter(
        room=room,
        blocks_room=True,
        status__in=[
            MaintenanceRequest.Status.OPEN,
            MaintenanceRequest.Status.IN_PROGRESS,
        ],
    ).exists():
        raise Conflict("This room is blocked by an open maintenance request.")
    if Agreement.objects.filter(
        room=room,
        status__in=[Agreement.Status.RESERVED, Agreement.Status.ACTIVE],
    ).exists():
        raise Conflict("This room is no longer available.")
    return room


@transaction.atomic
def onboard(*, data, actor, request):
    room = locked_room(data['room_id'], actor)
    if 'tenant' in data:
        tenant = register_tenant(data=data['tenant'], actor=actor, request=request)
    else:
        tenant = locked_tenant(data['tenant_id'], actor)
    assignment = TenantBuildingAssignment.objects.select_for_update().filter(
        tenant=tenant, building=room.building, ended_at__isnull=True,
    ).first()
    if not assignment:
        assignment = start_assignment(tenant, room.building, actor, request)
    return save_agreement(room, assignment, data, actor, request)


@transaction.atomic
def create_agreement(*, data, actor, request):
    room = locked_room(data['room_id'], actor)
    assignment = get_object_or_404(
        TenantBuildingAssignment.objects.select_for_update(),
        pk=data['tenant_assignment_id'], building=room.building, ended_at__isnull=True,
    )
    return save_agreement(room, assignment, data, actor, request)


def save_agreement(room, assignment, data, actor, request):
    today = timezone.localdate()
    if data["start_date"] < today and data["action"] == "reserve":
        raise ValidationError({"start_date": "A reservation cannot start in the past."})

    actual_start_date = None
    checked_in_by = None
    agreement_status = Agreement.Status.RESERVED
    if data["action"] == "check_in":
        actual_start_date = data.get("actual_start_date", today)
        if actual_start_date > today:
            raise ValidationError({"actual_start_date": "Check-in cannot be in the future."})
        if actual_start_date < data["start_date"]:
            raise ValidationError(
                {"actual_start_date": "Check-in cannot precede the agreement start date."}
            )
        if actual_start_date > data["end_date"]:
            raise ValidationError({"actual_start_date": "Check-in must be within the term."})
        agreement_status = Agreement.Status.ACTIVE
        checked_in_by = actor

    try:
        agreement = Agreement.objects.create(
            tenant_assignment=assignment,
            room=room,
            status=agreement_status,
            start_date=data["start_date"],
            end_date=data["end_date"],
            actual_start_date=actual_start_date,
            monthly_rent=data["monthly_rent"],
            deposit=data["deposit"],
            checked_in_by_manager=checked_in_by,
            created_by=actor,
            updated_by=actor,
        )
    except IntegrityError as error:
        raise Conflict("This room was assigned by another request.") from error

    if agreement.status == Agreement.Status.ACTIVE:
        from finance.services import generate_rent_charges

        generate_rent_charges(agreement=agreement, actor=actor, request=request)

    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.CREATE,
        table_name=Agreement._meta.db_table,
        record_id=agreement.id,
        after=agreement_snapshot(agreement),
    )
    return agreement


def locked_scoped_agreement(*, agreement_id, actor):
    ensure_manager(actor)
    lookup = get_object_or_404(
        Agreement.objects.select_related('room'), pk=agreement_id, room__building__manager=actor,
    )
    building = locked_managed_building(
        building_id=lookup.room.building_id, actor=actor, require_active=False,
    )
    room = get_object_or_404(Room.objects.select_for_update(), pk=lookup.room_id, building=building)
    agreement = get_object_or_404(
        Agreement.objects.select_for_update().select_related(
            "room__building", "tenant_assignment"
        ),
        pk=agreement_id,
        room=room,
    )
    return agreement


@transaction.atomic
def check_in_agreement(*, agreement_id, actual_start_date, actor, request):
    agreement = locked_scoped_agreement(agreement_id=agreement_id, actor=actor)
    if agreement.status != Agreement.Status.RESERVED:
        raise Conflict("Only a reservation can be checked in.")
    if agreement.room.building.operational_status != Building.OperationalStatus.ACTIVE:
        raise ValidationError({"building": "This building is shut down."})
    from maintenance.models import MaintenanceRequest

    if MaintenanceRequest.objects.select_for_update().filter(
        room_id=agreement.room_id,
        blocks_room=True,
        status__in=[
            MaintenanceRequest.Status.OPEN,
            MaintenanceRequest.Status.IN_PROGRESS,
        ],
    ).exists():
        raise Conflict("This room is blocked by an open maintenance request.")

    actual_start_date = actual_start_date or timezone.localdate()
    if actual_start_date > timezone.localdate():
        raise ValidationError({"date": "Check-in cannot be in the future."})
    if actual_start_date < agreement.start_date:
        raise ValidationError({"date": "Check-in cannot precede the agreement start date."})
    if actual_start_date > agreement.end_date:
        raise ValidationError({"date": "Check-in must be within the agreement term."})

    before = agreement_snapshot(agreement)
    agreement.status = Agreement.Status.ACTIVE
    agreement.actual_start_date = actual_start_date
    agreement.checked_in_by_manager = actor
    agreement.updated_by = actor
    agreement.save(
        update_fields=(
            "status",
            "actual_start_date",
            "checked_in_by_manager",
            "updated_by",
            "updated_at",
        )
    )
    from finance.services import generate_rent_charges

    generate_rent_charges(agreement=agreement, actor=actor, request=request)
    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        table_name=Agreement._meta.db_table,
        record_id=agreement.id,
        before=before,
        after=agreement_snapshot(agreement),
    )
    return agreement


@transaction.atomic
def cancel_agreement(*, agreement_id, actor, request):
    agreement = locked_scoped_agreement(agreement_id=agreement_id, actor=actor)
    if agreement.status != Agreement.Status.RESERVED:
        raise Conflict("Only a reservation can be cancelled.")

    before = agreement_snapshot(agreement)
    agreement.status = Agreement.Status.CANCELLED
    agreement.cancelled_at = timezone.now()
    agreement.cancelled_by_manager = actor
    agreement.updated_by = actor
    agreement.save(
        update_fields=(
            "status",
            "cancelled_at",
            "cancelled_by_manager",
            "updated_by",
            "updated_at",
        )
    )
    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        table_name=Agreement._meta.db_table,
        record_id=agreement.id,
        before=before,
        after=agreement_snapshot(agreement),
    )
    return agreement


@transaction.atomic
def renew_agreement(*, agreement_id, new_end_date, actor, request):
    agreement = locked_scoped_agreement(agreement_id=agreement_id, actor=actor)
    if agreement.status != Agreement.Status.ACTIVE:
        raise Conflict("Only an active agreement can be renewed.")
    if new_end_date <= agreement.end_date:
        raise ValidationError({"new_end_date": "Must be after the current end date."})

    previous_end_date = agreement.end_date
    before = agreement_snapshot(agreement)
    renewal = AgreementRenewal.objects.create(
        agreement=agreement,
        previous_end_date=previous_end_date,
        new_end_date=new_end_date,
        monthly_rent=agreement.monthly_rent,
        renewed_by_manager=actor,
        created_by=actor,
        updated_by=actor,
    )
    agreement.end_date = new_end_date
    agreement.updated_by = actor
    agreement.save(update_fields=("end_date", "updated_by", "updated_at"))
    from finance.services import generate_rent_charges

    generate_rent_charges(agreement=agreement, actor=actor, request=request)
    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        table_name=Agreement._meta.db_table,
        record_id=agreement.id,
        before=before,
        after=agreement_snapshot(agreement),
    )
    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.CREATE,
        table_name=AgreementRenewal._meta.db_table,
        record_id=renewal.id,
        after={
            "agreementId": agreement.id,
            "previousEndDate": str(previous_end_date),
            "newEndDate": str(new_end_date),
            "monthlyRent": str(agreement.monthly_rent),
            "renewedByManagerId": actor.id,
        },
    )
    return agreement


@transaction.atomic
def checkout_agreement(*, agreement_id, actual_end_date, actor, request):
    agreement = locked_scoped_agreement(agreement_id=agreement_id, actor=actor)
    if agreement.status != Agreement.Status.ACTIVE:
        raise Conflict("Only an active agreement can be checked out.")

    actual_end_date = actual_end_date or timezone.localdate()
    if actual_end_date > timezone.localdate():
        raise ValidationError({"date": "Checkout cannot be in the future."})
    if actual_end_date < agreement.actual_start_date:
        raise ValidationError({"date": "Checkout cannot precede check-in."})

    before = agreement_snapshot(agreement)
    agreement.status = Agreement.Status.CHECKED_OUT
    agreement.actual_end_date = actual_end_date
    agreement.checked_out_at = timezone.now()
    agreement.checked_out_by_manager = actor
    agreement.updated_by = actor
    agreement.save(
        update_fields=(
            "status",
            "actual_end_date",
            "checked_out_at",
            "checked_out_by_manager",
            "updated_by",
            "updated_at",
        )
    )
    from finance.services import cancel_future_rent_charges

    cancel_future_rent_charges(
        agreement=agreement,
        checkout_date=actual_end_date,
        actor=actor,
        request=request,
    )
    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.UPDATE,
        table_name=Agreement._meta.db_table,
        record_id=agreement.id,
        before=before,
        after=agreement_snapshot(agreement),
    )
    return agreement
