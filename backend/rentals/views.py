from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Subquery, Value
from django.shortcuts import get_object_or_404
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from accounts.audit import write_audit_log
from accounts.models import AuditLog, User

from .models import Agreement, Tenant, TenantBuildingAssignment
from .serializers import (
    AgreementCreateSerializer,
    AgreementListSerializer,
    AgreementRenewalSerializer,
    AgreementSerializer,
    DateActionSerializer,
    OnboardSerializer,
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
    locked_managed_building,
    onboard,
    register_tenant,
    renew_agreement,
    scoped_tenants,
    tenant_snapshot,
)


def filter_id(request, key):
    value = request.query_params.get(key, '').strip()
    if value:
        return serializers.IntegerField(min_value=1, max_value=2**63 - 1).run_validation(value)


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
    )
    if user.role == User.Role.OWNER:
        return queryset
    return queryset.filter(room__building__manager=user)


class TenantViewSet(viewsets.ModelViewSet):
    lookup_value_regex = r"[0-9]+"
    serializer_class = TenantSerializer
    http_method_names = ("get", "post", "patch", "head", "options")

    def get_queryset(self):
        user = self.request.user
        history = scoped_assignments(user).filter(tenant_id=OuterRef('pk'))
        current = history.filter(ended_at__isnull=True)
        any_history = TenantBuildingAssignment.all_objects.filter(tenant_id=OuterRef('pk'))
        queryset = scoped_tenants(user).annotate(
            current_building=Subquery(current.values('building_id')[:1]),
            can_edit=(Exists(current) | ~Exists(any_history)) if user.role == User.Role.MANAGER else Value(False),
        )
        building_id = filter_id(self.request, 'building')
        if building_id:
            queryset = queryset.filter(Exists(history.filter(building_id=building_id)))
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
        tenant = register_tenant(data=serializer.validated_data, actor=request.user, request=request)
        return Response(self.get_serializer(tenant).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        ensure_manager(request.user)
        with transaction.atomic():
            current = TenantBuildingAssignment.objects.filter(
                tenant_id=kwargs["pk"], building__manager=request.user, ended_at__isnull=True,
            )
            building_id = current.values_list("building_id", flat=True).first()
            if building_id:
                locked_managed_building(building_id=building_id, actor=request.user, require_active=False)
            tenant = get_object_or_404(
                scoped_tenants(request.user).select_for_update(),
                pk=kwargs["pk"],
            )
            may_update = building_id and current.filter(building_id=building_id).exists()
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
        ensure_manager(request.user)
        building_id = serializers.IntegerField(min_value=1).run_validation(request.data.get('buildingId'))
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
    lookup_value_regex = r"[0-9]+"
    serializer_class = TenantAssignmentSerializer

    def get_queryset(self):
        queryset = scoped_assignments(self.request.user)
        tenant_id = filter_id(self.request, 'tenant')
        building_id = filter_id(self.request, 'building')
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
    lookup_value_regex = r"[0-9]+"
    serializer_class = AgreementSerializer

    def get_serializer_class(self):
        return AgreementListSerializer if self.action == "list" else AgreementSerializer

    def get_queryset(self):
        queryset = scoped_agreements(self.request.user)
        building_id = filter_id(self.request, 'building')
        room_id = filter_id(self.request, 'room')
        tenant_id = filter_id(self.request, 'tenant')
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
            queryset = queryset.filter(end_date__lte=serializers.DateField().run_validation(ending_before))
        return queryset.order_by("-start_date", "-id")

    @action(detail=False, methods=('post',))
    def onboard(self, request):
        ensure_manager(request.user)
        serializer = OnboardSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        agreement = onboard(data=serializer.validated_data, actor=request.user, request=request)
        return Response(self.get_serializer(agreement).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=('get',))
    def renewals(self, request, pk=None):
        agreement = get_object_or_404(scoped_agreements(request.user), pk=pk)
        page = self.paginate_queryset(agreement.renewals.all())
        return self.get_paginated_response(AgreementRenewalSerializer(page, many=True).data)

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
