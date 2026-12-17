from uuid import uuid4

from django.conf import settings
from django.db import models
from django.db.models import Q

from common.models import AuditedSoftDeleteModel
from properties.models import Room


def generate_maintenance_reference():
    return f"MNT-{uuid4().hex[:12].upper()}"


class MaintenanceRequest(AuditedSoftDeleteModel):
    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        COMPLETED = "completed", "Completed"

    request_reference = models.CharField(
        max_length=24,
        unique=True,
        default=generate_maintenance_reference,
        editable=False,
    )
    room = models.ForeignKey(
        Room,
        on_delete=models.PROTECT,
        related_name="maintenance_requests",
    )
    description = models.CharField(max_length=1000)
    priority = models.CharField(max_length=16, choices=Priority.choices)
    assignee = models.CharField(max_length=150, null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.OPEN)
    blocks_room = models.BooleanField(default=False)
    estimated_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    actual_cost = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    completed_by_manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="maintenance_requests_completed",
    )

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.CheckConstraint(
                condition=Q(priority__in=["low", "medium", "high", "urgent"]),
                name="maintenance_valid_priority",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["open", "in_progress", "completed"]),
                name="maintenance_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(estimated_cost__isnull=True) | Q(estimated_cost__gte=0),
                name="maintenance_nonnegative_estimate",
            ),
            models.CheckConstraint(
                condition=Q(actual_cost__isnull=True) | Q(actual_cost__gte=0),
                name="maintenance_nonnegative_actual",
            ),
            models.UniqueConstraint(
                fields=("room",),
                condition=Q(
                    blocks_room=True,
                    status__in=["open", "in_progress"],
                    deleted_at__isnull=True,
                ),
                name="maintenance_one_open_block_per_room",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        status="open",
                        started_at__isnull=True,
                        completed_at__isnull=True,
                        actual_cost__isnull=True,
                        completed_by_manager__isnull=True,
                    )
                    | Q(
                        status="in_progress",
                        started_at__isnull=False,
                        completed_at__isnull=True,
                        actual_cost__isnull=True,
                        completed_by_manager__isnull=True,
                    )
                    | Q(
                        status="completed",
                        completed_at__isnull=False,
                        actual_cost__isnull=False,
                        completed_by_manager__isnull=False,
                    )
                ),
                name="maintenance_consistent_state",
            ),
        ]
        indexes = [
            models.Index(
                fields=("room", "status"),
                name="maintenance_room_status_idx",
            ),
            models.Index(
                fields=("status", "priority", "created_at"),
                name="maintenance_queue_idx",
            ),
            models.Index(
                fields=("room", "blocks_room", "status"),
                name="maintenance_room_block_idx",
            ),
        ]

    def __str__(self):
        return self.request_reference
