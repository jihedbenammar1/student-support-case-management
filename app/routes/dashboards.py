from flask import Blueprint, render_template

from app.access import cases_for_current_officer, cases_for_current_student, role_required
from app.models import STATUSES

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
    return render_template("dashboards/admin.html")
