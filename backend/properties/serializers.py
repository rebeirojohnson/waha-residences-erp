from rest_framework import serializers

from accounts.models import User

from .models import Building, Room


class ManagerSummarySerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ("id", "username", "full_name", "email", "phone_number")

    def get_full_name(self, obj):
        return obj.get_full_name()


class BuildingSerializer(serializers.ModelSerializer):
    manager = ManagerSummarySerializer(read_only=True)

    class Meta:
        model = Building
        fields = (
            "id",
            "code",
            "name",
            "address",
            "latitude",
            "longitude",
            "operational_status",
            "manager",
            "created_at",
            "updated_at",
        )


class RoomSerializer(serializers.ModelSerializer):
    building_code = serializers.CharField(source="building.code", read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = Room
        fields = (
            "id",
            "building",
            "building_code",
            "floor",
            "number",
            "status",
            "created_at",
            "updated_at",
        )

    def get_status(self, obj):
        if getattr(obj, "has_blocking_maintenance", False):
            return "under_maintenance"
        if getattr(obj, "has_active_agreement", False):
            return "occupied"
        if getattr(obj, "has_reserved_agreement", False):
            return "reserved"
        return "available"
