from decimal import Decimal

from rest_framework import serializers

from .models import Agreement, AgreementRenewal, Tenant, TenantBuildingAssignment


class TenantSerializer(serializers.ModelSerializer):
    current_building = serializers.IntegerField(read_only=True)
    can_edit = serializers.BooleanField(read_only=True)

    class Meta:
        model = Tenant
        fields = (
            "id",
            "tenant_reference",
            "current_building",
            "can_edit",
            "first_name",
            "last_name",
            "email",
            "phone_number",
            "identity_type",
            "identity_number",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "tenant_reference", "created_at", "updated_at")


class TenantSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = ("id", "tenant_reference", "first_name", "last_name", "phone_number")


class TenantAssignmentSerializer(serializers.ModelSerializer):
    tenant = TenantSummarySerializer(read_only=True)
    building_code = serializers.CharField(source="building.code", read_only=True)
    assigned_by_manager_name = serializers.CharField(
        source="assigned_by_manager.get_full_name", read_only=True
    )
    exited_by_manager_name = serializers.CharField(
        source="exited_by_manager.get_full_name", read_only=True
    )

    class Meta:
        model = TenantBuildingAssignment
        fields = (
            "id",
            "tenant",
            "building",
            "building_code",
            "assigned_by_manager",
            "assigned_by_manager_name",
            "exited_by_manager",
            "exited_by_manager_name",
            "started_at",
            "ended_at",
            "created_at",
            "updated_at",
        )


class AgreementRenewalSerializer(serializers.ModelSerializer):
    class Meta:
        model = AgreementRenewal
        fields = (
            "id",
            "previous_end_date",
            "new_end_date",
            "monthly_rent",
            "renewed_by_manager",
            "renewed_at",
        )


class AgreementSerializer(serializers.ModelSerializer):
    tenant = TenantSummarySerializer(source="tenant_assignment.tenant", read_only=True)
    building_id = serializers.IntegerField(source="room.building_id", read_only=True)
    building_code = serializers.CharField(source="room.building.code", read_only=True)
    room_number = serializers.CharField(source="room.number", read_only=True)
    renewals = AgreementRenewalSerializer(many=True, read_only=True)

    class Meta:
        model = Agreement
        fields = (
            "id",
            "agreement_reference",
            "tenant_assignment",
            "tenant",
            "room",
            "room_number",
            "building_id",
            "building_code",
            "status",
            "start_date",
            "end_date",
            "actual_start_date",
            "actual_end_date",
            "monthly_rent",
            "deposit",
            "checked_in_by_manager",
            "cancelled_by_manager",
            "checked_out_by_manager",
            "cancelled_at",
            "checked_out_at",
            "renewals",
            "created_at",
            "updated_at",
        )


class AgreementListSerializer(AgreementSerializer):
    renewals = None

    class Meta(AgreementSerializer.Meta):
        fields = tuple(field for field in AgreementSerializer.Meta.fields if field != "renewals")


class AgreementTermsSerializer(serializers.Serializer):
    room_id = serializers.IntegerField(min_value=1)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    monthly_rent = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )
    deposit = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0"),
        default=Decimal("0"),
    )
    action = serializers.ChoiceField(choices=("reserve", "check_in"))
    actual_start_date = serializers.DateField(required=False)

    def validate(self, attrs):
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError({"end_date": "Must be on or after start date."})
        if attrs["action"] == "reserve" and "actual_start_date" in attrs:
            raise serializers.ValidationError(
                {"actual_start_date": "A reservation cannot have an actual start date."}
            )
        return attrs


class AgreementCreateSerializer(AgreementTermsSerializer):
    tenant_assignment_id = serializers.IntegerField(min_value=1)


class OnboardSerializer(AgreementTermsSerializer):
    tenant = TenantSerializer(required=False)
    tenant_id = serializers.IntegerField(min_value=1, required=False)

    def validate(self, attrs):
        if ("tenant" in attrs) == ("tenant_id" in attrs):
            raise serializers.ValidationError("Provide either a new tenant or an existing tenant ID.")
        return super().validate(attrs)


class DateActionSerializer(serializers.Serializer):
    date = serializers.DateField(required=False)


class RenewalActionSerializer(serializers.Serializer):
    new_end_date = serializers.DateField()
