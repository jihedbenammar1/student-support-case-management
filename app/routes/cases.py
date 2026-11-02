from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from app.access import cases_for_current_student, get_case_for_current_user, role_required
from app.audit import record_audit
from app.extensions import db
from app.forms import CaseRequestForm
from app.models import Case

bp = Blueprint("cases", __name__)


@bp.route("/cases/new", methods=["GET", "POST"])
@role_required("student")
def create_case():
    form = CaseRequestForm()
    if form.validate_on_submit():
        case = Case(
            student_id=current_user.id,
            category=form.category.data,
            description=form.description.data,
            status="New",
        )
        db.session.add(case)
        try:
            db.session.flush()
            record_audit("case_created", "case", case.reference, case.category)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Could not submit the request. Try again.", "error")
            return render_template("cases/new.html", form=form), 400
        flash("Support request submitted.", "success")
        return redirect(url_for("cases.case_detail", case_ref=case.reference))
    status = 400 if request.method == "POST" else 200
    return render_template("cases/new.html", form=form), status


@bp.get("/cases")
@role_required("student")
def case_list():
    return render_template("cases/list.html", cases=cases_for_current_student())


@bp.get("/cases/<case_ref>")
@role_required("student")
def case_detail(case_ref):
    case = get_case_for_current_user(case_ref)
    if case is None:
        abort(404)
    return render_template("cases/detail.html", case=case)
