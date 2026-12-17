from decimal import Decimal

from rest_framework import serializers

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
        try:
            return obj.expense.id
        except MaintenanceRequest.expense.RelatedObjectDoesNotExist:
            return None


class MaintenanceCreateSerializer(serializers.Serializer):
    room_id = serializers.IntegerField(min_value=1)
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


class MaintenanceCompleteSerializer(serializers.Serializer):
    actual_cost = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=Decimal("0"),
    )
