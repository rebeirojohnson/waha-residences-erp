from uuid import uuid4

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q

from common.models import AuditedSoftDeleteModel
from properties.models import Building
from rentals.models import Agreement


def generate_charge_reference():
    return f"RCH-{uuid4().hex[:12].upper()}"


def generate_payment_reference():
    return f"PAY-{uuid4().hex[:12].upper()}"


def generate_deposit_transaction_reference():
    return f"DEP-{uuid4().hex[:12].upper()}"


def generate_expense_reference():
    return f"EXP-{uuid4().hex[:12].upper()}"


class ExpenseCategory(AuditedSoftDeleteModel):
    code = models.CharField(
        max_length=30,
        unique=True,
        validators=[
            RegexValidator(
                regex=r"^[A-Z0-9_]+$",
                message="Use uppercase letters, numbers, and underscores only.",
            )
        ],
    )
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name", "id")
        indexes = [
            models.Index(
                fields=("is_active", "name"),
                name="expense_category_active_idx",
            )
        ]

    def __str__(self):
        return self.name


class RentCharge(AuditedSoftDeleteModel):
    charge_reference = models.CharField(
        max_length=24,
        unique=True,
        default=generate_charge_reference,
        editable=False,
    )
    agreement = models.ForeignKey(
        Agreement,
        on_delete=models.PROTECT,
        related_name="rent_charges",
    )
    due_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="rent_charges_cancelled",
    )
    cancellation_reason = models.CharField(max_length=30, null=True, blank=True)

    class Meta:
        ordering = ("due_date", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("agreement", "due_date"),
                name="rent_charge_unique_due_date",
            ),
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="rent_charge_positive_amount",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        cancelled_at__isnull=True,
                        cancelled_by_manager__isnull=True,
                        cancellation_reason__isnull=True,
                    )
                    | Q(
                        cancelled_at__isnull=False,
                        cancelled_by_manager__isnull=False,
                        cancellation_reason="checkout",
                    )
                ),
                name="rent_charge_valid_cancellation",
            ),
        ]
        indexes = [
            models.Index(
                fields=("due_date", "cancelled_at"),
                name="rent_charge_due_active_idx",
            )
        ]

    def __str__(self):
        return self.charge_reference


class Payment(AuditedSoftDeleteModel):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        BANK_TRANSFER = "bank_transfer", "Bank transfer"
        CARD = "card", "Card"
        OTHER = "other", "Other"

    payment_reference = models.CharField(
        max_length=24,
        unique=True,
        default=generate_payment_reference,
        editable=False,
    )
    rent_charge = models.ForeignKey(
        RentCharge,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=Method.choices)
    request_key = models.UUIDField(unique=True)
    received_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="rent_payments_received",
    )
    notes = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        ordering = ("-payment_date", "-id")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="payment_positive_amount",
            ),
            models.CheckConstraint(
                condition=Q(
                    payment_method__in=["cash", "bank_transfer", "card", "other"]
                ),
                name="payment_valid_method",
            ),
        ]
        indexes = [
            models.Index(
                fields=("rent_charge", "payment_date"),
                name="payment_charge_date_idx",
            ),
            models.Index(
                fields=("payment_date", "deleted_at"),
                name="payment_date_active_idx",
            ),
        ]

    def __str__(self):
        return self.payment_reference


class DepositTransaction(AuditedSoftDeleteModel):
    class Type(models.TextChoices):
        COLLECTED = "collected", "Collected"
        REFUNDED = "refunded", "Refunded"
        WITHHELD = "withheld", "Withheld"

    transaction_reference = models.CharField(
        max_length=24,
        unique=True,
        default=generate_deposit_transaction_reference,
        editable=False,
    )
    agreement = models.ForeignKey(
        Agreement,
        on_delete=models.PROTECT,
        related_name="deposit_transactions",
    )
    transaction_type = models.CharField(max_length=20, choices=Type.choices)
    transaction_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    payment_method = models.CharField(
        max_length=20,
        choices=Payment.Method.choices,
        null=True,
        blank=True,
    )
    request_key = models.UUIDField(unique=True)
    processed_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="deposit_transactions_processed",
    )
    notes = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        ordering = ("-transaction_date", "-id")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="deposit_transaction_positive_amount",
            ),
            models.CheckConstraint(
                condition=Q(transaction_type__in=["collected", "refunded", "withheld"]),
                name="deposit_transaction_valid_type",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        transaction_type__in=["collected", "refunded"],
                        payment_method__in=["cash", "bank_transfer", "card", "other"],
                    )
                    | Q(transaction_type="withheld", payment_method__isnull=True)
                ),
                name="deposit_transaction_valid_method",
            ),
        ]
        indexes = [
            models.Index(
                fields=("agreement", "transaction_date"),
                name="deposit_agreement_date_idx",
            ),
            models.Index(
                fields=("transaction_date", "transaction_type"),
                name="deposit_date_type_idx",
            ),
        ]

    def __str__(self):
        return self.transaction_reference


class Expense(AuditedSoftDeleteModel):
    expense_reference = models.CharField(
        max_length=24,
        unique=True,
        default=generate_expense_reference,
        editable=False,
    )
    building = models.ForeignKey(
        Building,
        on_delete=models.PROTECT,
        related_name="expenses",
    )
    category = models.ForeignKey(
        ExpenseCategory,
        on_delete=models.PROTECT,
        related_name="expenses",
    )
    expense_date = models.DateField()
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    description = models.CharField(max_length=500)
    recorded_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="expenses_recorded",
    )
    maintenance_request = models.OneToOneField(
        "maintenance.MaintenanceRequest",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="expense",
    )

    class Meta:
        ordering = ("-expense_date", "-id")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="expense_positive_amount",
            )
        ]
        indexes = [
            models.Index(
                fields=("building", "expense_date"),
                name="expense_building_date_idx",
            ),
            models.Index(
                fields=("category", "expense_date"),
                name="expense_category_date_idx",
            ),
        ]

    def __str__(self):
        return self.expense_reference
