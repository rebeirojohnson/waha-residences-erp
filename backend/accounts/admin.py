from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import AuditLog, User


@admin.register(User)
class AccountAdmin(UserAdmin):
    list_display = (
        "username",
        "email",
        "phone_number",
        "role",
        "is_active",
        "deleted_at",
    )
    list_filter = ("role", "is_active", "deleted_at")
    search_fields = ("username", "email", "phone_number", "first_name", "last_name")
    fieldsets = UserAdmin.fieldsets + (
        (
            "Waha account",
            {
                "fields": (
                    "phone_number",
                    "role",
                    "created_by",
                    "updated_by",
                    "deleted_at",
                    "deleted_by",
                )
            },
        ),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Waha account", {"fields": ("email", "phone_number", "role")}),
    )
    readonly_fields = ("created_at", "updated_at", "deleted_at")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("occurred_at", "actor", "action", "table_name", "record_id")
    list_filter = ("action", "table_name")
    search_fields = ("actor__username", "table_name", "record_id", "request_id")
    readonly_fields = (
        "actor",
        "action",
        "table_name",
        "record_id",
        "before_data",
        "after_data",
        "occurred_at",
        "request_id",
        "ip_address",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False
