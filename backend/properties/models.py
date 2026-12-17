from decimal import Decimal

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q

from common.models import AuditedSoftDeleteModel


class Building(AuditedSoftDeleteModel):
    class OperationalStatus(models.TextChoices):
        ACTIVE = "active", "Active"
        SHUTDOWN = "shutdown", "Shutdown"

    code = models.CharField(
        max_length=20,
        unique=True,
        validators=[
            RegexValidator(
                regex=r"^[A-Z0-9-]+$",
                message="Use uppercase letters, numbers, and hyphens only.",
            )
        ],
    )
    name = models.CharField(max_length=150)
    address = models.CharField(max_length=255)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    operational_status = models.CharField(
        max_length=16,
        choices=OperationalStatus.choices,
        default=OperationalStatus.ACTIVE,
    )
    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="managed_buildings",
        limit_choices_to={
            "role": "manager",
            "is_active": True,
            "deleted_at__isnull": True,
        },
    )

    class Meta:
        ordering = ("code", "id")
        constraints = [
            models.CheckConstraint(
                condition=Q(latitude__gte=Decimal("-90"), latitude__lte=Decimal("90")),
                name="building_valid_latitude",
            ),
            models.CheckConstraint(
                condition=Q(
                    longitude__gte=Decimal("-180"), longitude__lte=Decimal("180")
                ),
                name="building_valid_longitude",
            ),
            models.CheckConstraint(
                condition=Q(operational_status__in=["active", "shutdown"]),
                name="building_valid_status",
            ),
        ]
        indexes = [
            models.Index(
                fields=("manager", "deleted_at"),
                name="building_manager_active_idx",
            )
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Room(AuditedSoftDeleteModel):
    building = models.ForeignKey(
        Building,
        on_delete=models.PROTECT,
        related_name="rooms",
    )
    floor = models.SmallIntegerField()
    number = models.CharField(max_length=20)

    class Meta:
        ordering = ("building__code", "floor", "number", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("building", "number"),
                name="room_unique_number_per_building",
            ),
            models.CheckConstraint(
                condition=Q(floor__gte=-10, floor__lte=200),
                name="room_valid_floor",
            ),
        ]
        indexes = [
            models.Index(
                fields=("building", "floor", "deleted_at"),
                name="room_building_floor_idx",
            )
        ]

    def __str__(self):
        return f"{self.building.code} / {self.number}"
