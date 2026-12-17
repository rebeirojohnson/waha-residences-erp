from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from accounts.audit import write_audit_log
from accounts.models import AuditLog, User

from .models import Agreement, Tenant, TenantBuildingAssignment
from .serializers import (
    AgreementCreateSerializer,
    AgreementSerializer,
    DateActionSerializer,
    RenewalActionSerializer,
    TenantAssignmentSerializer,
    TenantSerializer,
)
from .services import (
    assign_tenant_to_building,
    cancel_agreement,
    check_in_agreement,
    checkout_agreement,
    create_agreement,
    ensure_manager,
    exit_tenant_assignment,
    renew_agreement,
    tenant_snapshot,
)


def scoped_tenants(user):
    queryset = Tenant.objects.all()
    if user.role == User.Role.OWNER:
        return queryset
    return queryset.filter(
        Q(building_assignments__building__manager=user)
        | Q(created_by=user, building_assignments__isnull=True)
    ).distinct()


def scoped_assignments(user):
    queryset = TenantBuildingAssignment.objects.select_related(
        "tenant", "building", "assigned_by_manager", "exited_by_manager"
    )
    if user.role == User.Role.OWNER:
        return queryset
    return queryset.filter(building__manager=user)


def scoped_agreements(user):
    queryset = Agreement.objects.select_related(
        "tenant_assignment__tenant",
        "room__building",
        "checked_in_by_manager",
        "cancelled_by_manager",
        "checked_out_by_manager",
    ).prefetch_related("renewals")
    if user.role == User.Role.OWNER:
        return queryset
    return queryset.filter(room__building__manager=user)


