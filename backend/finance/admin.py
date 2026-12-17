from django.contrib import admin

from .models import DepositTransaction, Expense, ExpenseCategory, Payment, RentCharge


@admin.register(RentCharge)
class RentChargeAdmin(admin.ModelAdmin):
    list_display = (
        "charge_reference",
        "agreement",
        "due_date",
        "amount",
        "cancelled_at",
    )
    list_filter = ("due_date", "cancelled_at")
    search_fields = ("charge_reference", "agreement__agreement_reference")
    readonly_fields = (
        "charge_reference",
        "agreement",
        "due_date",
        "amount",
        "cancelled_at",
        "cancelled_by_manager",
        "cancellation_reason",
        "created_at",
        "created_by",
        "updated_at",
        "updated_by",
        "deleted_at",
        "deleted_by",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "payment_reference",
        "rent_charge",
        "payment_date",
        "amount",
        "payment_method",
        "received_by_manager",
    )
    list_filter = ("payment_method", "payment_date")
    search_fields = (
        "payment_reference",
        "rent_charge__charge_reference",
        "rent_charge__agreement__agreement_reference",
        "request_key",
    )
    readonly_fields = (
        "payment_reference",
        "rent_charge",
        "payment_date",
        "amount",
        "payment_method",
        "request_key",
        "received_by_manager",
        "notes",
        "created_at",
        "created_by",
        "updated_at",
        "updated_by",
        "deleted_at",
        "deleted_by",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DepositTransaction)
class DepositTransactionAdmin(admin.ModelAdmin):
    list_display = (
        "transaction_reference",
        "agreement",
        "transaction_type",
        "transaction_date",
        "amount",
        "processed_by_manager",
    )
    list_filter = ("transaction_type", "transaction_date")
    search_fields = (
        "transaction_reference",
        "agreement__agreement_reference",
        "request_key",
    )
    readonly_fields = (
        "transaction_reference",
        "agreement",
        "transaction_type",
        "transaction_date",
        "amount",
        "payment_method",
        "request_key",
        "processed_by_manager",
        "notes",
        "created_at",
        "created_by",
        "updated_at",
        "updated_by",
        "deleted_at",
        "deleted_by",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "is_active", "deleted_at")
    list_filter = ("is_active", "deleted_at")
    search_fields = ("code", "name", "description")
    readonly_fields = ("created_at", "updated_at", "deleted_at", "deleted_by")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = (
        "expense_reference",
        "building",
        "category",
        "expense_date",
        "amount",
        "recorded_by_manager",
    )
    list_filter = ("building", "category", "expense_date")
    search_fields = (
        "expense_reference",
        "building__code",
        "category__code",
        "description",
    )
    readonly_fields = (
        "expense_reference",
        "building",
        "category",
        "expense_date",
        "amount",
        "description",
        "recorded_by_manager",
        "maintenance_request",
        "created_at",
        "created_by",
        "updated_at",
        "updated_by",
        "deleted_at",
        "deleted_by",
    )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return request.method in ("GET", "HEAD", "OPTIONS")

    def has_delete_permission(self, request, obj=None):
        return False
