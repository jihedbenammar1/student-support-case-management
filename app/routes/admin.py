"""Administrator screens. These routes never render notes or messages."""

import re
import secrets

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import exists, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import aliased

from app.access import role_required
from app.audit import record_audit
from app.extensions import db
from app.forms import AssignmentForm, OfficerActiveForm, OfficerCreateForm
from app.models import ROLES, STATUSES, AuditLog, Case, User, utcnow
from app.security import validate_assigned_role

bp = Blueprint("admin", __name__)

PAGE_SIZE = 25
MAX_PAGE = 10000
_CASE_REFERENCE = re.compile(r"^[0-9a-f]{16}$")
_ASSIGNMENT_ACTIONS = frozenset({"case_assigned"})
AUDIT_ACTIONS = frozenset(
    {
        "case_created",
        "evidence_uploaded",
        "status_updated",
        "note_created",
        "message_created",
        "case_assigned",
        "officer_created",
        "officer_activated",
        "officer_deactivated",
    }
)
_ASSIGNMENT_FILTERS = frozenset({"assigned", "unassigned"})


@bp.get("/admin/users")
@role_required("admin")
def users():
    role = _optional_choice(request.args.get("role", ""), ROLES)
    page = _page_number()
    filters = [User.role == role] if role else []
    total = _count(User, filters)
    rows = db.session.execute(
        select(
            User.external_id,
            User.name,
            User.email,
            User.role,
            User.active,
            User.created_at,
        )
        .where(*filters)
        .order_by(User.created_at.desc(), User.id.desc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).all()
    accounts = [
        {
            "external_id": row.external_id,
            "name": row.name,
            "email": row.email,
            "role": row.role,
            "active": row.active,
            "created_at": row.created_at,
            "status_form": _status_form(row.role, row.active),
        }
        for row in rows
    ]
    return render_template(
        "admin/users.html",
        accounts=accounts,
        create_form=OfficerCreateForm(),
        role=role,
        roles=ROLES,
        page=page,
        page_count=_page_count(total),
    )


@bp.post("/admin/officers")
@role_required("admin")
def create_officer():
    form = OfficerCreateForm()
    if not form.validate_on_submit():
        _clear_passwords(form)
        return _users_with_form(form, 400)
    officer = User(
        external_id="O-" + secrets.token_hex(8),
        name=form.name.data,
        email=form.email.data,
        course=None,
        role=validate_assigned_role("officer"),
        active=True,
    )
    try:
        officer.set_password(form.password.data)
    except ValueError:
        _clear_passwords(form)
        form.password.errors.append("Password must be at least 12 characters.")
        return _users_with_form(form, 400)
    _clear_passwords(form)
    db.session.add(officer)
    try:
        db.session.flush()
        record_audit("officer_created", "user", officer.external_id, "")
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        form.email.errors.append("An account with this email already exists.")
        return _users_with_form(form, 400)
    except Exception:
        db.session.rollback()
        flash("The officer account could not be created.", "error")
        return _users_with_form(form, 400)
    flash("Officer account created.", "success")
    return redirect(url_for("admin.users"))


@bp.post("/admin/officers/<external_id>/active")
@role_required("admin")
def officer_active(external_id):
    officer = db.session.scalar(select(User).where(User.external_id == external_id))
    if officer is None or officer.role != "officer":
        abort(404)
    form = OfficerActiveForm()
    if not form.validate_on_submit():
        flash("Choose active or inactive.", "error")
        return redirect(url_for("admin.users"))
    desired = form.active.data == "active"
    if officer.active == desired:
        flash("The officer account is already in that state.", "error")
        return redirect(url_for("admin.users"))
    try:
        officer.active = desired
        record_audit(
            "officer_activated" if desired else "officer_deactivated",
            "user",
            officer.external_id,
            "",
        )
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("The officer account could not be updated.", "error")
        return redirect(url_for("admin.users"))
    flash("Officer account updated.", "success")
    return redirect(url_for("admin.users"))


@bp.get("/admin/cases")
@role_required("admin")
def cases():
    status = _optional_choice(request.args.get("status", ""), STATUSES)
    assignment = _optional_choice(request.args.get("assignment", ""), _ASSIGNMENT_FILTERS)
    page = _page_number()
    student = aliased(User)
    officer = aliased(User)
    filters = []
    if status:
        filters.append(Case.status == status)
    if assignment == "assigned":
        filters.append(Case.assigned_officer_id.is_not(None))
    elif assignment == "unassigned":
        filters.append(Case.assigned_officer_id.is_(None))
    total = _count(Case, filters)
    rows = db.session.execute(
        select(
            Case.reference,
            Case.category,
            Case.status,
            Case.created_at,
            Case.updated_at,
            student.external_id.label("student_external_id"),
            officer.external_id.label("officer_external_id"),
            officer.active.label("officer_active"),
        )
        .join(student, student.id == Case.student_id)
        .outerjoin(officer, officer.id == Case.assigned_officer_id)
        .where(*filters)
        .order_by(Case.updated_at.desc(), Case.id.desc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).all()
    return render_template(
        "admin/cases.html",
        cases=[
            {
                "reference": row.reference,
                "category": row.category,
                "status": row.status,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
                "student_external_id": row.student_external_id,
                "officer_label": _officer_label(row.officer_external_id, row.officer_active),
            }
            for row in rows
        ],
        statuses=STATUSES,
        status=status,
        assignment=assignment,
        page=page,
        page_count=_page_count(total),
    )


@bp.route("/admin/cases/<case_ref>/assignment", methods=["GET", "POST"])
@role_required("admin")
def assignment(case_ref):
    case = _case_or_404(case_ref)
    form = _assignment_form(case)
    if request.method == "GET":
        return _assignment_page(case, form)
    if not form.validate_on_submit():
        return _assignment_page(case, form, 400)
    target = _active_officer(form.officer_external_id.data)
    if target is None:
        flash("Choose an active support officer.", "error")
        return _assignment_page(case, form, 400)
    expected_external_id = form.expected_officer_external_id.data
    if expected_external_id == target.external_id:
        db.session.refresh(case)
        if case.assigned_officer_id == target.id:
            flash("The case is already assigned to that officer.", "error")
            return _assignment_page(case, form, 400)
        flash("This case was updated. Refresh the page and try again.", "error")
        return _refresh_assignment(case_ref)
    if expected_external_id:
        previous = db.session.scalar(
            select(User).where(User.external_id == expected_external_id)
        )
        if previous is None:
            flash("This case was updated. Refresh the page and try again.", "error")
            return _refresh_assignment(case_ref)
        expected_id = previous.id
        previous_label = previous.external_id
    else:
        expected_id = None
        previous_label = "unassigned"
    officer_still_eligible = exists().where(
        User.id == target.id,
        User.role == "officer",
        User.active.is_(True),
    )
    change = (
        update(Case)
        .where(Case.reference == case.reference, officer_still_eligible)
        .values(assigned_officer_id=target.id, updated_at=utcnow())
    )
    if expected_id is None:
        change = change.where(Case.assigned_officer_id.is_(None))
    else:
        change = change.where(Case.assigned_officer_id == expected_id)
    try:
        result = db.session.execute(change)
    except SQLAlchemyError:
        db.session.rollback()
        flash("The case could not be assigned.", "error")
        return _refresh_assignment(case_ref)
    if result.rowcount != 1:
        db.session.rollback()
        flash(
            "The assignment could not be completed. The case or officer may have changed. Refresh the page and try again.",
            "error",
        )
        return _refresh_assignment(case_ref)
    record_audit(
        "case_assigned",
        "case",
        case.reference,
        f"{previous_label} -> {target.external_id}",
    )
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        flash("The case could not be assigned.", "error")
        return _refresh_assignment(case_ref)
    flash("Officer assigned.", "success")
    return redirect(url_for("admin.assignment", case_ref=case.reference))


@bp.get("/admin/audit")
@role_required("admin")
def audit_log():
    action = _optional_choice(request.args.get("action", ""), AUDIT_ACTIONS)
    page = _page_number()
    filters = [AuditLog.action == action] if action else []
    total = _count(AuditLog, filters)
    rows = db.session.execute(
        select(
            AuditLog.created_at,
            AuditLog.action,
            AuditLog.record_type,
            AuditLog.record_id,
            AuditLog.details,
            User.external_id.label("actor_external_id"),
        )
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(*filters)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * PAGE_SIZE)
        .limit(PAGE_SIZE)
    ).all()
    return render_template(
        "admin/audit.html",
        events=[
            {
                "created_at": row.created_at,
                "action": row.action,
                "record_type": row.record_type,
                "record_id": row.record_id or "",
                "actor": row.actor_external_id or "System",
                "details": row.details,
            }
            for row in rows
        ],
        actions=sorted(AUDIT_ACTIONS),
        action=action,
        page=page,
        page_count=_page_count(total),
    )


def _users_with_form(form, status):
    role = ""
    page = 1
    total = _count(User, [])
    rows = db.session.execute(
        select(
            User.external_id,
            User.name,
            User.email,
            User.role,
            User.active,
            User.created_at,
        )
        .order_by(User.created_at.desc(), User.id.desc())
        .limit(PAGE_SIZE)
    ).all()
    body = render_template(
        "admin/users.html",
        accounts=[
            {
                "external_id": row.external_id,
                "name": row.name,
                "email": row.email,
                "role": row.role,
                "active": row.active,
                "created_at": row.created_at,
                "status_form": _status_form(row.role, row.active),
            }
            for row in rows
        ],
        create_form=form,
        role=role,
        roles=ROLES,
        page=page,
        page_count=_page_count(total),
    )
    return body, status


def _assignment_page(case, form, status=200):
    student_external_id = db.session.scalar(
        select(User.external_id).where(User.id == case.student_id)
    )
    officer = None
    if case.assigned_officer_id is not None:
        officer = db.session.get(User, case.assigned_officer_id)
    history = db.session.execute(
        select(
            AuditLog.created_at,
            AuditLog.details,
            User.external_id.label("actor_external_id"),
        )
        .outerjoin(User, User.id == AuditLog.user_id)
        .where(
            AuditLog.action.in_(_ASSIGNMENT_ACTIONS),
            AuditLog.record_type == "case",
            AuditLog.record_id == case.reference,
        )
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(50)
    ).all()
    body = render_template(
        "admin/assignment.html",
        case={
            "reference": case.reference,
            "category": case.category,
            "status": case.status,
            "created_at": case.created_at,
            "updated_at": case.updated_at,
            "student_external_id": student_external_id,
            "officer_label": _officer_label(
                None if officer is None else officer.external_id,
                True if officer is None else officer.active,
            ),
        },
        form=form,
        officers_available=bool(form.officer_external_id.choices),
        history=[
            {
                "created_at": row.created_at,
                "details": row.details,
                "actor": row.actor_external_id or "System",
            }
            for row in history
        ],
    )
    if status == 200:
        return body
    return body, status


def _refresh_assignment(case_ref):
    current = _case_or_404(case_ref)
    return _assignment_page(current, _assignment_form(current, current_expected=True), 400)


def _assignment_form(case, current_expected=False):
    form = AssignmentForm()
    officers = db.session.execute(
        select(User.external_id, User.name)
        .where(User.role == "officer", User.active.is_(True))
        .order_by(User.name.asc(), User.id.asc())
    ).all()
    form.officer_external_id.choices = [
        (row.external_id, f"{row.name} ({row.external_id})") for row in officers
    ]
    if request.method == "GET" or current_expected:
        if case.assigned_officer_id is None:
            form.expected_officer_external_id.data = ""
        else:
            form.expected_officer_external_id.data = (
                db.session.scalar(
                    select(User.external_id).where(User.id == case.assigned_officer_id)
                )
                or ""
            )
    return form


def _case_or_404(case_ref):
    if not isinstance(case_ref, str) or _CASE_REFERENCE.fullmatch(case_ref.strip().lower()) is None:
        abort(404)
    case = db.session.scalar(select(Case).where(Case.reference == case_ref.strip().lower()))
    if case is None:
        abort(404)
    return case


def _active_officer(external_id):
    return db.session.scalar(
        select(User).where(
            User.external_id == external_id,
            User.role == "officer",
            User.active.is_(True),
        )
    )


def _status_form(role, active):
    if role != "officer":
        return None
    form = OfficerActiveForm()
    form.active.data = "active" if active else "inactive"
    return form


def _officer_label(external_id, active):
    if not external_id:
        return "Unassigned"
    if active:
        return external_id
    return f"{external_id} (inactive)"


def _clear_passwords(form):
    form.password.data = None
    form.confirm_password.data = None


def _optional_choice(value, allowed):
    if not value:
        return ""
    if value in allowed:
        return value
    abort(400)


def _page_number():
    raw = request.args.get("page", "1")
    if not raw.isdigit():
        abort(400)
    page = int(raw)
    if page < 1 or page > MAX_PAGE:
        abort(400)
    return page


def _count(model, filters):
    return db.session.scalar(select(func.count()).select_from(model).where(*filters)) or 0


def _page_count(total):
    return max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
