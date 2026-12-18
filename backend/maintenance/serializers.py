from decimal import Decimal

from rest_framework import serializers

from properties.serializers import MAX_ID

from .models import MaintenanceRequest


class MaintenanceRequestSerializer(serializers.ModelSerializer):
    building_id = serializers.IntegerField(source="room.building_id", read_only=True)
    building_code = serializers.CharField(source="room.building.code", read_only=True)
    room_number = serializers.CharField(source="room.number", read_only=True)
    expense_id = serializers.SerializerMethodField()

    class Meta:
        model = MaintenanceRequest
        fields = (
            "id",
            "request_reference",
            "room",
            "room_number",
            "building_id",
            "building_code",
            "description",
            "priority",
            "assignee",
            "status",
            "blocks_room",
            "estimated_cost",
            "actual_cost",
            "started_at",
            "completed_at",
            "completed_by_manager",
            "expense_id",
            "created_at",
            "updated_at",
        )

    def get_expense_id(self, obj):
        expense = getattr(obj, "expense", None)
        if expense and expense.deleted_at is None and expense.building_id == obj.room.building_id:
            return expense.pk
        return None


class MaintenanceInputSerializer(serializers.Serializer):
    def validate(self, attrs):
        unknown = self.initial_data.keys() - self.fields.keys()
        if unknown:
            raise serializers.ValidationError({key: "Unexpected field." for key in unknown})
        return attrs


class MaintenanceCreateSerializer(MaintenanceInputSerializer):
    room_id = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    description = serializers.CharField(max_length=1000)
    priority = serializers.ChoiceField(choices=MaintenanceRequest.Priority.choices)
    assignee = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    blocks_room = serializers.BooleanField(default=False)
    estimated_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0"),
        required=False,
        allow_null=True,
    )


class MaintenanceCompleteSerializer(MaintenanceInputSerializer):
    actual_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0"),
    )
