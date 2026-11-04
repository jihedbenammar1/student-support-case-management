"""Local commands for development. These are not web routes."""

import getpass
import re
import secrets

import click
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from wtforms.validators import Email, ValidationError

from app.extensions import db
from app.models import AuditLog, Case, User, utcnow
from app.security import normalize_email, validate_assigned_role

_REFERENCE = re.compile(r"^[0-9a-f]{16}$")


def register_cli(app):
    @app.cli.command("create-officer")
    @click.argument("name")
    @click.argument("email")
    def create_officer(name, email):
        """Create one officer account. The password is read from a hidden prompt."""
        cleaned_name = name.strip() if isinstance(name, str) else ""
        if not cleaned_name or len(cleaned_name) > 120:
            raise click.ClickException("Name must be 1 to 120 characters.")
        try:
            normalised = normalize_email(email)
            _require_email(normalised)
            role = validate_assigned_role("officer")
        except ValueError as exc:
            raise click.ClickException(str(exc)) from None
        existing = db.session.scalar(select(User.id).where(User.email == normalised))
        if existing is not None:
            raise click.ClickException("An account with this email already exists.")
        password = getpass.getpass("Password: ")
        confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            raise click.ClickException("Passwords must match.")
        officer = User(
            external_id="O-" + secrets.token_hex(8),
            name=cleaned_name,
            email=normalised,
            course=None,
            role=role,
            active=True,
        )
        try:
            officer.set_password(password)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from None
        db.session.add(officer)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise click.ClickException("An account with this email already exists.") from None
        click.echo(f"Officer account created for {normalised}.")

    @app.cli.command("create-admin")
    @click.argument("name")
    @click.argument("email")
    def create_admin(name, email):
        """Create one administrator. The password is read from a hidden prompt.

        Example, with your own name and email: flask --app run create-admin "Ada Admin" ada.admin@university.example
        Do not pass the password as an argument, and do not commit it.
        """
        cleaned_name = name.strip() if isinstance(name, str) else ""
        if not cleaned_name or len(cleaned_name) > 120:
            raise click.ClickException("Name must be 1 to 120 characters.")
        try:
            normalised = normalize_email(email)
            _require_email(normalised)
            role = validate_assigned_role("admin")
        except ValueError as exc:
            raise click.ClickException(str(exc)) from None
        existing = db.session.scalar(select(User.id).where(User.email == normalised))
        if existing is not None:
            raise click.ClickException("An account with this email already exists.")
        password = getpass.getpass("Password: ")
        confirmation = getpass.getpass("Confirm password: ")
        if password != confirmation:
            raise click.ClickException("Passwords must match.")
        if isinstance(password, str) and len(password) > 128:
            raise click.ClickException("Password must be at most 128 characters.")
        administrator = User(
            external_id="A-" + secrets.token_hex(8),
            name=cleaned_name,
            email=normalised,
            course=None,
            role=role,
            active=True,
        )
        try:
            administrator.set_password(password)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from None
        db.session.add(administrator)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise click.ClickException("An account with this email already exists.") from None
        except SQLAlchemyError:
            db.session.rollback()
            raise click.ClickException("The administrator account could not be created.") from None
        click.echo(f"Administrator account created for {normalised}.")

    @app.cli.command("assign-case")
    @click.argument("reference")
    @click.argument("officer_email")
    def assign_case(reference, officer_email):
        """Assign an unassigned case to an active officer."""
        text_id = reference.strip().lower() if isinstance(reference, str) else ""
        if _REFERENCE.fullmatch(text_id) is None:
            raise click.ClickException("Case reference is not valid.")
        try:
            normalised = normalize_email(officer_email)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from None
        officer = db.session.scalar(select(User).where(User.email == normalised))
        if officer is None or officer.role != "officer" or not officer.active:
            raise click.ClickException("No active officer has that email.")
        try:
            changed = db.session.execute(
                update(Case)
                .where(Case.reference == text_id, Case.assigned_officer_id.is_(None))
                .values(assigned_officer_id=officer.id, updated_at=utcnow())
            )
        except SQLAlchemyError:
            db.session.rollback()
            raise click.ClickException("The case could not be assigned.") from None
        if changed.rowcount != 1:
            db.session.rollback()
            exists = db.session.scalar(select(Case.id).where(Case.reference == text_id))
            if exists is None:
                raise click.ClickException("No case has that reference.")
            raise click.ClickException("This case is already assigned.")
        db.session.add(
            AuditLog(
                user_id=None,
                action="case_assigned",
                record_type="case",
                record_id=text_id,
                ip_address=None,
                details=f"officer {officer.external_id}",
            )
        )
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            raise click.ClickException("The case could not be assigned.") from None
        click.echo(f"Case {text_id} assigned.")


def _require_email(email):
    class _Field:
        def __init__(self, data):
            self.data = data

    try:
        Email()(None, _Field(email))
    except ValidationError as exc:
        raise ValueError(str(exc)) from None
