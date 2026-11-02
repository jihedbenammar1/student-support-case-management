import secrets

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, logout_user
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db, limiter
from app.forms import LoginForm, RegistrationForm
from app.models import User
from app.security import (
    PUBLIC_REGISTRATION_ROLE,
    safe_redirect_target,
    start_authenticated_session,
    validate_assigned_role,
)

bp = Blueprint("auth", __name__)

_LOGIN_ERROR = "Incorrect email or password."
_DASHBOARDS = {
    "student": "dashboards.student_home",
    "officer": "dashboards.officer_home",
    "admin": "dashboards.admin_home",
}


def _login_rate_limit():
    return current_app.config["LOGIN_RATE_LIMIT"]


def _dashboard_url(role):
    endpoint = _DASHBOARDS.get(role)
    if endpoint is None:
        abort(403)
    return url_for(endpoint)


def _safe_next(form):
    for candidate in (form.next_url.data, request.args.get("next")):
        target = safe_redirect_target(candidate, request.host)
        if target:
            return target
    return None


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(_dashboard_url(current_user.role))
    form = RegistrationForm()
    if form.validate_on_submit():
        # The public form has no role field. A posted role value is ignored.
        try:
            role = validate_assigned_role(
                PUBLIC_REGISTRATION_ROLE, public_registration=True
            )
        except ValueError:
            abort(400)
        user = User(
            external_id="S-" + secrets.token_hex(8),
            name=form.name.data,
            email=form.email.data,
            course=form.course.data,
            role=role,
            active=True,
        )
        try:
            user.set_password(form.password.data)
        except ValueError as exc:
            form.password.errors.append(str(exc))
            return render_template("register.html", form=form), 400
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            taken = db.session.scalar(select(User.id).where(User.email == form.email.data))
            if taken is not None:
                form.email.errors.append("An account with this email already exists.")
            else:
                form.email.errors.append("Could not create the account. Try again.")
            return render_template("register.html", form=form), 400
        flash("Account created. You can sign in.", "success")
        return redirect(url_for("auth.login"))
    status = 400 if request.method == "POST" else 200
    return render_template("register.html", form=form), status


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit(_login_rate_limit, methods=["POST"])
def login():
    if current_user.is_authenticated:
        return redirect(_dashboard_url(current_user.role))
    form = LoginForm()
    if request.method == "GET":
        form.next_url.data = safe_redirect_target(request.args.get("next"), request.host) or ""
    if form.validate_on_submit():
        user = db.session.scalar(select(User).where(User.email == form.email.data))
        # Unknown, inactive, and wrong-password attempts share one message.
        credentials_ok = (
            user is not None
            and user.is_active
            and user.check_password(form.password.data)
        )
        if not credentials_ok or not start_authenticated_session(user):
            flash(_LOGIN_ERROR, "error")
            form.next_url.data = _safe_next(form) or ""
            return render_template("login.html", form=form), 401
        return redirect(_safe_next(form) or _dashboard_url(user.role))
    form.next_url.data = safe_redirect_target(form.next_url.data, request.host) or ""
    status = 400 if request.method == "POST" else 200
    return render_template("login.html", form=form), status


@bp.post("/logout")
@login_required
def logout():
    logout_user()
    flash("You have signed out.", "success")
    return redirect(url_for("main.home"))
