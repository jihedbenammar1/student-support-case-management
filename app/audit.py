from flask import request
from flask_login import current_user

from app.extensions import db
from app.models import AuditLog


def record_audit(action, record_type, record_id=None, details=""):
    """Append an audit row. Callers commit the surrounding transaction."""
    user_id = current_user.id if current_user.is_authenticated else None
    ip_address = request.remote_addr if request else None
    db.session.add(
        AuditLog(
            user_id=user_id,
            action=action,
            record_type=record_type,
            record_id=None if record_id is None else str(record_id),
            ip_address=ip_address,
            details=details[:255],
        )
    )
