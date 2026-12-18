from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.audit import write_audit_log
from accounts.models import AuditLog, User
from rentals.exceptions import Conflict

from .models import Building


@transaction.atomic
def reassign_building(*, building_id, manager_id, actor, request, previous_manager_id=None):
    if actor.role != User.Role.OWNER or not actor.is_active or actor.deleted_at is not None:
        raise PermissionDenied("Only an active owner can reassign buildings.")

    building = get_object_or_404(
        Building.objects.select_for_update(),
        pk=building_id,
    )
    if previous_manager_id is not None and building.manager_id != previous_manager_id:
        raise Conflict("The assignment changed. Refresh and confirm the current manager.")
    manager = get_object_or_404(
        User.objects.select_for_update(),
        pk=manager_id,
        role=User.Role.MANAGER,
        is_active=True,
    )

    if building.manager_id == manager.id:
        raise ValidationError({"managerId": "This manager is already assigned."})

    previous_manager_id = building.manager_id
    building.manager = manager
    building.updated_by = actor
    building.save(update_fields=("manager", "updated_by", "updated_at"))

    write_audit_log(
        request=request,
        actor=actor,
        action=AuditLog.Action.REASSIGN,
        table_name=Building._meta.db_table,
        record_id=building.id,
        before={"managerId": previous_manager_id},
        after={"managerId": manager.id},
    )
    return building