class TenantViewSet(viewsets.ModelViewSet):
    serializer_class = TenantSerializer
    http_method_names = ("get", "post", "patch", "head", "options")

    def get_queryset(self):
        queryset = scoped_tenants(self.request.user)
        search = self.request.query_params.get("search", "").strip()
        if search:
            queryset = queryset.filter(
                Q(tenant_reference__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(phone_number__icontains=search)
                | Q(identity_number__icontains=search)
            )
        return queryset.order_by("last_name", "first_name", "id")

    def create(self, request, *args, **kwargs):
        ensure_manager(request.user)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            tenant = serializer.save(created_by=request.user, updated_by=request.user)
            write_audit_log(
                request=request,
                actor=request.user,
                action=AuditLog.Action.CREATE,
                table_name=Tenant._meta.db_table,
                record_id=tenant.id,
                after=tenant_snapshot(tenant),
            )
        return Response(self.get_serializer(tenant).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        ensure_manager(request.user)
        with transaction.atomic():
            tenant = get_object_or_404(
                Tenant.objects.select_for_update(),
                pk=kwargs["pk"],
            )
            may_update = TenantBuildingAssignment.objects.filter(
                tenant=tenant,
                building__manager=request.user,
                ended_at__isnull=True,
            ).exists()
            has_assignments = TenantBuildingAssignment.all_objects.filter(tenant=tenant).exists()
            if not may_update and not (tenant.created_by_id == request.user.id and not has_assignments):
                raise NotFound()

            before = tenant_snapshot(tenant)
            serializer = self.get_serializer(tenant, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            tenant = serializer.save(updated_by=request.user)
            write_audit_log(
                request=request,
                actor=request.user,
                action=AuditLog.Action.UPDATE,
                table_name=Tenant._meta.db_table,
                record_id=tenant.id,
                before=before,
                after=tenant_snapshot(tenant),
            )
        return Response(self.get_serializer(tenant).data)

    @action(detail=True, methods=("post",))
    def assign(self, request, pk=None):
        building_id = request.data.get("buildingId")
        if not building_id:
            raise ValidationError({"buildingId": "This field is required."})
        assignment = assign_tenant_to_building(
            tenant_id=pk,
            building_id=building_id,
            actor=request.user,
            request=request,
        )
        return Response(
            TenantAssignmentSerializer(assignment).data,
            status=status.HTTP_201_CREATED,
        )


class TenantAssignmentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = TenantAssignmentSerializer

    def get_queryset(self):
        queryset = scoped_assignments(self.request.user)
        tenant_id = self.request.query_params.get("tenant", "").strip()
        building_id = self.request.query_params.get("building", "").strip()
        current = self.request.query_params.get("current", "").strip().lower()
        if tenant_id:
            queryset = queryset.filter(tenant_id=tenant_id)
        if building_id:
            queryset = queryset.filter(building_id=building_id)
        if current == "true":
            queryset = queryset.filter(ended_at__isnull=True)
        elif current == "false":
            queryset = queryset.filter(ended_at__isnull=False)
        return queryset.order_by("-started_at", "-id")

    @action(detail=True, methods=("post",))
    def exit(self, request, pk=None):
        assignment = exit_tenant_assignment(
            assignment_id=pk,
            actor=request.user,
            request=request,
        )
        return Response(self.get_serializer(assignment).data)


class AgreementViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AgreementSerializer

    def get_queryset(self):
        queryset = scoped_agreements(self.request.user)
        building_id = self.request.query_params.get("building", "").strip()
        room_id = self.request.query_params.get("room", "").strip()
        tenant_id = self.request.query_params.get("tenant", "").strip()
        status_value = self.request.query_params.get("status", "").strip()
        ending_before = self.request.query_params.get("ending_before", "").strip()
        if building_id:
            queryset = queryset.filter(room__building_id=building_id)
        if room_id:
            queryset = queryset.filter(room_id=room_id)
        if tenant_id:
            queryset = queryset.filter(tenant_assignment__tenant_id=tenant_id)
        if status_value:
            if status_value not in Agreement.Status.values:
                raise ValidationError({"status": "Invalid agreement status."})
            queryset = queryset.filter(status=status_value)
        if ending_before:
            queryset = queryset.filter(end_date__lte=ending_before)
        return queryset.order_by("-start_date", "-id")

    def create(self, request, *args, **kwargs):
        input_serializer = AgreementCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        agreement = create_agreement(
            data=input_serializer.validated_data,
            actor=request.user,
            request=request,
        )
        return Response(self.get_serializer(agreement).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=("post",), url_path="check-in")
    def check_in(self, request, pk=None):
        input_serializer = DateActionSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        agreement = check_in_agreement(
            agreement_id=pk,
            actual_start_date=input_serializer.validated_data.get("date"),
            actor=request.user,
            request=request,
        )
        return Response(self.get_serializer(agreement).data)

    @action(detail=True, methods=("post",))
    def cancel(self, request, pk=None):
        agreement = cancel_agreement(
            agreement_id=pk,
            actor=request.user,
            request=request,
        )
        return Response(self.get_serializer(agreement).data)

    @action(detail=True, methods=("post",))
    def renew(self, request, pk=None):
        input_serializer = RenewalActionSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        agreement = renew_agreement(
            agreement_id=pk,
            new_end_date=input_serializer.validated_data["new_end_date"],
            actor=request.user,
            request=request,
        )
        return Response(self.get_serializer(agreement).data)

    @action(detail=True, methods=("post",))
    def checkout(self, request, pk=None):
        input_serializer = DateActionSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        agreement = checkout_agreement(
            agreement_id=pk,
            actual_end_date=input_serializer.validated_data.get("date"),
            actor=request.user,
            request=request,
        )
        return Response(self.get_serializer(agreement).data)

    @action(detail=True, methods=("post",), url_path="deposit-transactions")
    def deposit_transactions(self, request, pk=None):
        from finance.serializers import (
            DepositTransactionCreateSerializer,
            DepositTransactionSerializer,
        )
        from finance.services import record_deposit_transaction

        input_serializer = DepositTransactionCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        deposit_transaction, created = record_deposit_transaction(
            agreement_id=pk,
            data=input_serializer.validated_data,
            actor=request.user,
            request=request,
        )
        return Response(
            DepositTransactionSerializer(deposit_transaction).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )
