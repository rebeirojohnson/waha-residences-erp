from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .managers import UserManager


class User(AbstractUser):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        MANAGER = "manager", "Manager"

    email = models.EmailField(unique=True)
    phone_number = models.CharField(
        max_length=20,
        unique=True,
        validators=[
            RegexValidator(
                regex=r"^\+[1-9]\d{7,14}$",
                message="Enter a phone number in E.164 format, for example +971501234567.",
            )
        ],
    )
    role = models.CharField(max_length=16, choices=Role.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="created_users",
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="updated_users",
    )
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="deleted_users",
    )

    objects = UserManager()
    all_objects = models.Manager()
    REQUIRED_FIELDS = ["email", "phone_number", "role"]

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(role__in=["owner", "manager"]),
                name="accounts_user_valid_role",
            )
        ]

    def soft_delete(self, *, actor):
        now = timezone.now()
        self.is_active = False
        self.deleted_at = now
        self.deleted_by = actor
        self.updated_by = actor
        self.save(
            update_fields=[
                "is_active",
                "deleted_at",
                "deleted_by",
                "updated_by",
                "updated_at",
            ]
        )

    def delete(self, using=None, keep_parents=False):
        raise TypeError("Use soft_delete(actor=...) for user accounts.")


class AuditLog(models.Model):
    class Action(models.TextChoices):
        CREATE = "create", "Create"
        UPDATE = "update", "Update"
        SOFT_DELETE = "soft_delete", "Soft delete"
        LOGIN = "login", "Login"
        LOGOUT = "logout", "Logout"
        REASSIGN = "reassign", "Reassign"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="audit_events",
    )
    action = models.CharField(max_length=24, choices=Action.choices)
    table_name = models.CharField(max_length=100)
    record_id = models.PositiveBigIntegerField(null=True, blank=True)
    before_data = models.JSONField(null=True, blank=True)
    after_data = models.JSONField(null=True, blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)
    request_id = models.UUIDField(null=True, blank=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ("-occurred_at", "-id")
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    action__in=[
                        "create",
                        "update",
                        "soft_delete",
                        "login",
                        "logout",
                        "reassign",
                    ]
                ),
                name="audit_log_valid_action",
            )
        ]
        indexes = [
            models.Index(
                fields=("table_name", "record_id", "occurred_at"),
                name="audit_entity_time_idx",
            ),
            models.Index(
                fields=("actor", "occurred_at"),
                name="audit_actor_time_idx",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            raise TypeError("Audit log entries are append-only.")
        return super().save(*args, **kwargs)

    def delete(self, using=None, keep_parents=False):
        raise TypeError("Audit log entries cannot be deleted.")
