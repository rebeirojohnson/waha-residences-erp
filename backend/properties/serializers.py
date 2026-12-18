from rest_framework import serializers

from accounts.models import User

from .models import Building, Room


MAX_ID = 2**63 - 1


def filter_id(params, key):
    raw = params.get(key, "").strip()
    if not raw:
        return None
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 19 or not 0 < int(raw) <= MAX_ID:
        raise serializers.ValidationError({key: "Enter a positive integer ID."})
    return int(raw)


class AssignmentSerializer(serializers.Serializer):
    managerId = serializers.IntegerField(min_value=1, max_value=MAX_ID)
    previousManagerId = serializers.IntegerField(min_value=1, max_value=MAX_ID, required=False)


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
    building_status = serializers.CharField(source="building.operational_status", read_only=True)
    status = serializers.SerializerMethodField()

    class Meta:
        model = Room
        fields = (
            "id",
            "building",
            "building_code",
            "building_status",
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
