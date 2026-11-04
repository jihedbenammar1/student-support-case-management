from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from sqlalchemy import select
from wtforms import HiddenField, PasswordField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, EqualTo, Length, ValidationError

from app.extensions import db
from app.models import CATEGORIES, STATUSES, User
from app.security import normalize_email, password_errors

MIN_DESCRIPTION_LENGTH = 10
MAX_DESCRIPTION_LENGTH = 4000
MAX_NOTE_LENGTH = 4000
MAX_MESSAGE_LENGTH = 4000


def _lowercase_email(value):
    if not isinstance(value, str):
        return ""
    return value.strip().lower()


def _apply_normalized_email(field):
    if not isinstance(field.data, str) or not field.data.strip():
        return
    field.data = normalize_email(field.data)


def _strip_text(field, label):
    cleaned = field.data.strip() if isinstance(field.data, str) else ""
    if not cleaned:
        raise ValidationError(f"{label} is required.")
    field.data = cleaned


class LoginForm(FlaskForm):
    email = StringField(
        "Email",
        filters=[_lowercase_email],
        validators=[DataRequired(), Email(), Length(max=255)],
    )
    password = PasswordField("Password", validators=[DataRequired(), Length(max=128)])
    next_url = HiddenField()
    submit = SubmitField("Sign in")

    def validate_email(self, field):
        _apply_normalized_email(field)


class RegistrationForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired(), Length(max=120)])
    email = StringField(
        "Email",
        filters=[_lowercase_email],
        validators=[DataRequired(), Email(), Length(max=255)],
    )
    course = StringField("Course", validators=[DataRequired(), Length(max=120)])
    password = PasswordField("Password", validators=[DataRequired()])
    confirm_password = PasswordField(
        "Confirm password",
        validators=[DataRequired(), EqualTo("password", message="Passwords must match.")],
    )
    submit = SubmitField("Create student account")

    def validate_name(self, field):
        _strip_text(field, "Name")

    def validate_course(self, field):
        _strip_text(field, "Course")

    def validate_email(self, field):
        _apply_normalized_email(field)
        if not field.data:
            return
        existing = db.session.scalar(select(User.id).where(User.email == field.data))
        if existing is not None:
            raise ValidationError("An account with this email already exists.")

    def validate_password(self, field):
        if not isinstance(field.data, str):
            raise ValidationError("Password must be at least 12 characters.")
        if len(field.data) > 128:
            raise ValidationError("Password must be at most 128 characters.")
        errors = password_errors(field.data)
        if errors:
            raise ValidationError(" ".join(errors))


class CaseRequestForm(FlaskForm):
    category = SelectField(
        "Category",
        choices=[(name, name) for name in CATEGORIES],
        validators=[DataRequired(message="Choose a supported category.")],
    )
    description = TextAreaField("Description")
    submit = SubmitField("Submit request")

    def validate_category(self, field):
        if field.data not in CATEGORIES:
            raise ValidationError("Choose a supported category.")

    def validate_description(self, field):
        cleaned = field.data.strip() if isinstance(field.data, str) else ""
        if len(cleaned) < MIN_DESCRIPTION_LENGTH:
            raise ValidationError(
                f"Describe the request in at least {MIN_DESCRIPTION_LENGTH} characters."
            )
        if len(cleaned) > MAX_DESCRIPTION_LENGTH:
            raise ValidationError(
                f"Description must be at most {MAX_DESCRIPTION_LENGTH} characters."
            )
        field.data = cleaned


class CaseStatusForm(FlaskForm):
    status = SelectField(
        "Status",
        choices=[(name, name) for name in STATUSES],
        validators=[DataRequired(message="Choose a supported status.")],
    )
    submit = SubmitField("Update status")

    def validate_status(self, field):
        if field.data not in STATUSES:
            raise ValidationError("Choose a supported status.")


class StaffNoteForm(FlaskForm):
    body = TextAreaField("Internal note")
    submit = SubmitField("Add internal note")

    def validate_body(self, field):
        cleaned = field.data.strip() if isinstance(field.data, str) else ""
        if not cleaned:
            raise ValidationError("Enter an internal note.")
        if len(cleaned) > MAX_NOTE_LENGTH:
            raise ValidationError(
                f"Internal note must be at most {MAX_NOTE_LENGTH} characters."
            )
        field.data = cleaned


class MessageForm(FlaskForm):
    body = TextAreaField("Message")
    submit = SubmitField("Send message")

    def validate_body(self, field):
        cleaned = field.data.strip() if isinstance(field.data, str) else ""
        if not cleaned:
            raise ValidationError("Enter a message.")
        if len(cleaned) > MAX_MESSAGE_LENGTH:
            raise ValidationError(
                f"Message must be at most {MAX_MESSAGE_LENGTH} characters."
            )
        field.data = cleaned


class EvidenceForm(FlaskForm):
    evidence = FileField(
        "Evidence",
        validators=[
            FileRequired(message="Choose a file."),
            FileAllowed(
                ["pdf", "jpg", "jpeg", "png"],
                message="Choose a PDF, JPEG, or PNG file.",
            ),
        ],
    )
    submit = SubmitField("Upload evidence")
