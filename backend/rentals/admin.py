from django.contrib import admin

from .models import Agreement, AgreementRenewal, Tenant, TenantBuildingAssignment


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = (
        "tenant_reference",
        "first_name",
        "last_name",
        "phone_number",
        "identity_type",
        "deleted_at",
    )
    list_filter = ("identity_type", "deleted_at")
    search_fields = (
        "tenant_reference",
        "first_name",
        "last_name",
        "email",
        "phone_number",
        "identity_number",
    )
    readonly_fields = (
        "tenant_reference",
        "created_at",
        "updated_at",
        "deleted_at",
        "deleted_by",
    )

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TenantBuildingAssignment)
class TenantBuildingAssignmentAdmin(admin.ModelAdmin):
    list_display = (
        "tenant",
        "building",
        "assigned_by_manager",
        "started_at",
        "ended_at",
    )
    list_filter = ("building", "ended_at", "deleted_at")
    search_fields = (
        "tenant__tenant_reference",
        "tenant__first_name",
        "tenant__last_name",
        "building__code",
        "assigned_by_manager__username",
    )
    readonly_fields = ("created_at", "updated_at", "deleted_at", "deleted_by")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Agreement)
class AgreementAdmin(admin.ModelAdmin):
    list_display = (
        "agreement_reference",
        "tenant_assignment",
        "room",
        "status",
        "start_date",
        "end_date",
    )
    list_filter = ("status", "start_date", "end_date", "deleted_at")
    search_fields = (
        "agreement_reference",
        "tenant_assignment__tenant__tenant_reference",
        "tenant_assignment__tenant__first_name",
        "tenant_assignment__tenant__last_name",
        "room__building__code",
        "room__number",
    )
    readonly_fields = (
        "agreement_reference",
        "created_at",
        "updated_at",
        "deleted_at",
        "deleted_by",
    )

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AgreementRenewal)
class AgreementRenewalAdmin(admin.ModelAdmin):
    list_display = (
        "agreement",
        "previous_end_date",
        "new_end_date",
        "monthly_rent",
        "renewed_by_manager",
        "renewed_at",
    )
    search_fields = (
        "agreement__agreement_reference",
        "renewed_by_manager__username",
    )
    readonly_fields = ("created_at", "updated_at", "deleted_at", "deleted_by")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False
