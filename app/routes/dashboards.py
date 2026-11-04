from flask import Blueprint, render_template
from sqlalchemy import func, select

from app.access import cases_for_current_officer, cases_for_current_student, role_required
from app.extensions import db
from app.models import STATUSES, Case, User

bp = Blueprint("dashboards", __name__)


@bp.get("/dashboard/student")
@role_required("student")
def student_home():
    return render_template("dashboards/student.html", cases=cases_for_current_student())


@bp.get("/dashboard/officer")
@role_required("officer")
def officer_home():
    cases = cases_for_current_officer()
    counts = {status: 0 for status in STATUSES}
    for case in cases:
        if case.status in counts:
            counts[case.status] += 1
    return render_template(
        "dashboards/officer.html",
        total=len(cases),
        counts=counts,
        statuses=STATUSES,
        recent=cases[:5],
    )


@bp.get("/dashboard/admin")
@role_required("admin")
def admin_home():
    status_counts = {
        status: _case_count(Case.status == status)
        for status in STATUSES
    }
    recent_rows = db.session.execute(
        select(Case.reference, Case.category, Case.status, Case.updated_at)
        .order_by(Case.updated_at.desc(), Case.id.desc())
        .limit(5)
    ).all()
    return render_template(
        "dashboards/admin.html",
        student_count=_user_count(User.role == "student"),
        active_officer_count=_user_count(User.role == "officer", User.active.is_(True)),
        case_count=_case_count(),
        unassigned_count=_case_count(Case.assigned_officer_id.is_(None)),
        status_counts=status_counts,
        statuses=STATUSES,
        recent=[
            {
                "reference": row.reference,
                "category": row.category,
                "status": row.status,
                "updated_at": row.updated_at,
            }
            for row in recent_rows
        ],
    )


def _user_count(*filters):
    return db.session.scalar(select(func.count()).select_from(User).where(*filters)) or 0


def _case_count(*filters):
    return db.session.scalar(select(func.count()).select_from(Case).where(*filters)) or 0
