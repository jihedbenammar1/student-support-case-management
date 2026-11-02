from flask import Blueprint, render_template

from app.access import cases_for_current_student, role_required

bp = Blueprint("dashboards", __name__)


@bp.get("/dashboard/student")
@role_required("student")
def student_home():
    return render_template("dashboards/student.html", cases=cases_for_current_student())


@bp.get("/dashboard/officer")
@role_required("officer")
def officer_home():
    return render_template("dashboards/officer.html")


@bp.get("/dashboard/admin")
@role_required("admin")
def admin_home():
    return render_template("dashboards/admin.html")
