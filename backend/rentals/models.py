from uuid import uuid4

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from common.models import AuditedSoftDeleteModel
from properties.models import Building


def generate_tenant_reference():
    return f"TEN-{uuid4().hex[:12].upper()}"


def generate_agreement_reference():
    return f"AGR-{uuid4().hex[:12].upper()}"


class Tenant(AuditedSoftDeleteModel):
    class IdentityType(models.TextChoices):
        EMIRATES_ID = "emirates_id", "Emirates ID"
        PASSPORT = "passport", "Passport"

    tenant_reference = models.CharField(
        max_length=24,
        unique=True,
        default=generate_tenant_reference,
        editable=False,
    )
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField(null=True, blank=True)
    phone_number = models.CharField(
        max_length=20,
        validators=[
            RegexValidator(
                regex=r"^\+[1-9]\d{7,14}$",
                message="Enter a phone number in E.164 format, for example +971501234567.",
            )
        ],
    )
    identity_type = models.CharField(max_length=20, choices=IdentityType.choices)
    identity_number = models.CharField(max_length=50)

    class Meta:
        ordering = ("last_name", "first_name", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("identity_type", "identity_number"),
                name="tenant_unique_identity",
            ),
            models.CheckConstraint(
                condition=Q(identity_type__in=["emirates_id", "passport"]),
                name="tenant_valid_identity_type",
            ),
        ]
        indexes = [
            models.Index(fields=("phone_number",), name="tenant_phone_idx"),
            models.Index(
                fields=("last_name", "first_name"),
                name="tenant_name_idx",
            ),
        ]

    def __str__(self):
        return f"{self.tenant_reference} - {self.first_name} {self.last_name}"


class TenantBuildingAssignment(AuditedSoftDeleteModel):
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.PROTECT,
        related_name="building_assignments",
    )
    building = models.ForeignKey(
        Building,
        on_delete=models.PROTECT,
        related_name="tenant_assignments",
    )
    assigned_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="tenant_assignments_started",
    )
    exited_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tenant_assignments_ended",
    )
    started_at = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-started_at", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=("tenant",),
                condition=Q(ended_at__isnull=True, deleted_at__isnull=True),
                name="tenant_one_current_building",
            ),
            models.UniqueConstraint(
                fields=("tenant", "building", "started_at"),
                name="tenant_unique_building_assignment",
            ),
            models.CheckConstraint(
                condition=Q(ended_at__isnull=True) | Q(ended_at__gte=models.F("started_at")),
                name="tenant_assignment_valid_dates",
            ),
        ]
        indexes = [
            models.Index(
                fields=("building", "ended_at", "deleted_at"),
                name="tenant_assignment_building_idx",
            ),
            models.Index(
                fields=("tenant", "started_at"),
                name="tenant_assignment_history_idx",
            ),
        ]

    def __str__(self):
        return f"{self.tenant.tenant_reference} / {self.building.code}"


class Agreement(AuditedSoftDeleteModel):
    class Status(models.TextChoices):
        RESERVED = "reserved", "Reserved"
        ACTIVE = "active", "Active"
        CANCELLED = "cancelled", "Cancelled"
        CHECKED_OUT = "checked_out", "Checked out"

    agreement_reference = models.CharField(
        max_length=24,
        unique=True,
        default=generate_agreement_reference,
        editable=False,
    )
    tenant_assignment = models.ForeignKey(
        TenantBuildingAssignment,
        on_delete=models.PROTECT,
        related_name="agreements",
    )
    room = models.ForeignKey(
        "properties.Room",
        on_delete=models.PROTECT,
        related_name="agreements",
    )
    status = models.CharField(max_length=20, choices=Status.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    actual_start_date = models.DateField(null=True, blank=True)
    actual_end_date = models.DateField(null=True, blank=True)
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2)
    deposit = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    checked_in_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="agreements_checked_in",
    )
    cancelled_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="agreements_cancelled",
    )
    checked_out_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="agreements_checked_out",
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-start_date", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=("room",),
                condition=Q(
                    status__in=["reserved", "active"],
                    deleted_at__isnull=True,
                ),
                name="agreement_one_live_per_room",
            ),
            models.CheckConstraint(
                condition=Q(end_date__gte=models.F("start_date")),
                name="agreement_valid_term",
            ),
            models.CheckConstraint(
                condition=Q(monthly_rent__gt=0),
                name="agreement_positive_rent",
            ),
            models.CheckConstraint(
                condition=Q(deposit__gte=0),
                name="agreement_nonnegative_deposit",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["reserved", "active", "cancelled", "checked_out"]),
                name="agreement_valid_status",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="reserved",
                        actual_start_date__isnull=True,
                        actual_end_date__isnull=True,
                        checked_in_by_manager__isnull=True,
                        cancelled_by_manager__isnull=True,
                        checked_out_by_manager__isnull=True,
                        cancelled_at__isnull=True,
                        checked_out_at__isnull=True,
                    )
                    | Q(
                        status="active",
                        actual_start_date__isnull=False,
                        actual_end_date__isnull=True,
                        checked_in_by_manager__isnull=False,
                        cancelled_by_manager__isnull=True,
                        checked_out_by_manager__isnull=True,
                        cancelled_at__isnull=True,
                        checked_out_at__isnull=True,
                    )
                    | Q(
                        status="cancelled",
                        actual_start_date__isnull=True,
                        actual_end_date__isnull=True,
                        checked_in_by_manager__isnull=True,
                        cancelled_by_manager__isnull=False,
                        checked_out_by_manager__isnull=True,
                        cancelled_at__isnull=False,
                        checked_out_at__isnull=True,
                    )
                    | Q(
                        status="checked_out",
                        actual_start_date__isnull=False,
                        actual_end_date__isnull=False,
                        checked_in_by_manager__isnull=False,
                        cancelled_by_manager__isnull=True,
                        checked_out_by_manager__isnull=False,
                        cancelled_at__isnull=True,
                        checked_out_at__isnull=False,
                    )
                ),
                name="agreement_consistent_state",
            ),
        ]
        indexes = [
            models.Index(fields=("room", "status"), name="agreement_room_status_idx"),
            models.Index(
                fields=("tenant_assignment", "status"),
                name="agreement_tenant_status_idx",
            ),
            models.Index(fields=("status", "end_date"), name="agreement_status_end_idx"),
        ]

    def __str__(self):
        return self.agreement_reference


class AgreementRenewal(AuditedSoftDeleteModel):
    agreement = models.ForeignKey(
        Agreement,
        on_delete=models.PROTECT,
        related_name="renewals",
    )
    previous_end_date = models.DateField()
    new_end_date = models.DateField()
    monthly_rent = models.DecimalField(max_digits=12, decimal_places=2)
    renewed_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="agreement_renewals",
    )
    renewed_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("-renewed_at", "-id")
        constraints = [
            models.CheckConstraint(
                condition=Q(new_end_date__gt=models.F("previous_end_date")),
                name="renewal_extends_term",
            ),
            models.CheckConstraint(
                condition=Q(monthly_rent__gt=0),
                name="renewal_positive_rent",
            ),
            models.UniqueConstraint(
                fields=("agreement", "new_end_date"),
                name="renewal_unique_agreement_end",
            ),
        ]
        indexes = [
            models.Index(
                fields=("agreement", "renewed_at"),
                name="renewal_agreement_time_idx",
            )
        ]

    def __str__(self):
        return f"{self.agreement.agreement_reference} to {self.new_end_date}"
