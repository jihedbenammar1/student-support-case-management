import secrets
from datetime import datetime, timezone

from flask_login import UserMixin
from sqlalchemy.orm import validates
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.security import normalize_email, password_errors, validate_assigned_role

ROLES = ("student", "officer", "admin")
CATEGORIES = (
    "Academic",
    "Financial",
    "Wellbeing",
    "Disability",
    "Accommodation",
    "Other",
)
STATUSES = ("New", "In Progress", "Awaiting Student", "Closed")


def utcnow():
    return datetime.now(timezone.utc)


def new_case_reference():
    """Return a random public request id. The sequential primary key stays internal."""
    return secrets.token_hex(8)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    external_id = db.Column(db.String(32), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    course = db.Column(db.String(120))
    role = db.Column(db.String(20), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    @validates("email")
    def _normalize_email(self, _key, value):
        return normalize_email(value)

    @validates("role")
    def _validate_role(self, _key, value):
        return validate_assigned_role(value)

    def set_password(self, password):
        errors = password_errors(password)
        if errors:
            raise ValueError(" ".join(errors))
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    @property
    def is_active(self):
        return bool(self.active)


class Case(db.Model):
    __tablename__ = "cases"

    id = db.Column(db.Integer, primary_key=True)
    reference = db.Column(
        db.String(32), unique=True, nullable=False, default=new_case_reference, index=True
    )
    student_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    category = db.Column(db.String(32), nullable=False)
    description = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(32), nullable=False, default="New")
    assigned_officer_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    @validates("category")
    def _validate_category(self, _key, value):
        if value not in CATEGORIES:
            raise ValueError("Category is not supported.")
        return value

    @validates("status")
    def _validate_status(self, _key, value):
        if value not in STATUSES:
            raise ValueError("Status is not supported.")
        return value

    student = db.relationship("User", foreign_keys=[student_id])
    officer = db.relationship("User", foreign_keys=[assigned_officer_id])
    notes = db.relationship(
        "Note", back_populates="case", cascade="all, delete-orphan", order_by="Note.created_at"
    )
    messages = db.relationship(
        "Message",
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )
    evidence_files = db.relationship(
        "Evidence",
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="Evidence.created_at",
    )


class Note(db.Model):
    """Staff-only note. The body column stores ciphertext once a Fernet key is configured."""

    __tablename__ = "notes"

    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey("cases.id"), nullable=False, index=True)
    author_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    case = db.relationship("Case", back_populates="notes")
    author = db.relationship("User")


class Message(db.Model):
    """In-app message used to meet the mandatory 'contact students' requirement."""

    __tablename__ = "messages"

    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey("cases.id"), nullable=False, index=True)
    sender_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    case = db.relationship("Case", back_populates="messages")
    sender = db.relationship("User")


class Evidence(db.Model):
    __tablename__ = "evidence"

    id = db.Column(db.Integer, primary_key=True)
    case_id = db.Column(db.Integer, db.ForeignKey("cases.id"), nullable=False, index=True)
    stored_name = db.Column(db.String(80), unique=True, nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    case = db.relationship("Case", back_populates="evidence_files")
    uploaded_by = db.relationship("User")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    action = db.Column(db.String(64), nullable=False)
    record_type = db.Column(db.String(32), nullable=False)
    record_id = db.Column(db.String(32))
    ip_address = db.Column(db.String(64))
    details = db.Column(db.String(255), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    user = db.relationship("User")
