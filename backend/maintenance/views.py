from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from accounts.models import User
from properties.serializers import filter_id

from .models import MaintenanceRequest
from .serializers import (
    MaintenanceCompleteSerializer,
    MaintenanceCreateSerializer,
    MaintenanceRequestSerializer,
)
from .services import (
    complete_maintenance_request,
    create_maintenance_request,
    ensure_manager,
    start_maintenance_request,
)


class MaintenanceRequestViewSet(viewsets.ReadOnlyModelViewSet):
    lookup_value_regex = r"[0-9]{1,19}"
    serializer_class = MaintenanceRequestSerializer

    def check_permissions(self, request):
        super().check_permissions(request)
        if request.method == "POST":
            ensure_manager(request.user)

    def get_queryset(self):
        queryset = MaintenanceRequest.objects.filter(
            room__deleted_at__isnull=True, room__building__deleted_at__isnull=True,
        ).select_related("room__building", "expense")
        if self.request.user.role != User.Role.OWNER:
            queryset = queryset.filter(room__building__manager=self.request.user)
        building_id = filter_id(self.request.query_params, "building")
        room_id = filter_id(self.request.query_params, "room")
        status_value = self.request.query_params.get("status", "").strip()
        priority = self.request.query_params.get("priority", "").strip()
        search = self.request.query_params.get("search", "").strip()
        if building_id:
            queryset = queryset.filter(room__building_id=building_id)
        if room_id:
            queryset = queryset.filter(room_id=room_id)
        if status_value:
            if status_value not in MaintenanceRequest.Status.values:
                raise ValidationError({"status": "Invalid maintenance status."})
            queryset = queryset.filter(status=status_value)
        if priority:
            if priority not in MaintenanceRequest.Priority.values:
                raise ValidationError({"priority": "Invalid priority."})
            queryset = queryset.filter(priority=priority)
        for key, condition in (
            ("blocking", Q(blocks_room=True)),
            ("unresolved", Q(status__in=[MaintenanceRequest.Status.OPEN, MaintenanceRequest.Status.IN_PROGRESS])),
            ("important", Q(priority__in=[MaintenanceRequest.Priority.HIGH, MaintenanceRequest.Priority.URGENT])),
        ):
            value = self.request.query_params.get(key, "").strip().lower()
            if value:
                if value not in ("true", "false"):
                    raise ValidationError({key: "Use true or false."})
                queryset = queryset.filter(condition if value == "true" else ~condition)
        if search:
            queryset = queryset.filter(
                Q(request_reference__icontains=search)
                | Q(room__number__icontains=search)
                | Q(description__icontains=search)
                | Q(assignee__icontains=search)
            )
        return queryset.order_by("-created_at", "-id")

    def create(self, request, *args, **kwargs):
        input_serializer = MaintenanceCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        maintenance_request = create_maintenance_request(
            data=input_serializer.validated_data,
            actor=request.user,
            request=request,
        )
        return Response(
            self.get_serializer(maintenance_request).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=("post",))
    def start(self, request, pk=None):
        maintenance_request = start_maintenance_request(
            request_id=pk,
            actor=request.user,
            request=request,
        )
        return Response(self.get_serializer(maintenance_request).data)

    @action(detail=True, methods=("post",))
    def complete(self, request, pk=None):
        input_serializer = MaintenanceCompleteSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        maintenance_request, created = complete_maintenance_request(
            request_id=pk,
            actual_cost=input_serializer.validated_data["actual_cost"],
            actor=request.user,
            request=request,
        )
        return Response(
            self.get_serializer(maintenance_request).data,
            status=status.HTTP_200_OK,
        )
