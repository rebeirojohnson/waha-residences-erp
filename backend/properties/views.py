from django.db.models import Exists, OuterRef, Q
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.models import User
from rentals.models import Agreement
from maintenance.models import MaintenanceRequest

from .models import Building, Room
from .permissions import IsOwner
from .serializers import BuildingSerializer, ManagerSummarySerializer, RoomSerializer
from .services import reassign_building


def scoped_buildings(user):
    queryset = Building.objects.select_related("manager")
    if user.role == User.Role.OWNER:
        return queryset
    return queryset.filter(manager=user)


class BuildingViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = BuildingSerializer

    def get_queryset(self):
        queryset = scoped_buildings(self.request.user)
        search = self.request.query_params.get("search", "").strip()
        status_value = self.request.query_params.get("status", "").strip()
        manager_id = self.request.query_params.get("manager", "").strip()

        if search:
            queryset = queryset.filter(
                Q(code__icontains=search)
                | Q(name__icontains=search)
                | Q(address__icontains=search)
            )
        if status_value:
            if status_value not in Building.OperationalStatus.values:
                raise ValidationError({"status": "Use active or shutdown."})
            queryset = queryset.filter(operational_status=status_value)
        if manager_id:
            if self.request.user.role != User.Role.OWNER:
                return queryset.none()
            queryset = queryset.filter(manager_id=manager_id)
        return queryset.order_by("code", "id")

    @action(detail=True, methods=("patch",), permission_classes=(IsOwner,))
    def assignment(self, request, pk=None):
        manager_id = request.data.get("managerId")
        if not manager_id:
            raise ValidationError({"managerId": "This field is required."})
        building = reassign_building(
            building_id=pk,
            manager_id=manager_id,
            actor=request.user,
            request=request,
        )
        return Response(self.get_serializer(building).data, status=status.HTTP_200_OK)


class RoomViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = RoomSerializer

    def get_queryset(self):
        live_agreements = Agreement.objects.filter(room_id=OuterRef("pk"))
        blocking_requests = MaintenanceRequest.objects.filter(
            room_id=OuterRef("pk"),
            blocks_room=True,
            status__in=[
                MaintenanceRequest.Status.OPEN,
                MaintenanceRequest.Status.IN_PROGRESS,
            ],
        )
        queryset = Room.objects.select_related("building", "building__manager").annotate(
            has_blocking_maintenance=Exists(blocking_requests),
            has_active_agreement=Exists(
                live_agreements.filter(status=Agreement.Status.ACTIVE)
            ),
            has_reserved_agreement=Exists(
                live_agreements.filter(status=Agreement.Status.RESERVED)
            ),
        )
        if self.request.user.role != User.Role.OWNER:
            queryset = queryset.filter(building__manager=self.request.user)

        building_id = self.request.query_params.get("building", "").strip()
        floor = self.request.query_params.get("floor", "").strip()
        search = self.request.query_params.get("search", "").strip()
        status_value = self.request.query_params.get("status", "").strip()
        if building_id:
            queryset = queryset.filter(building_id=building_id)
        if floor:
            try:
                queryset = queryset.filter(floor=int(floor))
            except ValueError as error:
                raise ValidationError({"floor": "Enter a whole number."}) from error
        if search:
            queryset = queryset.filter(number__icontains=search)
        if status_value == "occupied":
            queryset = queryset.filter(
                has_blocking_maintenance=False,
                has_active_agreement=True,
            )
        elif status_value == "reserved":
            queryset = queryset.filter(
                has_blocking_maintenance=False,
                has_active_agreement=False,
                has_reserved_agreement=True,
            )
        elif status_value == "under_maintenance":
            queryset = queryset.filter(has_blocking_maintenance=True)
        elif status_value in ("available", "vacant"):
            queryset = queryset.filter(
                has_blocking_maintenance=False,
                has_active_agreement=False,
                has_reserved_agreement=False,
            )
        elif status_value:
            raise ValidationError(
                {
                    "status": (
                        "Use available, vacant, reserved, occupied, or under_maintenance."
                    )
                }
            )
        return queryset.order_by("building__code", "floor", "number", "id")


class ManagerViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = ManagerSummarySerializer
    permission_classes = (IsOwner,)

    def get_queryset(self):
        return User.objects.filter(role=User.Role.MANAGER, is_active=True).order_by(
            "first_name", "last_name", "id"
        )
