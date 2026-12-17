from django.contrib import admin

from .models import MaintenanceRequest


@admin.register(MaintenanceRequest)
class MaintenanceRequestAdmin(admin.ModelAdmin):
    list_display = (
        "request_reference",
        "room",
        "priority",
        "status",
        "blocks_room",
        "assignee",
    )
    list_filter = ("status", "priority", "blocks_room", "room__building")
    search_fields = (
        "request_reference",
        "room__building__code",
        "room__number",
        "description",
        "assignee",
    )
    readonly_fields = ("created_at", "updated_at", "deleted_at", "deleted_by")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False
