from rest_framework.permissions import BasePermission

from accounts.models import User


class IsOwner(BasePermission):
    def has_permission(self, request, view):
        return bool(
            request.user.is_authenticated
            and request.user.role == User.Role.OWNER
            and request.user.deleted_at is None
        )
