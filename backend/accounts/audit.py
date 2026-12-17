from uuid import UUID

from .models import AuditLog


def request_metadata(request):
    request_id = request.headers.get("X-Request-ID")
    try:
        request_id = UUID(request_id) if request_id else None
    except ValueError:
        request_id = None

    forwarded_for = request.headers.get("X-Forwarded-For", "")
    ip_address = forwarded_for.split(",", 1)[0].strip() or request.META.get("REMOTE_ADDR")
    return {"request_id": request_id, "ip_address": ip_address}


def write_audit_log(*, request, actor, action, table_name, record_id=None, before=None, after=None):
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        table_name=table_name,
        record_id=record_id,
        before_data=before,
        after_data=after,
        **request_metadata(request),
    )
