import json

from django.contrib.auth import authenticate, login, logout
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .audit import write_audit_log
from .models import AuditLog, User


def serialize_user(user):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "phoneNumber": user.phone_number,
        "firstName": user.first_name,
        "lastName": user.last_name,
        "role": user.role,
    }


@require_GET
@ensure_csrf_cookie
def csrf(request):
    return JsonResponse({"csrfToken": get_token(request)})


@require_POST
@csrf_protect
def login_view(request):
    try:
        payload = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"detail": "Invalid JSON body."}, status=400)

    if not isinstance(payload, dict) or not all(isinstance(payload.get(key), str) for key in ('username','password')):
        return JsonResponse({'detail': 'Username and password must be text.'}, status=400)
    username = payload['username'].strip()
    password = payload.get("password", "")
    if not username or not password:
        return JsonResponse({"detail": "Username and password are required."}, status=400)

    user = authenticate(request, username=username, password=password)
    if user is None or not user.is_active or user.deleted_at is not None:
        return JsonResponse({"detail": "Invalid credentials."}, status=401)

    login(request, user)
    write_audit_log(
        request=request,
        actor=user,
        action=AuditLog.Action.LOGIN,
        table_name=User._meta.db_table,
        record_id=user.id,
        after={"username": user.username, "role": user.role},
    )
    return JsonResponse({"user": serialize_user(user), "csrfToken": get_token(request)})


@require_GET
def current_user(request):
    if not request.user.is_authenticated or request.user.deleted_at is not None:
        return JsonResponse({"detail": "Authentication required."}, status=401)
    return JsonResponse({"user": serialize_user(request.user)})


@require_POST
@csrf_protect
def logout_view(request):
    if not request.user.is_authenticated:
        return JsonResponse({"detail": "Authentication required."}, status=401)

    user = request.user
    write_audit_log(
        request=request,
        actor=user,
        action=AuditLog.Action.LOGOUT,
        table_name=User._meta.db_table,
        record_id=user.id,
        before={"username": user.username, "role": user.role},
    )
    logout(request)
    return JsonResponse({}, status=204)
