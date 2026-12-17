from django.contrib import admin

from .models import Building, Room


@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "manager",
        "operational_status",
        "deleted_at",
    )
    list_filter = ("operational_status", "deleted_at")
    search_fields = ("code", "name", "address", "manager__username")
    readonly_fields = ("created_at", "updated_at", "deleted_at", "deleted_by")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("number", "building", "floor", "deleted_at")
    list_filter = ("building", "floor", "deleted_at")
    search_fields = ("number", "building__code", "building__name")
    readonly_fields = ("created_at", "updated_at", "deleted_at", "deleted_by")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False
