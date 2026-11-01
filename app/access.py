from functools import wraps

from flask import abort
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Case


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


def get_case_for_current_user(case_id):
    """Return a case the signed-in user is allowed to see, or 404.

    A 404 is used when the case exists but the user is outside its access
    boundary, so the response does not confirm that another student's case id.
    """
    case = db.session.get(Case, case_id)
    if case is None:
        abort(404)
    if current_user.role == "admin":
        return case
    if current_user.role == "student" and case.student_id == current_user.id:
        return case
    if current_user.role == "officer" and case.assigned_officer_id == current_user.id:
        return case
    abort(404)
