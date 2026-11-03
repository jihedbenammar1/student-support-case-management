import re
from functools import wraps

from flask import abort
from flask_login import current_user, login_required
from sqlalchemy import select

from app.extensions import db
from app.models import Case, Evidence

_CASE_REFERENCE = re.compile(r"^[0-9a-f]{16}$")


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


def _case_from_identifier(case_id):
    """Find a case by internal id or public reference. No authorisation decision."""
    if isinstance(case_id, bool) or case_id is None:
        return None
    if isinstance(case_id, int):
        return db.session.get(Case, case_id)
    if not isinstance(case_id, str):
        return None
    text_id = case_id.strip().lower()
    # A public reference is always 16 hex characters. Check that before a
    # numeric primary key so an all-digit reference is not treated as an id.
    if _CASE_REFERENCE.fullmatch(text_id):
        return db.session.scalar(select(Case).where(Case.reference == text_id))
    if text_id.isdigit():
        return db.session.get(Case, int(text_id))
    return None


def get_case_for_current_user(case_id):
    """Return a case this user may see.

    Anonymous, unknown, and unauthorised callers all receive None. The result
    does not say whether the case exists.
    """
    if not getattr(current_user, "is_authenticated", False):
        return None
    case = _case_from_identifier(case_id)
    if case is None or not getattr(current_user, "is_active", False):
        return None
    if current_user.role == "admin":
        return case
    if current_user.role == "student" and case.student_id == current_user.id:
        return case
    if current_user.role == "officer" and case.assigned_officer_id == current_user.id:
        return case
    return None


def get_case_for_current_user_by_reference(case_ref):
    """Return an authorised case addressed only by its public reference.

    Short numbers and other non-reference strings return None. A 16-digit
    reference stays a reference and is not read as a sequential id.
    """
    if not isinstance(case_ref, str):
        return None
    text_id = case_ref.strip().lower()
    if _CASE_REFERENCE.fullmatch(text_id) is None:
        return None
    return get_case_for_current_user(text_id)


def cases_for_current_officer():
    """Return cases assigned to the signed-in officer, most recently updated first.

    The officer id always comes from the session, never from the request.
    """
    if not getattr(current_user, "is_authenticated", False):
        return []
    if getattr(current_user, "role", None) != "officer":
        return []
    return db.session.scalars(
        select(Case)
        .where(Case.assigned_officer_id == current_user.id)
        .order_by(Case.updated_at.desc(), Case.id.desc())
    ).all()


def cases_for_current_student():
    """Return the signed-in student's cases, newest first.

    Another user's id is never read from the request.
    """
    if not getattr(current_user, "is_authenticated", False):
        return []
    if getattr(current_user, "role", None) != "student":
        return []
    return db.session.scalars(
        select(Case)
        .where(Case.student_id == current_user.id)
        .order_by(Case.created_at.desc(), Case.id.desc())
    ).all()


def _exact_stored_name(stored_name):
    if not isinstance(stored_name, str) or not stored_name:
        return False
    if stored_name.strip() != stored_name:
        return False
    if any(separator in stored_name for separator in ("/", "\\", "\x00")):
        return False
    if stored_name in {".", ".."} or ".." in stored_name:
        return False
    return True


def get_evidence_for_current_user(case_id, stored_name):
    """Return evidence this user may see for one case.

    The case rules match get_case_for_current_user(). The stored name must be
    exactly the name on that case. Missing and unauthorised evidence both
    return None.
    """
    if not _exact_stored_name(stored_name):
        return None
    case = get_case_for_current_user(case_id)
    if case is None:
        return None
    return db.session.scalar(
        select(Evidence).where(
            Evidence.case_id == case.id,
            Evidence.stored_name == stored_name,
        )
    )
